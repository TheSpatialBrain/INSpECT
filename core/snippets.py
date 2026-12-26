"""
Create an annotation file from a folder of video snippets, or update it.

The names of the videos can follow any pattern, as long as they are made of the name of the snippet
followed by something specific to each camera. See docs/snippets.md.
"""
import os
import re
from collections import defaultdict
from pathlib import Path
from typing import Dict, Iterable, List, NamedTuple, Optional, Sequence, Set, Tuple, Union
import av
from core.crud import HISTORY_FOLDER, is_version, save_json, save_version
from core.label_import import read_labels
from core.log import log
from core.models import Category, Frames, Segment, VideoBase

VIDEO_SUFFIXES = ('.avi', '.mp4', '.mov', '.mkv', '.m4v', '.mpg', '.mpeg', '.wmv', '.webm')
MAX_CAMERAS = 20
MAX_PROBLEMS = 10

# Name of each video, without extension, by snippet and by camera
Snippets = Dict[str, Dict[str, str]]
# End of the names, which is specific to each camera
Ends = Tuple[str, ...]


class Reading(NamedTuple):
    """One way to separate the snippets and the cameras in the names of the videos"""
    snippets: Snippets
    unmatched: Sequence[str] = ()  # Names in which they were not found

    def cameras(self) -> List[str]:
        """Names of all the cameras, even if some snippets do not have all of them."""
        return sort_cameras({camera for videos in self.snippets.values() for camera in videos})

    def missing(self) -> Dict[str, List[str]]:
        """Cameras without a video, for the snippets that do not have all of them"""
        cameras = self.cameras()
        return {uid: [camera for camera in cameras if camera not in videos]
                for uid, videos in self.snippets.items() if len(videos) < len(cameras)}

    def is_valid(self) -> bool:
        """
        Can an annotation file be created in this way? All the snippets must have the same cameras.
        """
        return len(self.snippets) > 0 and not self.unmatched and not self.missing()


class InconsistentNames(ValueError):
    """
    The names have no common pattern, unless there is a single camera. If most of them have one,
    it is in `closest`.
    """

    def __init__(self, message: str, closest: Optional[Reading] = None) -> None:
        super().__init__(message)
        self.closest = closest


def generate_annotation_file(folder: Union[Path, str], labels: Union[Path, str],
                             json_path: Union[Path, str, None] = None, overwrite: bool = False,
                             n_cameras: Optional[int] = None) -> Path:
    """
    Create an annotation file, without any annotation, from all the snippets of a folder.

    Parameters
    ----------
    folder: path
        Folder containing the videos, whatever its name. Its subfolders are included
    labels: path
        Text file, Word document or Writer document with the labels of the project
    json_path: path, optional
        File to create. By default <name of the folder>_annotations.json, next to the folder
    overwrite: bool
        Replace the json file if it already exists, after saving it in the history
    n_cameras: int, optional
        Number of videos per snippet. Guessed from the names by default, unless there is only one

    Returns
    -------
    json_path: Path
        File that was created

    Raises
    ------
    ValueError
        The content of the folder or the labels are not valid. The message lists the problems
    FileExistsError
        The json file already exists, and overwrite is False
    """
    categories = read_labels(labels)
    snippets = read_snippets(folder, n_cameras)
    json_path = default_annotation_path(folder) if json_path is None else json_path
    return write_annotation_file(snippets, categories, json_path, overwrite)


def default_annotation_path(folder: Union[Path, str]) -> Path:
    """Next to the snippets folder"""
    folder = Path(folder).resolve()
    return folder.parent / f'{folder.name}_annotations.json'


