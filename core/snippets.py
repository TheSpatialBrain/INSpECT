"""
Create an annotation file from a folder of video snippets, or update it.

The names of the videos can follow any pattern, as long as they are made of the name of the snippet
followed by something specific to each camera. See the "Snippets" section of the README.
"""
import os
import re
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Dict, FrozenSet, Iterator, List, NamedTuple, Optional, Set, Tuple, Union
import av
from core.crud import save_json, save_version
from core.models import Frames, Segment, VideoBase

VIDEO_SUFFIXES = ('.avi', '.mp4', '.mov', '.mkv', '.m4v', '.mpg', '.mpeg', '.wmv', '.webm')
SEPARATORS = '-_. '
# Optional: only used to fill the subject, date and session, if the name of the snippet is like
# 20211213_AM-RF012-00-0275967-0276543
DETAILS_REGEX = re.compile(
    r'(?P<session>(?P<date>\d{8})_[^-]+-(?P<subject>[^-]+)-\d+)-\d+-\d+', re.ASCII)
MAX_PROBLEMS = 10

# Name of each video, without extension, by snippet and by camera
Snippets = Dict[str, Dict[str, str]]


def generate_annotation_file(folder: Union[Path, str], json_path: Union[Path, str],
                             overwrite: bool = False, n_cameras: Optional[int] = None) -> Path:
    """
    Create an annotation file, without any annotation, from all the snippets of a folder.

    Parameters
    ----------
    folder: path
        Folder containing the videos. Its subfolders are included
    json_path: path
        File to create
    overwrite: bool
        Replace the json file if it already exists, after saving it in the history
    n_cameras: int, optional
        Number of videos per snippet. Guessed from the names by default

    Returns
    -------
    json_path: Path
        File that was created

    Raises
    ------
    ValueError
        The content of the folder is not consistent. The message lists the problems
    FileExistsError
        The json file already exists, and overwrite is False
    """
    json_path = Path(json_path)
    content = VideoBase(segments=read_snippets(folder, json_path.parent, n_cameras))
    if json_path.exists():
        if not overwrite:
            raise FileExistsError(f'{json_path} already exists')
        save_version(json_path)
    save_json(content, json_path)
    return json_path


def read_snippets(folder: Union[Path, str], json_dir: Union[Path, str],
                  n_cameras: Optional[int] = None) -> List[Segment]:
    """
    List the snippets of a folder and of its subfolders, after checking that they are consistent.
    The paths of the videos are relative to json_dir, so that both can be moved together.
    """
    folder = Path(folder).resolve()
    paths = find_videos(folder)
    snippets = choose_snippets(folder, guess_snippets(folder), n_cameras)
    segments = []
    problems = []
    for uid, videos in sorted(snippets.items()):
        n_frames = {}
        for camera, name in videos.items():
            try:
                n_frames[camera] = count_frames(paths[name])
            except (OSError, ValueError, IndexError) as e:  # Includes the errors of av
                problems.append(f'{paths[name].relative_to(folder)}: can not be read ({e})')
        if len(set(n_frames.values())) > 1:
            counts = ', '.join(f'{n} for {camera}' for camera, n in n_frames.items())
            problems.append(f'{uid}: the videos do not have the same number of frames ({counts})')
        if problems:
            continue
        segments.append(Segment(
            **read_details(uid),
            uid=uid,
            folder='.',
            files=[relative_path(paths[name], json_dir) for name in videos.values()],
            frames=Frames(begin=0, end=next(iter(n_frames.values()))),
            annotations=[]))
    raise_problems(folder, problems)
    return segments


class Update(NamedTuple):
    "Result of an update, in number of snippets"
    added: int
    moved: int  # Same snippet, but the location or the list of its videos has changed
    missing: int  # Not in the folder. They are kept, with their annotations


def update_from_snippets(vb: VideoBase, snippets: List[Segment]) -> Update:
    """
    Add the new snippets of a folder to the content of an annotation file, and update the location
    of the videos of the other ones. Annotations are not modified, and nothing is removed.

    Snippets are recognized by the names of their videos, or by their own name.
    """
    def video_names(segment: Segment) -> Set[str]:
        # Also with Windows paths
        return {re.split(r'[/\\]', file)[-1].rpartition('.')[0] for file in segment.files}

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
    return Update(len(snippets) - len(known), moved, n_before - len(known))


