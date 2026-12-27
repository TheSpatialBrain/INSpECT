import itertools
import json
import os
import sys
from pathlib import Path
import pytest
from conftest import N_FRAMES, make_video
from core.crud import list_versions, load_videobase, resolve_video_path
from core.models import Annotation, Category, VideoBase
from core.snippets import (InconsistentNames, Update, camera_names, describe,
                           generate_annotation_file, guess_snippets, read_snippets,
                           update_from_snippets, write_annotation_file)

UIDS = ['20211213_AM-RF012-00-0275967-0276543-cam_', '20211214_PM-RF010-01-0148266-0148874-cam_']


@pytest.fixture
def folder(tmp_path, videos):
    "Two snippets with three cameras, in different subfolders"
    folder = tmp_path / 'snippets'
    for uid, subfolder in zip(UIDS, ['.', 'more/again'], strict=True):
        (folder / subfolder).mkdir(parents=True, exist_ok=True)
        for camera, video in zip(['imu', '02020172', '45810316'], videos, strict=True):
            (folder / subfolder / f'{uid}{camera}.avi').write_bytes(Path(video).read_bytes())
    return folder


@pytest.fixture
def labels(tmp_path):
    path = tmp_path / 'labels.txt'
    path.write_text('move\n- walk\n- run\n')
    return path


def check_error(folder, message):
    with pytest.raises(ValueError) as error:
        read_snippets(folder)
    assert message in str(error.value)


def test_generate(folder, labels, tmp_path):
    (folder / 'notes.txt').touch()
    (folder / f'._{UIDS[0]}imu.avi').touch()  # Created by macOS on external drives
    path = generate_annotation_file(folder, labels, tmp_path / 'annotations.json')
    vb = load_videobase(path)
    assert vb.labels == {'move': ['walk', 'run']}
    assert [s.uid for s in vb.segments] == UIDS
    first, second = vb.segments
    assert (first.subject, first.date, first.session) == ('', '', '')  # Until they are described
    assert (first.frames.begin, first.frames.end, first.annotations) == (0, N_FRAMES, [])
    # The IMU signal is the last one
    assert second.files == [f'snippets/more/again/{UIDS[1]}{camera}.avi'
                            for camera in ['02020172', '45810316', 'imu']]
    # Both can be moved together
    moved = tmp_path.rename(tmp_path.with_name(tmp_path.name + '_moved'))
    for file in first.files + second.files:
        assert resolve_video_path(file, '.', moved / 'annotations.json').is_file()


def test_existing_file(folder, labels, tmp_path):
    path = tmp_path / 'annotations.json'
    path.write_text('previous')
    with pytest.raises(FileExistsError):
        generate_annotation_file(folder, labels, path)
    assert path.read_text() == 'previous'
    generate_annotation_file(folder, labels, path, overwrite=True)
    assert len(json.loads(path.read_text())['segments']) == 2
    assert [v.read_text() for v in list_versions(path)] == ['previous']


@pytest.mark.parametrize('name, message', [
    ('video.avi', 'video.avi: the name is not like the other ones'),
    ('more/video.MP4', 'the name is not like the other ones'),
    (f'{UIDS[0]}9.avi', f'{UIDS[0]}9.avi: the name is not like the other ones'),
    ('20211215_AM-cam_imu.avi', '20211215_AM-cam_: no video for 02020172, 45810316'),
    (f'more/{UIDS[0]}imu.avi', 'same name as'),
    (f'{UIDS[0]}imu.mp4', 'same name as')])
def test_a_single_inconsistent_name(folder, name, message):
    # With only two snippets, an additional one is not enough to be sure
    for n in range(3):
        for camera in ['imu', '02020172', '45810316']:
            (folder / f'20211216_{n}-cam_{camera}.avi').touch()
    (folder / name).touch()
    check_error(folder, message)