def write_annotation_file(snippets: List[Segment], categories: List[Category],
                          json_path: Union[Path, str], overwrite: bool = False,
                          name_pattern: Optional[Dict[str, str]] = None) -> Path:
    """Last step of generate_annotation_file, once the labels and the snippets have been read"""
    if not categories:
        raise ValueError('The labels have to be defined first')
    json_path = Path(json_path)
    if is_version(json_path):
        raise ValueError(f'The folder {HISTORY_FOLDER}, and the names of its files, are only for '
                         'the previous versions of the annotation files. Choose another one')
    if json_path.exists():
        if not overwrite:
            raise FileExistsError(f'{json_path} already exists')
        save_version(json_path)
    content = VideoBase(segments=with_relative_paths(snippets, json_path.parent),
                        name_pattern=name_pattern)
    content.set_categories(categories)
    save_json(content, json_path)
    log.info(f'Annotation file created: {json_path}')
    return json_path


def read_snippets(folder: Union[Path, str], n_cameras: Optional[int] = None,
                  snippets: Optional[Snippets] = None,
                  warnings: Optional[List[str]] = None) -> List[Segment]:
    """
    List the snippets of a folder and of its subfolders, after checking that they are consistent.
    They are guessed from the names, unless one of the results of guess_snippets is given.

    Snippets whose videos have different numbers of frames are accepted, with a warning. The
    messages are also added to the list `warnings`, if there is one.
    """
    folder = Path(folder).resolve()
    paths = find_videos(folder)
    if snippets is None:
        snippets = choose_snippets(folder, n_cameras)
    log.info(f'Checking {len(paths)} videos: {describe(snippets)}')
    segments = []
    problems = []
    different = []
    for uid, videos in sorted(snippets.items()):
        n_frames = {}
        for camera, name in videos.items():
            try:
                n_frames[camera] = count_frames(paths[name])
            except (OSError, ValueError, IndexError) as e:  # Includes the errors of av
                problems.append(f'{paths[name].relative_to(folder)}: can not be read ({e})')
        if len(set(n_frames.values())) > 1:
            counts = ', '.join(f'{n} for {camera}' for camera, n in n_frames.items())
            different.append(f'{uid}: {counts}')
        if problems:
            continue
        segments.append(Segment(
            subject='', date='', session='',  # See core/name_pattern.py
            uid=uid,
            folder='.',
            files=[str(paths[name]) for name in videos.values()],
            frames=Frames(begin=0, end=max(n_frames.values())),
            annotations=[]))
    raise_problems(folder, problems)
    if different:
        message = ('The videos of these snippets do not have the same number of frames, they may '
                   f'not be synchronized:\n{list_problems(different)}')
        log.warning(message)
        if warnings is not None:
            warnings.append(message)
    else:
        log.info('All the videos are valid')
    return segments


def with_relative_paths(snippets: List[Segment], json_dir: Union[Path, str]) -> List[Segment]:
    """The videos are located from the annotation file, so that both can be moved together."""
    return [snippet.model_copy(update={
        'files': [relative_path(Path(file), json_dir) for file in snippet.files]})
        for snippet in snippets]


class Update(NamedTuple):
    """Result of an update, in number of snippets"""
    added: int
    moved: int  # Same snippet, but the location or the list of its videos has changed
    missing: int  # Not in the folder. They are kept, with their annotations