def read_details(uid: str) -> Dict[str, str]:
    match = DETAILS_REGEX.fullmatch(uid)
    try:
        date = datetime.strptime(match['date'], '%Y%m%d').strftime('%d/%m/%Y')
    except (TypeError, ValueError):  # Another pattern
        return {'subject': '', 'date': '', 'session': ''}
    return {'subject': match['subject'], 'date': date, 'session': match['session']}


def find_videos(folder: Path) -> Dict[str, Path]:
    "Videos of a folder and its subfolders, by name. Other files and hidden ones are ignored."
    videos: Dict[str, Path] = {}
    problems = []
    for path in sorted(folder.rglob('*')):
        name = path.relative_to(folder)
        if (path.suffix.lower() not in VIDEO_SUFFIXES or not path.is_file()
                or any(part.startswith('.') for part in name.parts)):
            continue
        if path.stem in videos:
            other = videos[path.stem].relative_to(folder)
            problems.append(f'{name}: same name as {other}')
        videos[path.stem] = path
    if not videos:
        problems.append('there are no videos')
    raise_problems(folder, problems)
    return videos


# Guess of the snippets and cameras
def guess_snippets(folder: Union[Path, str]) -> List[Snippets]:
    """
    Guess which part of the names is the snippet, and which one is the camera.

    The names must be all the combinations of some snippets and some cameras. There can be several
    ways to split them: all of them are returned, starting with the most likely one. The last one
    is always a single camera, in which case each video is a snippet.
    """
    folder = Path(folder).resolve()
    videos = find_videos(folder)
    names = set(videos)
    guesses: List[Snippets] = []
    partial: Tuple[int, Set[str], FrozenSet[str]] = (0, set(), frozenset())
    # Between separators if possible: "cam_12" and "cam_13" should not become "cam_1" + "2" or "3"
    for only_separators in (True, False):
        complete: Dict[int, Tuple[Set[str], FrozenSet[str]]] = {}
        for snippets, cameras in combinations(names, only_separators):
            covered = len(snippets) * len(cameras)
            if covered == len(names):
                # Same snippets with a different limit: "x-cam" + "_1" and "x" + "-cam_1"
                other = complete.get(len(cameras))
                if other is None or sum(map(len, cameras)) > sum(map(len, other[1])):
                    complete[len(cameras)] = snippets, cameras
            elif (covered, sum(map(len, cameras))) > (partial[0], sum(map(len, partial[2]))):
                partial = covered, snippets, cameras
        # The camera is the last part that varies: the fewer cameras, the longer the snippet name
        guesses = [make_snippets(*complete[n]) for n in sorted(complete)]
        if guesses:
            break
    if not guesses and partial[0] >= len(names) / 2:
        raise_problems(folder, naming_problems(folder, videos, *partial[1:]))
    # Can be a coincidence: only between separators if there is a better guess
    start = common_start(names, only_separators=len(guesses) > 0)
    if start is not None:
        guesses.append(make_snippets({start}, frozenset(n[len(start):] for n in names)))
    if len(names) > 1 or not guesses:
        guesses.append({name: {'': name} for name in sorted(names)})
    return guesses


def combinations(names: Set[str],
                 only_separators: bool) -> Iterator[Tuple[Set[str], FrozenSet[str]]]:
    """
    Sets of at least two beginnings and two ends of names, such that all their combinations exist.
    """
    ends = defaultdict(set)
    beginnings = defaultdict(set)
    for name in names:
        for n in range(1, len(name) + 1):
            if n == len(name) or not only_separators or name[n] in SEPARATORS:
                ends[name[:n]].add(name[n:])
                beginnings[name[n:]].add(name[:n])
    for cameras in {frozenset(e) for e in ends.values() if len(e) > 1}:
        by_size = sorted((beginnings[end] for end in cameras), key=len)
        if len(by_size[0]) < 2:
            continue
        snippets = set.intersection(*by_size)
        if len(snippets) < 2:
            continue
        # Each name must be a single combination
        if len({s + c for s in snippets for c in cameras}) == len(snippets) * len(cameras):
            yield snippets, cameras


