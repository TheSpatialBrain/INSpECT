"""
Play the videos of a snippet: which frame is displayed, and when to go to the next one.

The images are read by core/video_file.py, and displayed by the MultiVid widget of gui/controls.py,
which receives them with a signal. This is the only file of `core` that needs Qt, for its timer and
its signals.
"""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import List, Optional, Sequence, Set, Tuple, Union
import numpy as np
from PySide6 import QtCore
from core.video_file import VideoFile


ALL_CAMERAS = -2  # -1 is used by Qt when there are no tabs


class VideoReader(QtCore.QObject):
    """
    Play synchronized videos of the same segment, one per camera.

    Only the frames that are displayed are decoded: the ones of the active camera, or of all the
    cameras if it is ALL_CAMERAS.
    """
    # Index of the camera, and its image as an array of shape (height, width, 3)
    frame_ready = QtCore.Signal(int, object)
    read_error = QtCore.Signal(str)
    playing_changed = QtCore.Signal(bool)
    position_changed = QtCore.Signal(int, int)  # Current frame, number of frames

    def __init__(self, interval: int = 30) -> None:
        super().__init__()
        self._videos: List[Optional[VideoFile]] = []
        self._c_frame = 0
        self._camera = 0
        self._failed: Set[int] = set()  # Cameras whose problem was already reported
        self._pool = ThreadPoolExecutor(thread_name_prefix='videos')
        self._timer = QtCore.QTimer(self)
        self._timer.setTimerType(QtCore.Qt.PreciseTimer)
        self._timer.setInterval(interval)
        self._timer.timeout.connect(self.next_frame)

    def open(self, video_files: Sequence[Optional[Union[Path, str]]]) -> List[str]:
        """
        Open the videos of a segment and show its first frame.

        Parameters
        ----------
        video_files: list of path or None
            One per camera, None for the ones which are not available

        Returns
        -------
        errors: list of str
            One message for each of the videos that could not be opened
        """
        self.close()
        errors = []
        for vf in video_files:
            video = None
            if vf is not None:
                try:
                    video = VideoFile(vf)
                except Exception as e:  # Depends on what is wrong with the file
                    errors.append(f'{vf}: {e}')
            self._videos.append(video)
        self.c_frame = 0
        return errors

    def close(self):
        """Close the videos of the snippet. Nothing is displayed until the next call to `open`."""
        self.stop()
        for video in self._videos:
            if video is not None:
                video.close()
        self._videos = []
        self._failed = set()
        self._c_frame = 0
        self.position_changed.emit(0, 0)

    def go_to(self, frame: int):
        """Show this frame. The video goes on from there if it is playing"""
        self.c_frame = min(max(frame, 0), self.n_frames - 1)

    @property
    def n_frames(self) -> int:
        """Number of frames of the longest video"""
        return max((len(v) for v in self._videos if v is not None), default=0)

    @property
    def frame_rate(self) -> Optional[float]:
        """Frames per second, from the metadata of the first available video. None if not known"""
        for video in self._videos:
            if video is not None and video.frame_rate:
                return video.frame_rate
        return None

    @property
    def playing(self) -> bool:
        """False if the video is paused."""
        return self._timer.isActive()

    def start(self):
        """Play from the current frame. Nothing happens if there are no videos."""
        if self.n_frames > 0:
            self._timer.start()
            self.playing_changed.emit(True)

    def stop(self):
        """Pause on the current frame."""
        if self.playing:
            self._timer.stop()
            self.playing_changed.emit(False)

    def change_speed(self, interval: int):
        """Set the time between two frames, in ms. Does not start the video if it is stopped."""
        self._timer.setInterval(interval)

    def prev_frame(self):
        """After the first frame, go to the last one."""
        self.c_frame -= 1

    def next_frame(self):
        """Called by the timer while playing. After the last frame, go to the first one."""
        self.c_frame += 1

    @property
    def camera(self) -> int:
        """Index of the camera on display, or ALL_CAMERAS. Its image is sent when it changes."""
        return self._camera

    @camera.setter
    def camera(self, value: int):
        self._camera = value
        self.show_frame()

    @property
    def c_frame(self) -> int:
        """Current frame, the same for all the cameras. Its image is sent when it changes."""
        return self._c_frame

    @c_frame.setter
    def c_frame(self, value: int):
        if value < 0:
            value = self.n_frames - 1
        elif value >= self.n_frames:
            value = 0
        self._c_frame = value
        self.position_changed.emit(value, self.n_frames)
        self.show_frame()

    def show_frame(self):
        """Send the current frame of the active camera, or of all of them"""
        cameras = range(len(self._videos)) if self._camera == ALL_CAMERAS else [self._camera]
        cameras = [c for c in cameras
                   if 0 <= c < len(self._videos) and self._videos[c] is not None]
        # Each video is only read by one thread. They really run at the same time, as the videos
        # are not decoded by Python
        n_shown = 0
        read = map if len(cameras) == 1 else self._pool.map
        for camera, (frame, error) in zip(cameras, read(self._read_frame, cameras), strict=True):
            if frame is not None:
                n_shown += 1
                self.frame_ready.emit(camera, frame)
            elif camera not in self._failed:
                self._failed.add(camera)
                self.read_error.emit(error)
        if cameras and n_shown == 0:  # The other cameras can still be played
            self.stop()

    def _read_frame(self, camera: int) -> Tuple[Optional[np.ndarray], str]:
        """Current frame of a camera, or None and an error message"""
        video = self._videos[camera]
        # A camera can be a few frames shorter than the other ones: stay on its last frame
        ix = min(self._c_frame, len(video) - 1)
        try:
            return video[ix], ''
        except Exception as e:  # Depends on what is wrong with the file
            return None, f'Can not read frame {ix} of {video.file}: {e}'
