"""
Read the frames of a video by their number.

The list of the frames is read from the file itself, and not estimated from its duration. The last
frames are then not lost, and the videos that do not start at 0 or whose frame rate is not constant
are read correctly.
"""
from bisect import bisect_left
from collections import OrderedDict
from pathlib import Path
from typing import Iterator, List, Optional, Tuple, Union
import av
import numpy as np

# To go backwards without decoding the same frames again
CACHE_SIZE = 8
# Decode the frames in between instead of searching for the closest key frame
MAX_FORWARD = 32


class VideoFile:
    """Sequence of images, as arrays of shape (height, width, 3)"""

    def __init__(self, path: Union[Path, str]) -> None:
        self.file = str(path)
        self._container = None
        self._open()
        try:
            self._times = self._read_times()
            # Without reliable times, frames are counted from the beginning of the video
            self._n_frames = len(self._times) or sum(1 for _ in self._decode_all())
            if self._n_frames == 0:
                raise ValueError('there are no frames in this file')
            self._open()  # Back to the beginning
        except BaseException:
            self._container.close()
            raise
        self._cache: OrderedDict[int, av.VideoFrame] = OrderedDict()
        # Next frames, with their number. None if they have to be searched for
        self._frames: Optional[Iterator[Tuple[int, av.VideoFrame]]] = None
        self._position = -1  # Last frame that was decoded

    def _open(self) -> None:
        """Open the file, or open it again to go back to the beginning."""
        if self._container is not None:
            self._container.close()
        self._container = av.open(self.file)
        if not self._container.streams.video:
            self._container.close()
            raise ValueError('there is no video in this file')
        self._stream = self._container.streams.video[0]

    def _read_times(self) -> List[int]:
        """
        Presentation time of each frame, which identifies it. They are not always stored in order.
        Empty if they can not be used.
        """
        if self._container.format.name in ('mpeg', 'mpegts'):  # Changes after a seek
            return []
        times = [p.pts for p in self._container.demux(self._stream)
                 if p.size > 0 and not p.is_discard]
        if None in times or len(set(times)) < len(times):
            return []
        return sorted(times)

    def __len__(self) -> int:
        """Number of frames."""
        return self._n_frames

    @property
    def frame_rate(self) -> Optional[float]:
        """Frames per second. None if it is not known"""
        rate = self._stream.average_rate
        return float(rate) if rate else None

    def close(self) -> None:
        """Has to be called: the system limits the number of open files."""
        self._frames = None
        self._cache.clear()
        self._container.close()

    def __getitem__(self, ix: int) -> np.ndarray:
        """Image number ix, from 0. Raises an exception if it can not be decoded."""
        if not 0 <= ix < len(self):
            raise IndexError(f'there is no frame {ix}')
        if ix not in self._cache:
            self._decode(ix)
        # Some widths leave a gap between the rows, that the interface does not expect
        return np.ascontiguousarray(self._cache[ix].to_ndarray(format='rgb24'))

    def _decode(self, ix: int) -> None:
        """Decode the frames up to this one"""
        if self._frames is None or not self._position < ix <= self._position + MAX_FORWARD:
            self._frames = self._decode_from(ix) if self._times else self._decode_all()
        if self._decode_until(ix):
            return
        # The key frame was after this one: start from the beginning
        self._frames = self._decode_all()
        if not self._decode_until(ix):
            raise ValueError('this frame can not be decoded')

    def _decode_from(self, ix: int) -> Iterator[Tuple[int, av.VideoFrame]]:
        """Start from the key frame before this one"""
        self._container.seek(self._times[ix], stream=self._stream)
        return self._identified_frames()

    def _decode_all(self) -> Iterator[Tuple[int, av.VideoFrame]]:
        """Decode from the beginning of the video."""
        self._open()
        if self._times:
            return self._identified_frames()
        return enumerate(self._container.decode(self._stream))

    def _identified_frames(self) -> Iterator[Tuple[int, av.VideoFrame]]:
        """Find the number of the frames from their time, after going to any place of the video."""
        for frame in self._container.decode(self._stream):
            if frame.pts is not None:
                ix = bisect_left(self._times, frame.pts)
                if ix < len(self._times) and self._times[ix] == frame.pts:
                    yield ix, frame

    def _decode_until(self, ix: int) -> bool:
        """Return False if the frame was not found"""
        frames, self._frames = self._frames, None  # In case of error, or at the end of the video
        for position, frame in frames:
            self._cache[position] = frame
            self._cache.move_to_end(position)
            while len(self._cache) > CACHE_SIZE:
                self._cache.popitem(last=False)
            if position >= ix:
                self._frames, self._position = frames, position
                return position == ix
        return False