def update_from_snippets(vb: VideoBase, snippets: List[Segment],
                         json_dir: Union[Path, str]) -> Update:
    """
    Add the new snippets of a folder to the content of an annotation file, and update the location
    of the videos of the other ones. Annotations are not modified, and nothing is removed.

    Snippets are recognized by the names of their videos, or by their own name.
    json_dir is the folder of the annotation file.
    """
    snippets = with_relative_paths(snippets, json_dir)

    def video_names(segment: Segment) -> Set[str]:
        """Names of the videos of a segment, by which it is recognized."""
        return {video_name(file) for file in segment.files}

    by_uid = {seg.uid: ix for ix, seg in enumerate(vb.segments)}
    by_video = {name: ix for ix, seg in enumerate(vb.segments) for name in video_names(seg)}
    matches = []
    problems = []
    for snippet in snippets:
        found = {by_video[name] for name in video_names(snippet) if name in by_video}
        if not found and snippet.uid in by_uid:
            found = {by_uid[snippet.uid]}
        matches.append(next(iter(found), None))
        if len(found) > 1:
            problems.append(f'{snippet.uid}: its videos belong to {len(found)} different snippets '
                            'in the annotation file')
    known = [ix for ix in matches if ix is not None]
    for ix in sorted({ix for ix in known if known.count(ix) > 1}):
        problems.append(f'{vb.segments[ix].uid}: its videos belong to different snippets in the '
                        'folder')
    if problems:  # Before any modification
        raise ValueError('The snippets are not the same as in the annotation file. Check the '
                         'number of cameras.\n' + list_problems(problems))
    n_before = len(vb.segments)
    moved = 0
    for snippet, ix in zip(snippets, matches, strict=True):
        if ix is None:
            vb.segments.append(snippet)
        elif (vb.segments[ix].files, vb.segments[ix].frames) != (snippet.files, snippet.frames):
            vb.segments[ix].files = snippet.files
            vb.segments[ix].frames = snippet.frames
            moved += 1
    update = Update(len(snippets) - len(known), moved, n_before - len(known))
    log.info(f'New snippets: {update.added}')
    log.info(f'Snippets whose videos were moved or changed: {update.moved}')
    log.info(f'Snippets that are not in this folder, and are kept: {update.missing}')
    return update


def video_name(file: str) -> str:
    """Name of a video without its folder, also for Windows paths, and without its extension"""
    return re.split(r'[/\\]', file)[-1].rpartition('.')[0]


def is_boundary(names: Sequence[str], position: int, separators_only: bool) -> bool:
    """
    Is it possible to cut the names here? Not in the middle of a word or of a number, so that the
    cameras "left" and "lateral" are not "eft" and "ateral". If there are no separators, a change
    between letters and digits is possible too ("trial01A").
    """
    if position == 0:
        return True
    for name in names:
        before, after = name[position - 1], name[position:position + 1]
        if before.isalnum() and after.isalnum() and (
                separators_only or before.isdigit() == after.isdigit()):
            return False
    return True


def common_starts(names: Sequence[str]) -> List[str]:
    """
    Possible names of the snippet for the videos of a group, from the best one to the worst one:
    what they have in common, cut at a separator, between letters and digits, or anywhere. Empty
    if it is not possible.
    """
    start = os.path.commonprefix(names)
    starts = []
    for separators_only in (True, False):
        position = len(start)
        while not is_boundary(names, position, separators_only):
            position -= 1
        starts.append(start[:position])
    return [*starts, start]


def camera_names(files: List[str], uid: str = '') -> List[str]:
    """Name of the camera of each video of a snippet: what remains after the name of the snippet"""
    names = [video_name(file) for file in files]
    if not (uid and all(name.startswith(uid) for name in names)
            and is_boundary(names, len(uid), separators_only=False)):
        uid = next((start for start in common_starts(names) if start), '')
    return [name[len(uid):] or f'Camera {n}' for n, name in enumerate(names, start=1)]


def find_videos(folder: Path) -> Dict[str, Path]:
    """Videos of a folder and its subfolders, by name. Other files and hidden ones are ignored."""
    videos: Dict[str, Path] = {}
    problems = []
    for path in sorted(folder.rglob('*')):
        name = path.relative_to(folder)
        if (path.suffix.lower() not in VIDEO_SUFFIXES or not path.is_file()
                or any(part.startswith('.') for part in name.parts)):
            continue
        if not is_unicode(str(name)):
            readable = os.fsencode(name).decode('utf-8', 'replace')
            problems.append(f'{readable}: rename this file, some characters of its name can not be '
                            'read')
            continue
        if path.stem in videos:
            other = videos[path.stem].relative_to(folder)
            problems.append(f'{name}: same name as {other}')
        videos[path.stem] = path
    if not videos:
        problems.append('there are no videos')
    raise_problems(folder, problems)
    return videos


def is_unicode(name: str) -> bool:
    """False for some names on Linux, where they can be made of any bytes. They can't be saved"""
    try:
        name.encode()
    except UnicodeEncodeError:
        return False
    return True


