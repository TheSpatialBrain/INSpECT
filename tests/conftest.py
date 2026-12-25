import json
import os
import av
import numpy as np
import pytest
from core.models import VideoBase

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

N_FRAMES = 40
N_CAMERAS = 3
N_BITS = 8


def encode(value: int) -> np.ndarray:
    "Image in which a number is written in binary, as black or white vertical bands"
    bits = [(value >> b) & 1 for b in range(N_BITS)]
    row = np.repeat(np.array(bits, dtype=np.uint8) * 255, 16)
    return np.broadcast_to(row[None, :, None], (64, len(row), 3)).copy()


def decode(image: np.ndarray) -> int:
    return sum(int(image[32, b * 16 + 8].mean() > 127) << b for b in range(N_BITS))


def frame_id(camera: int, frame: int) -> int:
    "Number written in a frame: identifies both the camera and the frame"
    return camera * 64 + frame


def make_video(path, camera, n_frames=N_FRAMES, frame_rate=30):
    with av.open(str(path), 'w') as container:
        stream = container.add_stream('mpeg4', rate=frame_rate)
        codec = stream.codec_context
        codec.width, codec.height, codec.pix_fmt = N_BITS * 16, 64, 'yuv420p'
        for i in range(n_frames):
            image = av.VideoFrame.from_ndarray(encode(frame_id(camera, i)), format='rgb24')
            container.mux(stream.encode(image))
        container.mux(stream.encode())


@pytest.fixture(scope='session')
def videos(tmp_path_factory):
    folder = tmp_path_factory.mktemp('videos')
    paths = [folder / f'cam{c}.avi' for c in range(N_CAMERAS)]
    for c, path in enumerate(paths):
        make_video(path, c)
    return [str(p) for p in paths]


@pytest.fixture
def segment(videos):
    def _segment(uid='seg', annotations=(), files=None, begin=0, end=N_FRAMES, folder='.'):
        return {
            'subject': 'RF1', 'date': '01/04/2022', 'session': 'test', 'uid': uid,
            'folder': folder, 'files': videos if files is None else files,
            'frames': {'begin': begin, 'end': end},
            'annotations': [{'user': a[0], 'date': a[1], 'labels': a[2]} for a in annotations],
        }
    return _segment


@pytest.fixture
def write_json(tmp_path):
    def _write(content, name='base.json'):
        path = tmp_path / name
        path.write_text(json.dumps(content), encoding='utf-8')
        return str(path)
    return _write


@pytest.fixture
def make_vb(segment):
    def _make(*annotations):
        segs = [segment(uid=str(i), annotations=a) for i, a in enumerate(annotations)]
        return VideoBase.model_validate({'segments': segs})
    return _make