def test_missing_video(folder):
    (folder / f'{UIDS[0]}02020172.avi').unlink()
    (folder / f'{UIDS[0]}45810316.avi').rename(folder / 'x.avi')
    for n in range(3):
        for camera in ['imu', '02020172', '45810316']:
            (folder / f'20211216_{n}-cam_{camera}.avi').touch()
    check_error(folder, f'{UIDS[0]}: no video for 02020172, 45810316')
    check_error(folder, 'x.avi: the name is not like the other ones')


def product(*parts):
    return [''.join(p) for p in itertools.product(*parts)]


@pytest.mark.parametrize('names, snippets, cameras', [
    # Snippets and cameras with common parts
    (product(['a-1-10', 'a-1-11', 'a-2-10'], ['-cam_02020172', '-cam_02020176', '-cam_45']),
     ['a-1-10-cam_', 'a-1-11-cam_', 'a-2-10-cam_'], ['02020172', '02020176', '45']),
    (product(['a', 'b'], ['-cam_02020172', '-cam_02020176']),
     ['a-cam_', 'b-cam_'], ['02020172', '02020176']),
    (product(['m1', 'm2'], ['_left', '_lateral']), ['m1_', 'm2_'], ['lateral', 'left']),
    (product(['m_1', 'm_2'], ['left', 'lateral']), ['m_1', 'm_2'], ['lateral', 'left']),
    (product(['rat A', 'rat B'], [' left', ' right']), ['rat A ', 'rat B '], ['left', 'right']),
    (product(['trial01', 'trial02'], ['A', 'B']), ['trial01', 'trial02'], ['A', 'B']),
    (product(['x1', 'x2'], ['_imu', '_z']), ['x1_', 'x2_'], ['z', 'imu']),
    # Names of different lengths
    (product(['m10_d2', 'm7_d10', 'rat_1'], ['_imu', '_left', '_z']),
     ['m10_d2_', 'm7_d10_', 'rat_1_'], ['left', 'z', 'imu']),
    # The videos of a snippet are not next to each other
    (product(['m1', 'm1_long'], ['_left', '_right']), ['m1_', 'm1_long_'], ['left', 'right']),
    (product(['m1', 'm1_long', 'm2', 'm3'], ['_left', '_right']),
     ['m1_', 'm1_long_', 'm2_', 'm3_'], ['left', 'right']),
    # All combinations of animals, trials and cameras
    (product(['m1', 'm2'], ['_t1', '_t2'], ['_a', '_b']),
     ['m1_t1_', 'm1_t2_', 'm2_t1_', 'm2_t2_'], ['a', 'b']),
    # A single snippet
    (product(['x-1'], ['-left', '-right', '-top']), ['x-1-'], ['left', 'right', 'top']),
    (['alone'], ['alone'], [''])])
def test_guess(tmp_path, names, snippets, cameras):
    for name in names:
        (tmp_path / f'{name}.avi').touch()
    guesses = guess_snippets(tmp_path)
    assert list(guesses[0]) == snippets
    assert [list(videos) for videos in guesses[0].values()] == [cameras] * len(snippets)
    # All the guesses contain all the videos once, and the last one is a single camera
    for guess in guesses:
        assert sorted(n for videos in guess.values() for n in videos.values()) == sorted(names)
    assert len(guesses[-1]) == len(names)
    assert len({len(guess) for guess in guesses}) == len(guesses)


def test_choosing_the_number_of_cameras(tmp_path):
    for name in product(['x1', 'x2', 'x3'], ['_left', '_right'], ['_top', '_bottom']):
        make_video(tmp_path / f'{name}.avi', 0, n_frames=2)
    assert [describe(g) for g in guess_snippets(tmp_path)] == [
        '6 snippets, 2 cameras: bottom, top',
        '3 snippets, 4 cameras: left_bottom, left_top, right_bottom, right_top',
        '12 snippets, 1 camera']
    for n_cameras, n_snippets in [(None, 6), (4, 3), (1, 12)]:
        segments = read_snippets(tmp_path, n_cameras)
        assert len(segments) == n_snippets
        assert (segments[0].subject, segments[0].date, segments[0].session) == ('', '', '')
    with pytest.raises(ValueError, match='do not match 5 cameras'):
        read_snippets(tmp_path, 5)


