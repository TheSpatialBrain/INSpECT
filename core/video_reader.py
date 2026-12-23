from pathlib import Path
from typing import List, Optional, Sequence, Union
import numpy as np
from pims import PyAVReaderTimed
from PySide6 import QtCore


class VideoReader(QtCore.QObject):
    """
    Play synchronized videos of the same segment, one per camera.

    Only the frames of the active camera are decoded, as it is the only one on display.
    """
    # Index of the camera, and its image as an array of shape (height, width, 3)
    frame_ready = QtCore.Signal(int, object)
    read_error = QtCore.Signal(str)

    def __init__(self, interval: int = 30) -> None:
        super().__init__()
        self._videos: List[Optional[PyAVReaderTimed]] = []
        self._c_frame = 0
        self._camera = 0
        self.begin = 0
        self.end = 0  # Excluded
        self._timer = QtCore.QTimer(self)
        self._timer.setInterval(interval)
        self._timer.timeout.connect(self.next_frame)

    def open(self, video_files: Sequence[Optional[Union[Path, str]]], begin: int = 0,
             end: Optional[int] = None) -> List[str]:
        """
        Open the videos of a segment and show its first frame.

        Parameters
        ----------
        video_files: list of path or None
            One per camera, None for the ones which are not available
        begin: int
            First frame. Ignored if the videos are shorter than that
        end: int, optional
            Last frame, excluded. Defaults to the end of the videos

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
                    video = PyAVReaderTimed(str(vf))
                except Exception as e:  # Depends on what is wrong with the file
                    errors.append(f'{vf}: {e}')
            self._videos.append(video)
        n_frames = self.n_frames
        self.begin = begin if 0 <= begin < n_frames else 0
        self.end = n_frames if end is None else min(end, n_frames)
        if self.end <= self.begin:
            self.end = n_frames
        self.c_frame = self.begin
        return errors

    def close(self):
        self.stop()
        for video in self._videos:
            if video is not None:
                video.close()
        self._videos = []
        self.begin = self.end = self._c_frame = 0

    @property
    def n_frames(self) -> int:
        "Number of frames of the longest video"
        return max((len(v) for v in self._videos if v is not None), default=0)

    @property
    def playing(self) -> bool:
        return self._timer.isActive()

    def start(self):
        if self.end > self.begin:
            self._timer.start()

    def stop(self):
        self._timer.stop()

    def change_speed(self, interval: int):
        "Set the time between two frames, in ms. Does not start the video if it is stopped."
        self._timer.setInterval(interval)

    def prev_frame(self):
        self.c_frame -= 1

    def next_frame(self):
        self.c_frame += 1

    @property
    def camera(self) -> int:
        return self._camera

    @camera.setter
    def camera(self, value: int):
        self._camera = value
        self.show_frame()

    @property
    def c_frame(self) -> int:
        return self._c_frame

    @c_frame.setter
    def c_frame(self, value: int):
        if value < self.begin:
            value = self.end - 1
        elif value >= self.end:
            value = self.begin
        self._c_frame = value
        self.show_frame()

    def show_frame(self):
        "Send the current frame of the active camera"
        if not 0 <= self._camera < len(self._videos):
            return
        video = self._videos[self._camera]
        if video is None:
            return
        # A camera can be a few frames shorter than the other ones: stay on its last frame
        ix = min(self._c_frame, len(video) - 1)
        try:
            frame = np.ascontiguousarray(video[ix])
        except Exception as e:  # Depends on what is wrong with the file
            self.stop()
            self.read_error.emit(f'Can not read frame {ix} of {video.file}: {e}')
            return
        self.frame_ready.emit(self._camera, frame)
