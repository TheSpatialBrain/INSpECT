import json
from pathlib import Path
import pytest
from conftest import N_FRAMES, make_video
from core.crud import list_versions, load_videobase, resolve_video_path
from core.snippets import generate_annotation_file, read_snippets

UIDS = ['20211213_AM-RF012-00-0275967-0276543', '20211214_PM-RF010-01-0148266-0148874']


@pytest.fixture
def folder(tmp_path, videos):
    "Two snippets with three cameras, in different subfolders"
    folder = tmp_path / 'snippets'
    for uid, subfolder in zip(UIDS, ['.', 'more/again'], strict=True):
        (folder / subfolder).mkdir(parents=True, exist_ok=True)
        for camera, video in zip(['imu', '02020172', '45810316'], videos, strict=True):
            (folder / subfolder / f'{uid}-cam_{camera}.avi').write_bytes(Path(video).read_bytes())
    return folder


def check_error(folder, message):
    with pytest.raises(ValueError) as error:
        read_snippets(folder, folder)
    assert message in str(error.value)


def test_generate(folder, tmp_path):
    (folder / 'notes.txt').touch()
    (folder / f'._{UIDS[0]}-cam_imu.avi').touch()  # Created by macOS on external drives
    path = generate_annotation_file(folder, tmp_path / 'annotations.json')
    vb = load_videobase(path)
    assert [s.uid for s in vb.segments] == UIDS
    first, second = vb.segments
    assert (first.subject, first.date, first.session) == (
        'RF012', '13/12/2021', '20211213_AM-RF012-00')
    assert (first.frames.begin, first.frames.end, first.annotations) == (0, N_FRAMES, [])
    # The IMU signal is the last one
    assert second.files == [f'snippets/more/again/{UIDS[1]}-cam_{camera}.avi'
                            for camera in ['02020172', '45810316', 'imu']]
    # Both can be moved together
    moved = tmp_path.rename(tmp_path.with_name(tmp_path.name + '_moved'))
    for file in first.files + second.files:
        assert resolve_video_path(file, '.', moved / 'annotations.json').is_file()


def test_existing_file(folder, tmp_path):
    path = tmp_path / 'annotations.json'
    path.write_text('previous')
    with pytest.raises(FileExistsError):
        generate_annotation_file(folder, path)
    assert path.read_text() == 'previous'
    generate_annotation_file(folder, path, overwrite=True)
    assert len(json.loads(path.read_text())['segments']) == 2
    assert [v.read_text() for v in list_versions(path)] == ['previous']


@pytest.mark.parametrize('name, message', [
    ('video.avi', 'the name is not like'),
    ('more/video.MP4', 'the name is not like'),
    ('20211213_AM-RF012-00-0275967-0276543.avi', 'the name is not like'),
    ('20211213_AM-RF012-00-0275967-0276543-cam_1 (1).avi', 'the name is not like'),
    ('20211313_AM-RF012-00-0275967-0276543-cam_1.avi', '20211313 is not a date'),
    ('20211213_AM-RF012-00-0276543-0275967-cam_1.avi', 'START is not smaller than END'),
    (f'more/{UIDS[0]}-cam_imu.avi', 'same snippet and camera as'),
    (f'{UIDS[0]}-cam_9.avi', f'{UIDS[1]}: no video for cam_9')])
def test_a_single_inconsistent_name(folder, name, message):
    (folder / name).touch()
    check_error(folder, message)


def test_no_videos(tmp_path):
    check_error(tmp_path, 'there are no videos')


def test_unreadable_video(folder):
    (folder / f'{UIDS[0]}-cam_imu.avi').write_text('not a video')
    check_error(folder, f'{UIDS[0]}-cam_imu.avi: can not be read')


def test_different_number_of_frames(folder):
    make_video(folder / f'{UIDS[0]}-cam_imu.avi', 0, n_frames=30)
    check_error(folder, f'{UIDS[0]}: the videos do not have the same number of frames')


def test_long_list_of_problems(tmp_path):
    for n in range(15):
        (tmp_path / f'{n}.avi').touch()
    check_error(tmp_path, '... and 5 more')
