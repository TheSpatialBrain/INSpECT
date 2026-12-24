"""
Create an annotation file from a folder of video snippets.

The mandatory names of the snippets are described in the "Snippets" section of the README.
"""
import os
import re
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Union
import av
from core.crud import save_json, save_version
from core.models import Frames, Segment, VideoBase

VIDEO_SUFFIXES = ('.avi', '.mp4', '.mov', '.mkv', '.m4v', '.mpg', '.mpeg', '.wmv', '.webm')
NAME_FORMAT = 'YYYYMMDD_AM-SUBJECT-NN-START-END-cam_CAMERA'
NAME_REGEX = re.compile(
    r'(?P<uid>(?P<session>(?P<date>\d{8})_(?:AM|PM)-(?P<subject>[^-\s]+)-\d+)'
    r'-(?P<start>\d+)-(?P<end>\d+))-cam_(?P<camera>[^-\s]+)', re.ASCII)
MAX_PROBLEMS = 10


def generate_annotation_file(folder: Union[Path, str], json_path: Union[Path, str],
                             overwrite: bool = False) -> Path:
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
    content = VideoBase(segments=read_snippets(folder, json_path.parent))
    if json_path.exists():
        if not overwrite:
            raise FileExistsError(f'{json_path} already exists')
        save_version(json_path, datetime.now().strftime('%Y_%m_%d-%H_%M_%S'))
    save_json(content, json_path)
    return json_path


def read_snippets(folder: Union[Path, str], json_dir: Union[Path, str]) -> List[Segment]:
    """
    List the snippets of a folder and of its subfolders, after checking that they are consistent.
    The paths of the videos are relative to json_dir, so that both can be moved together.
    """
    folder = Path(folder).resolve()
    snippets = group_videos(folder)
    segments = []
    problems = []
    for uid, videos in sorted(snippets.items()):
        n_frames = {}
        for camera, path in videos.items():
            try:
                n_frames[camera] = count_frames(path)
            except (OSError, ValueError, IndexError) as e:  # Includes the errors of av
                problems.append(f'{path.relative_to(folder)}: can not be read ({e})')
        if len(set(n_frames.values())) > 1:
            counts = ', '.join(f'{n} for cam_{camera}' for camera, n in n_frames.items())
            problems.append(f'{uid}: the videos do not have the same number of frames ({counts})')
        if problems:
            continue
        match = NAME_REGEX.fullmatch(next(iter(videos.values())).stem)
        segments.append(Segment(
            subject=match['subject'],
            date=datetime.strptime(match['date'], '%Y%m%d').strftime('%d/%m/%Y'),
            session=match['session'],
            uid=uid,
            folder='.',
            files=[relative_path(path, json_dir) for path in videos.values()],
            frames=Frames(begin=0, end=next(iter(n_frames.values()))),
            annotations=[]))
    raise_problems(folder, problems)
    return segments


def group_videos(folder: Path) -> Dict[str, Dict[str, Path]]:
    "Videos of each snippet, by camera, from their names. Other files and hidden ones are ignored."
    paths = [p for p in sorted(folder.rglob('*'))
             if p.suffix.lower() in VIDEO_SUFFIXES and p.is_file()
             and not any(part.startswith('.') for part in p.relative_to(folder).parts)]
    snippets: Dict[str, Dict[str, Path]] = {}
    problems = []
    for path in paths:
        name = path.relative_to(folder)
        match = NAME_REGEX.fullmatch(path.stem)
        if match is None:
            problems.append(f'{name}: the name is not like {NAME_FORMAT}')
            continue
        try:
            datetime.strptime(match['date'], '%Y%m%d')
        except ValueError:
            problems.append(f'{name}: {match["date"]} is not a date (YYYYMMDD)')
        if int(match['start']) >= int(match['end']):
            problems.append(f'{name}: START is not smaller than END')
        videos = snippets.setdefault(match['uid'], {})
        if match['camera'] in videos:
            other = videos[match['camera']].relative_to(folder)
            problems.append(f'{name}: same snippet and camera as {other}')
        videos[match['camera']] = path
    if not paths:
        problems.append('there are no videos')
    if not problems:  # Otherwise, these ones may only be consequences of the previous ones
        cameras = {camera for videos in snippets.values() for camera in videos}
        for uid, videos in sorted(snippets.items()):
            missing = sorted(cameras - set(videos))
            if missing:
                problems.append(f'{uid}: no video for {", ".join(f"cam_{c}" for c in missing)}')
    raise_problems(folder, problems)
    # The plot of the IMU signal goes after the cameras
    return {uid: dict(sorted(videos.items(), key=lambda v: (v[0].lower() == 'imu', v[0])))
            for uid, videos in snippets.items()}


def raise_problems(folder: Path, problems: List[str]) -> None:
    if problems:
        shown = [f'- {p}' for p in problems[:MAX_PROBLEMS]]
        if len(problems) > MAX_PROBLEMS:
            shown.append(f'... and {len(problems) - MAX_PROBLEMS} more')
        raise ValueError(f'The content of {folder} is not valid:\n' + '\n'.join(shown))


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
