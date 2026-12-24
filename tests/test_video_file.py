from fractions import Fraction
import av
import numpy as np
import pytest
from conftest import N_BITS, decode, encode
from core.video_file import VideoFile

N = 70


def make(path, codec, times=None, frame_rate=30):
    "Each image contains its own number. times: presentation time of each frame, in ms"
    try:
        container = av.open(str(path), 'w')
        stream = container.add_stream(codec, rate=frame_rate)
    except (av.error.FFmpegError, ValueError) as e:
        pytest.skip(f'{codec} is not available: {e}')
    with container:
        context = stream.codec_context
        context.width, context.height, context.pix_fmt = N_BITS * 16, 64, 'yuv420p'
        context.gop_size = 25
        if times is not None:
            context.time_base = Fraction(1, 1000)
        for i in range(N):
            frame = av.VideoFrame.from_ndarray(encode(i), format='rgb24')
            if times is not None:
                frame.pts, frame.time_base = times[i], Fraction(1, 1000)
            container.mux(stream.encode(frame))
        container.mux(stream.encode())
    return path


def check(video):
    "All the frames, in several orders"
    assert len(video) == N
    order = [*range(N), *reversed(range(N)), 60, 3, 69, 0, 50, 20, 19, 21, 68, 69, 0]
    assert [decode(video[ix]) for ix in order] == order
    video.close()


@pytest.mark.parametrize('name, codec', [
    ('a.avi', 'mpeg4'), ('a.mp4', 'mpeg4'), ('a.mp4', 'libx264'), ('a.mov', 'libx264'),
    ('a.mkv', 'libx264'), ('a.webm', 'libvpx'), ('a.mpg', 'mpeg1video'), ('a.wmv', 'wmv2')])
def test_formats(tmp_path, name, codec):
    check(VideoFile(make(tmp_path / name, codec)))


@pytest.mark.parametrize('times', [
    [2000 + 33 * i for i in range(N)],  # Does not start at 0
    [33 * i + 6 * (i % 5) for i in range(N)],  # The frame rate is not constant
    [33 * i + 5000 * (i > 30) for i in range(N)]])  # Interruption
@pytest.mark.parametrize('name', ['a.mkv', 'a.mp4'])
def test_times(tmp_path, times, name):
    check(VideoFile(make(tmp_path / name, 'libx264', times)))


@pytest.mark.parametrize('width', [150, 1440])
def test_width(tmp_path, width):
    "The rows of the images are next to each other in memory, which the interface needs"
    with av.open(str(tmp_path / 'a.avi'), 'w') as container:
        stream = container.add_stream('mpeg4', rate=30)
        context = stream.codec_context
        context.width, context.height, context.pix_fmt = width, 64, 'yuv420p'
        frame = av.VideoFrame.from_ndarray(np.zeros((64, width, 3), np.uint8), format='rgb24')
        container.mux(stream.encode(frame))
        container.mux(stream.encode())
    image = VideoFile(tmp_path / 'a.avi')[0]
    assert image.shape == (64, width, 3) and image.flags.c_contiguous


def test_frame_rate(tmp_path):
    assert VideoFile(make(tmp_path / 'a.avi', 'mpeg4', frame_rate=25)).frame_rate == 25


def test_invalid(tmp_path):
    (tmp_path / 'a.avi').write_bytes(b'not a video')
    with pytest.raises((OSError, ValueError)):
        VideoFile(tmp_path / 'a.avi')
    with pytest.raises(OSError):
        VideoFile(tmp_path / 'missing.avi')
    video = VideoFile(make(tmp_path / 'b.avi', 'mpeg4'))
    for ix in (-1, N):
        with pytest.raises(IndexError):
            video[ix]
