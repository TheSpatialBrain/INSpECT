import pytest
from conftest import N_FRAMES, decode, frame_id, make_video
from core.video_reader import VideoReader


@pytest.fixture
def reader(qtbot):
    reader = VideoReader()
    reader.shown = []
    reader.frame_ready.connect(lambda camera, im: reader.shown.append((camera, decode(im))))
    yield reader
    reader.close()


def test_frames_are_the_requested_ones(reader, videos):
    assert reader.open(videos) == []
    assert reader.n_frames == N_FRAMES
    for frame in [0, 1, 2, 35, 3, N_FRAMES - 1, 0, 20, 19, 18]:
        reader.c_frame = frame
        assert reader.shown[-1] == (0, frame_id(0, frame))


def test_loops_in_both_directions(reader, videos):
    reader.open(videos)
    reader.prev_frame()
    assert reader.c_frame == N_FRAMES - 1
    reader.next_frame()
    assert reader.c_frame == 0


def test_changing_camera_while_stopped_shows_it(reader, videos):
    reader.open(videos)
    reader.c_frame = 12
    reader.camera = 2
    assert reader.shown[-1] == (2, frame_id(2, 12))


@pytest.mark.parametrize('begin, end, expected', [
    (10, 20, (10, 20)),
    (10, None, (10, N_FRAMES)),
    (10, 1000, (10, N_FRAMES)),
    (1000, 2000, (0, N_FRAMES))])  # Clip already cut from a longer video
def test_frame_range(reader, videos, begin, end, expected):
    reader.open(videos, begin, end)
    assert (reader.begin, reader.end) == expected
    assert reader.shown[-1] == (0, frame_id(0, expected[0]))
    reader.prev_frame()
    assert reader.shown[-1] == (0, frame_id(0, expected[1] - 1))


def test_speed_does_not_start_the_video(reader, videos):
    reader.open(videos)
    reader.change_speed(100)
    assert not reader.playing
    reader.start()
    reader.change_speed(10)
    assert reader.playing


def test_playing(qtbot, reader, videos):
    reader.change_speed(5)
    reader.open(videos)
    reader.start()
    qtbot.waitUntil(lambda: len(reader.shown) > N_FRAMES + 2)
    assert [f for _, f in reader.shown[:N_FRAMES + 2]] == [*range(N_FRAMES), 0, 1]


def test_unavailable_cameras(reader, videos, tmp_path):
    corrupted = tmp_path / 'corrupted.avi'
    corrupted.write_bytes(b'not a video')
    errors = reader.open([None, corrupted, videos[2]])
    assert len(errors) == 1 and 'corrupted.avi' in errors[0]
    assert reader.shown == []
    reader.camera = 2
    assert reader.shown == [(2, frame_id(2, 0))]


def test_shorter_camera_stays_on_its_last_frame(reader, videos, tmp_path):
    make_video(tmp_path / 'short.avi', 1, n_frames=30)
    reader.open([videos[0], tmp_path / 'short.avi'])
    reader.camera = 1
    reader.c_frame = N_FRAMES - 1
    assert reader.shown[-1] == (1, frame_id(1, 29))


def test_nothing_to_play(reader):
    reader.start()
    reader.next_frame()
    assert not reader.playing and reader.shown == []