def test_single_camera_has_to_be_specified(tmp_path):
    for name in ['ab', 'cd_e', 'kk']:
        make_video(tmp_path / f'{name}.avi', 0, n_frames=2)
    check_error(tmp_path, 'the names do not have a common pattern')
    assert len(read_snippets(tmp_path, n_cameras=1)) == 3


def test_no_videos(tmp_path):
    check_error(tmp_path, 'there are no videos')


def test_unreadable_video(folder):
    (folder / f'{UIDS[0]}imu.avi').write_text('not a video')
    check_error(folder, f'{UIDS[0]}imu.avi: can not be read')


def test_different_number_of_frames(folder, caplog):
    make_video(folder / f'{UIDS[0]}imu.avi', 0, n_frames=30)
    warnings = []
    snippets = read_snippets(folder, warnings=warnings)
    assert [s.frames.end for s in snippets] == [N_FRAMES, N_FRAMES]
    assert len(warnings) == 1 and UIDS[1] not in warnings[0]
    assert f'{UIDS[0]}: 40 for 02020172, 40 for 45810316, 30 for imu' in warnings[0]
    assert [r.getMessage() for r in caplog.records if r.levelname == 'WARNING'] == warnings


@pytest.mark.parametrize('n_snippets', [3, 12])
def test_recommended_names(tmp_path, labels, n_snippets):
    "Example of the documentation, in a folder with any name"
    folder = tmp_path / 'my videos'
    folder.mkdir()
    for snippet in range(1, n_snippets + 1):
        for camera in range(1, 4):
            make_video(folder / f'snippet{snippet}_{camera}.avi', 0, n_frames=2)
    path = generate_annotation_file(folder, labels)
    assert path == tmp_path / 'my videos_annotations.json'
    segments = load_videobase(path).segments
    assert {s.uid for s in segments} == {f'snippet{n}_' for n in range(1, n_snippets + 1)}
    assert all(camera_names(s.files) == ['1', '2', '3'] for s in segments)


def test_labels_are_needed(folder, tmp_path):
    with pytest.raises(ValueError, match='labels have to be defined'):
        write_annotation_file(read_snippets(folder), [], tmp_path / 'annotations.json')
    assert not (tmp_path / 'annotations.json').exists()


def test_long_list_of_problems(tmp_path):
    for n in range(15):
        (tmp_path / f'{n}.avi').touch()
        (tmp_path / f'{n}.mp4').touch()
    check_error(tmp_path, '... and 5 more')


def test_update(folder, labels, tmp_path):
    path = generate_annotation_file(folder, labels, tmp_path / 'annotations.json')
    vb = load_videobase(path)
    note = Annotation(user='me', date='d', labels=['a - b'])
    for seg in vb.segments:
        seg.annotations.append(note)
    same = read_snippets(folder)
    assert update_from_snippets(vb, same, tmp_path) == Update(added=0, moved=0, missing=0)
    # The first snippet is deleted, the second one is moved, and there is a new one
    for file in folder.glob(f'{UIDS[0]}*'):
        file.unlink()
    (folder / 'more').rename(folder / 'less')
    for camera in ['imu', '02020172', '45810316']:
        make_video(folder / f'new-cam_{camera}.avi', 0, n_frames=5)
    assert update_from_snippets(vb, read_snippets(folder), tmp_path) == Update(1, 1, 1)
    assert [s.uid for s in vb.segments] == [*UIDS, 'new-cam_']
    assert [s.annotations for s in vb.segments] == [[note], [note], []]
    assert all(file.startswith('snippets/less/again/') for file in vb.segments[1].files)


@pytest.mark.parametrize('prefix', ['/mnt/data/', 'C:\\\\data\\\\'])
def test_update_recognizes_the_videos(folder, prefix):
    "Even if the snippets had another name, or were in another place"
    vb = VideoBase(segments=read_snippets(folder))
    for seg in vb.segments:
        seg.uid += 'x'
        seg.files = [prefix + Path(file).name for file in seg.files]
    assert update_from_snippets(vb, read_snippets(folder), folder) == Update(0, 2, 0)