def guess_snippets(folder: Union[Path, str]) -> List[Snippets]:
    """
    Guess which part of the names is the snippet, and which one is the camera.

    Once sorted, the videos of a snippet are next to each other. The number of cameras is the size
    of the groups for which the names end in the same way in all the groups, after what the names
    of each group have in common.

    Several sizes can be possible: all of them are returned, starting with the smallest one. The
    last one is always a single camera, in which case each video is a snippet.
    """
    folder = Path(folder).resolve()
    videos = find_videos(folder)
    names = sorted(videos)
    log.info(f'Videos found in {folder}: {len(names)}')
    guesses = []
    for n_cameras in range(2, min(len(names) // 2, MAX_CAMERAS) + 1):
        guess = split_in_groups(names, n_cameras)
        if guess is not None:
            guesses.append(guess)
    if not guesses:
        closest = closest_reading(names)
        if closest is not None and closest.is_valid():
            # The videos of a snippet are not next to each other: "a_left", "a_long_left",
            # "a_long_right", "a_right"
            order = closest.cameras()
            guesses.append({uid: {camera: videos[camera] for camera in order}
                            for uid, videos in closest.snippets.items()})
        elif closest is not None:
            raise InconsistentNames(
                invalid_folder(folder, naming_problems(folder, videos, closest)), closest)
    start = common_starts(names)[0]  # A single snippet, if there is a separator
    if start and 1 < len(names) <= MAX_CAMERAS:
        guesses.append(make_snippets([start], tuple(name[len(start):] for name in names)))
    if not guesses and len(names) > 1:
        raise InconsistentNames(invalid_folder(folder, [
            'the names do not have a common pattern, with the same cameras for each snippet']))
    guesses.append(single_camera(names))
    log.info(f'Number of cameras guessed from the names: {n_cameras_of(guesses[0])}')
    log.info(f'Guess: {describe(guesses[0])}')
    for guess in guesses[1:]:
        log.info(f'Other possibility: {describe(guess)}')
    return guesses


def split_in_groups(names: List[str], n_cameras: int) -> Optional[Snippets]:
    """
    Snippets if the sorted names are groups of this size, with the same cameras. None otherwise
    """
    if len(names) % n_cameras != 0:
        return None
    groups = [names[ix:ix + n_cameras] for ix in range(0, len(names), n_cameras)]
    # Cut in the same way in all the groups
    for way in range(len(common_starts(groups[0]))):
        ends: Optional[Ends] = None
        starts = []
        for group in groups:
            start = common_starts(group)[way]
            group_ends = tuple(name[len(start):] for name in group)
            if not start or group_ends != (ends or group_ends):
                break
            ends = group_ends
            starts.append(start)
        if len(set(starts)) == len(groups):
            return make_snippets(starts, ends)
    return None


def closest_reading(names: List[str]) -> Optional[Reading]:
    """
    When a few names are not like the other ones, find the cameras for which there are the fewest
    problems. None if less than half of the names are in a complete snippet.
    """
    best, fewest_problems = None, len(names)
    sample = names[:1000]
    for n_cameras in range(2, min(len(names) // 2, MAX_CAMERAS) + 1):
        found: Dict[Ends, Set[str]] = defaultdict(set)
        for ix in range(len(sample) - n_cameras + 1):
            group = sample[ix:ix + n_cameras]
            for start in common_starts(group):
                if start:
                    found[tuple(name[len(start):] for name in group)].add(start)
        for ends in sorted(found, key=lambda ends: -len(found[ends]))[:5]:
            reading = split_with_cameras(names, ends)
            missing = reading.missing()
            n_complete = len(reading.snippets) - len(missing)
            n_problems = len(reading.unmatched) + sum(map(len, missing.values()))
            if (n_problems < fewest_problems and n_complete > 1
                    and n_complete * n_cameras >= len(names) / 2):
                best, fewest_problems = reading, n_problems
    return best


def split_with_cameras(names: List[str], cameras: Ends) -> Reading:
    """Snippets when the cameras are known"""
    snippets: Snippets = defaultdict(dict)
    unmatched = []
    longest_first = sorted(cameras, key=len, reverse=True)
    for name in names:
        camera = next((c for c in longest_first if name.endswith(c) and name != c), None)
        if camera is None:
            unmatched.append(name)
        else:
            snippets[name[:len(name) - len(camera)]][camera] = name
    return Reading(dict(snippets), unmatched)


def single_camera(names: List[str]) -> Snippets:
    """Each video is a snippet. The camera has no name."""
    return {name: {'': name} for name in sorted(names)}


def sort_cameras(cameras: Iterable[str]) -> List[str]:
    """The plot of the IMU signal goes after the cameras"""
    return sorted(cameras, key=lambda camera: (camera.lower().endswith('imu'), camera))


def make_snippets(starts: List[str], ends: Ends) -> Snippets:
    """Combine the names of the snippets and the ones of the cameras."""
    order = sort_cameras(ends)
    return {start: {end: start + end for end in order} for start in starts}


def naming_problems(folder: Path, videos: Dict[str, Path], reading: Reading) -> List[str]:
    """Explain which names do not match, when most of them do"""
    example = min(name for files in reading.snippets.values() for name in files.values())
    return [f'{videos[name].relative_to(folder)}: the name is not like the other ones, e.g. '
            f'{example}' for name in reading.unmatched] + [
        f'{uid}: no video for {", ".join(cameras)}' for uid, cameras in reading.missing().items()]


def n_cameras_of(snippets: Snippets) -> int:
    """All the snippets have the same number of cameras: look at the first one."""
    return len(next(iter(snippets.values())))


def describe(snippets: Snippets) -> str:
    """Short description, for the user to confirm the guess"""
    n_snippets, cameras = len(snippets), list(next(iter(snippets.values())))
    text = f'{n_snippets} snippet{"s" * (n_snippets > 1)}, '
    if len(cameras) == 1:
        return text + '1 camera'
    names = ', '.join(cameras[:6]) + (', ...' if len(cameras) > 6 else '')
    return text + f'{len(cameras)} cameras: {names}'


def choose_snippets(folder: Path, n_cameras: Optional[int]) -> Snippets:
    """Best guess, or the one with this number of cameras. Raises a ValueError if there is none."""
    if n_cameras == 1:
        return single_camera(list(find_videos(folder)))
    guesses = guess_snippets(folder)
    if n_cameras is None:
        return guesses[0]
    for guess in guesses:
        if n_cameras_of(guess) == n_cameras:
            return guess
    raise ValueError(f'The names do not match {n_cameras} cameras per snippet')


def invalid_folder(folder: Path, problems: List[str]) -> str:
    """Message with the problems of a folder."""
    return f'The content of {folder} is not valid:\n{list_problems(problems)}'


def raise_problems(folder: Path, problems: List[str]) -> None:
    """Raise a ValueError with all the problems, if there are some."""
    if problems:
        raise ValueError(invalid_folder(folder, problems))


def list_problems(problems: List[str]) -> str:
    """One line per problem. Only the first ones are written."""
    shown = [f'- {p}' for p in problems[:MAX_PROBLEMS]]
    if len(problems) > MAX_PROBLEMS:
        shown.append(f'... and {len(problems) - MAX_PROBLEMS} more')
    return '\n'.join(shown)


def count_frames(path: Path) -> int:
    """Number of frames of a video. Raises an exception if it can not be read."""
    with av.open(str(path)) as container:
        stream = container.streams.video[0]
        # Not all formats store the number of frames
        n_frames = stream.frames or sum(p.size > 0 for p in container.demux(stream))
    if n_frames == 0:
        raise ValueError('no frames')
    return n_frames


def relative_path(path: Path, start: Union[Path, str]) -> str:
    """Location from the folder `start`, with "/" on all the systems."""
    try:
        return Path(os.path.relpath(path, Path(start).resolve())).as_posix()
    except ValueError:  # Another drive, on Windows
        return path.as_posix()