def common_start(names: Set[str], only_separators: bool) -> Optional[str]:
    "Name of the snippet if there is only one, or None if the names have nothing in common"
    if len(names) < 2:
        return None
    common = os.path.commonprefix(sorted(names))
    limits = [n for n in range(1, len(common) + 1)
              if all(n == len(name) or name[n] in SEPARATORS for name in names)]
    if only_separators and not limits:
        return None
    start = common[:limits[-1]] if limits else common
    # "x-cam_1" and "x-cam_2" are the cameras "cam_1" and "cam_2" of "x"
    start = re.sub(rf'(?<=.)[{re.escape(SEPARATORS)}]+(cam|camera|view)$', '', start, flags=re.I)
    return start or None


def camera_name(end: str) -> str:
    return end.strip(SEPARATORS) or end or 'main'


def make_snippets(snippets: Set[str], cameras: FrozenSet[str]) -> Snippets:
    ends = {camera_name(end): end for end in cameras}
    if len(ends) < len(cameras):  # Only differ by their separators
        ends = {end or 'main': end for end in cameras}
    # The plot of the IMU signal goes after the cameras
    order = sorted(ends, key=lambda c: (re.split(f'[{re.escape(SEPARATORS)}]', c.lower())[-1]
                                        == 'imu', c))
    return {snippet: {camera: snippet + ends[camera] for camera in order}
            for snippet in sorted(snippets)}


def naming_problems(folder: Path, videos: Dict[str, Path], snippets: Set[str],
                    cameras: FrozenSet[str]) -> List[str]:
    "Explain why some names do not match, when most of them do"
    known = {s + c for s in snippets for c in cameras}
    incomplete = defaultdict(set)
    unknown = []
    for name in sorted(set(videos) - known):
        end = max((c for c in cameras if c and name.endswith(c) and name != c), key=len, default='')
        if end:
            incomplete[name[:-len(end)]].add(end)
        else:
            unknown.append(f'{videos[name].relative_to(folder)}: the name is not like the other '
                           f'ones, e.g. {min(known)}')
    return unknown + [
        f'{snippet}: no video for {", ".join(sorted(map(camera_name, cameras - ends)))}'
        for snippet, ends in incomplete.items()]


def n_cameras_of(snippets: Snippets) -> int:
    return len(next(iter(snippets.values())))


def describe(snippets: Snippets) -> str:
    "Short description, for the user to confirm the guess"
    n_snippets, cameras = len(snippets), list(next(iter(snippets.values())))
    text = f'{n_snippets} snippet{"s" * (n_snippets > 1)}, '
    if len(cameras) == 1:
        return text + '1 camera'
    names = ', '.join(cameras[:6]) + (', ...' if len(cameras) > 6 else '')
    return text + f'{len(cameras)} cameras: {names}'


def choose_snippets(folder: Path, guesses: List[Snippets], n_cameras: Optional[int]) -> Snippets:
    if n_cameras is None:
        if n_cameras_of(guesses[0]) == 1 and len(guesses[0]) > 1:
            raise_problems(folder, ['the names do not have a common pattern, with the same cameras '
                                    'for each snippet. If there is only one camera, it has to be '
                                    'specified'])
        return guesses[0]
    for guess in guesses:
        if n_cameras_of(guess) == n_cameras:
            return guess
    raise_problems(folder, [f'the names do not match {n_cameras} cameras per snippet'])


def raise_problems(folder: Path, problems: List[str]) -> None:
    if problems:
        raise ValueError(f'The content of {folder} is not valid:\n{list_problems(problems)}')


def list_problems(problems: List[str]) -> str:
    shown = [f'- {p}' for p in problems[:MAX_PROBLEMS]]
    if len(problems) > MAX_PROBLEMS:
        shown.append(f'... and {len(problems) - MAX_PROBLEMS} more')
    return '\n'.join(shown)


def count_frames(path: Path) -> int:
    with av.open(str(path)) as container:
        stream = container.streams.video[0]
        # Not all formats store the number of frames
        n_frames = stream.frames or sum(p.size > 0 for p in container.demux(stream))
    if n_frames == 0:
        raise ValueError('no frames')
    return n_frames


def relative_path(path: Path, start: Union[Path, str]) -> str:
    try:
        return Path(os.path.relpath(path, Path(start).resolve())).as_posix()
    except ValueError:  # Another drive, on Windows
        return path.as_posix()