@pytest.mark.parametrize('before, after', [(1, 3), (3, 1)])
def test_update_with_another_number_of_cameras(folder, before, after):
    vb = VideoBase(segments=read_snippets(folder, before))
    copy = vb.model_copy(deep=True)
    with pytest.raises(ValueError, match='Check the number of cameras'):
        update_from_snippets(vb, read_snippets(folder, after), folder)
    assert vb == copy


def test_messages(folder, labels, tmp_path, caplog):
    generate_annotation_file(folder, labels, tmp_path / 'annotations.json')
    assert [line.partition(':')[0] for line in caplog.messages[1:]] == [
        'Number of cameras guessed from the names', 'Guess', 'Other possibility',
        'Checking 6 videos',
        'All the videos are valid', 'Annotation file created']
    assert caplog.messages[0].endswith('snippets: 6')
    assert caplog.messages[1].endswith(': 3')
    assert caplog.messages[2] == 'Guess: 2 snippets, 3 cameras: 02020172, 45810316, imu'


@pytest.mark.parametrize('files, names', [
    (['x/a-cam_02020172.avi', 'x/a-cam_45.avi', 'y/a-cam_imu.avi'], ['02020172', '45', 'imu']),
    ([r'C:\\x\\a_left.avi', r'C:\\x\\a_right.avi'], ['left', 'right']),
    (['a.avi', 'a_side.avi'], ['Camera 1', '_side']),
    (['a.avi'], ['Camera 1']),
    ([], [])])
def test_camera_names(files, names):
    assert camera_names(files) == names


def test_camera_names_are_the_ones_of_the_guess(folder):
    cameras = list(next(iter(guess_snippets(folder)[0].values())))
    assert all(camera_names(snippet.files) == cameras for snippet in read_snippets(folder))


def test_missing_video_is_the_right_one(tmp_path):
    "Not blamed on the other videos of the same camera"
    names = product(['a_', 'b_', 'c_'], ['cam_1', 'cam_2', 'cam_imu'])
    for name in names[:-1]:
        (tmp_path / f'{name}.avi').touch()
    with pytest.raises(InconsistentNames) as error:
        guess_snippets(tmp_path)
    assert str(error.value).endswith('valid:\n- c_cam_: no video for imu')
    assert error.value.closest.missing() == {'c_cam_': ['imu']}
    assert not error.value.closest.is_valid()


@pytest.mark.parametrize('uid, names', [
    ('a-cam_', ['02020172', '02020176']), ('', ['02020172', '02020176']),
    ('a-cam_0202017', ['02020172', '02020176']),  # From a previous version
    ('a-', ['cam_02020172', 'cam_02020176']), ('other', ['02020172', '02020176'])])
def test_camera_names_after_the_snippet(uid, names):
    assert camera_names(['a-cam_02020172.avi', 'a-cam_02020176.avi'], uid) == names


@pytest.mark.skipif(sys.platform != 'linux', reason='These names are not possible')
def test_names_that_can_not_be_saved(folder):
    video = next(folder.glob('*.avi'))
    (folder / os.fsdecode(b'caf\xe9_1.avi')).write_bytes(video.read_bytes())
    with pytest.raises(ValueError, match='caf\ufffd_1.avi: rename this file'):
        read_snippets(folder)


def test_history_folder_is_reserved(folder, tmp_path):
    with pytest.raises(ValueError, match='only for the previous versions'):
        write_annotation_file(read_snippets(folder), [Category(name='a', labels=['b'])],
                              tmp_path / '.annotation_history' / 'new.json')


def test_examples():
    "The ones of the quick start, in the README"
    snippets = read_snippets(Path(__file__).parents[1] / 'examples' / 'snippets')
    assert len(snippets) == 10
    for segment in snippets:
        assert camera_names(segment.files, segment.uid) == ['front', 'left', 'right', 'top', 'imu']
