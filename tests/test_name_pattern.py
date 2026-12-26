import time
import pytest
from core.models import Frames, Segment
from core.name_pattern import NamePattern, segment_cameras, segment_names

TABLE = """string\tDDDDDDDD_SS_TT_AAAA
date\tDDDDDDDD
session\tSS
trial\tTT
subject\tAAAA"""


@pytest.mark.parametrize('name, expected', [
    ('20211213_02_07_RF12-cam_1', ['20211213', '02', '07', 'RF12']),
    ('x-20211213_02_07_RF12', ['20211213', '02', '07', 'RF12']),
    # Not a part of a longer value
    ('20211213_02_07_RF012', None), ('120211213_02_07_RF12', None),
    ('20211213-02-07-RF12', None), ('', None)])
def test_read(name, expected):
    values = NamePattern.from_text(TABLE).read(name)
    if expected is None:
        assert values is None
    else:
        assert list(values.items()) == list(zip(['date', 'session', 'trial', 'subject'], expected,
                                                strict=True))


@pytest.mark.parametrize('string, name, expected', [
    ('A+_B', 'mouse12_3', ('mouse12', '3')),
    ('B-*-AAA', '1-any.thing_-m12', ('m12', '1')),
    ('x(AA).B', 'x(12).3', ('12', '3')),  # Special characters of regular expressions
    ('AAB', 'm12', ('m1', '2')),
    ('AAA_B', '\u00e9t\u00e9_1', ('\u00e9t\u00e9', '1')),
    ('AA_B', '12-1', None)])
def test_strings(string, name, expected):
    a = next(code for code in ('AAA', 'AA', 'A') if code in string)
    values = NamePattern({'string': string, 'a': a, 'b': 'B'}).read(name)
    assert (values and tuple(values.values())) == expected


def test_text():
    spaces = TABLE.replace('\t', '    ') + '\n\nempty\n'
    assert NamePattern.from_text(spaces).to_text() == TABLE
    assert NamePattern.from_text(TABLE.replace('date', 'Date')).to_text() == TABLE


@pytest.mark.parametrize('text, error', [
    ('', 'no "string" line'), ('string abc', 'at least one field'),
    ('string DD\ndate DD\nx DD', 'both date and x'), ('string DD_DD\nx DD', 'several times'),
    ('string DDD\nx DD', 'is not in'), ('string DD\nuid DD', 'can not be used'),
    ('string D1\nx D1', 'only contain letters'), ('string DD\nx DD\nx DD', 'several lines')])
def test_invalid(text, error):
    with pytest.raises(ValueError, match=error):
        NamePattern.from_text(text)


@pytest.mark.parametrize('uid, files, expected', [
    ('m1_02-cam_', ['v/m1_02-cam_1.avi', 'v/m1_02-cam_2.avi'], 'm1_02-cam_'),
    ('m1_02', ['m1_02.avi'], 'm1_02'),
    ('12', ['v/m1_02-cam_1.avi'], 'm1_02-cam_1'),  # Not a part of the names
    ('', ['m1_02.avi'], 'm1_02'), ('m1', [], 'm1')])
def test_segment_names(uid, files, expected):
    segment = Segment(subject='', date='', session='', uid=uid, folder='.', files=files,
                      frames=Frames(begin=0, end=1), annotations=[])
    assert segment_names(segment).snippet == expected


def test_group():
    pattern = NamePattern({'string': 'AA_camC_trialT', 'subject': 'AA', 'camera': 'C',
                           'trial': 'T'})
    assert pattern.fields == ['subject', 'trial']
    names = [f'm{m}_cam{c}_trial{t}' for m in (1, 2) for c in (1, 2) for t in (1, 2)]
    reading = pattern.group(names)
    assert reading.is_valid() and reading.cameras() == ['1', '2'] and len(reading.snippets) == 4
    assert reading.snippets['m1_cam_trial2'] == {'1': 'm1_cam1_trial2', '2': 'm1_cam2_trial2'}
    reading = pattern.group([*names[:-1], 'other'])
    assert not reading.is_valid() and reading.unmatched == ['other']
    assert reading.missing() == {'m2_cam_trial2': ['2']}
    # The camera comes first. The IMU signal is the last one
    reading = NamePattern({'string': 'C+_mA', 'camera': 'C', 'x': 'A'}).group(
        ['imu_m1', 'left_m1', 'imu_m2', 'z_m2', 'z_m1', 'left_m2'])
    assert {uid: list(videos) for uid, videos in reading.snippets.items()} == {
        'm1': ['left', 'z', 'imu'], 'm2': ['left', 'z', 'imu']}
    # Without a camera
    assert len(NamePattern({'string': 'mA', 'x': 'A'}).group(names).snippets) == len(names)


def test_segment_cameras():
    segment = Segment(subject='', date='', session='', uid='m1', folder='.', annotations=[],
                      files=['v/left_m1.avi', 'v/right_m1.avi'], frames=Frames(begin=0, end=1))
    table = {'string': 'C+_mA', 'camera': 'C', 'x': 'A'}
    assert segment_cameras(segment, table) == ['left', 'right']
    for other in (None, {'string': 'mA', 'x': 'A'}, {'string': 'C_x', 'camera': 'C'},
                  {'string': '', 'camera': 'C'}):
        assert segment_cameras(segment, other) == ['left_m1', 'right_m1']


def test_many_stars():
    "Searching for several of them must stay fast, also in names that do not match"
    pattern = NamePattern({'string': '*-*-*-*-*-*_QQQ', 'x': 'QQQ'})
    start = time.perf_counter()
    assert pattern.read('-'.join(['ab'] * 60)) is None
    assert time.perf_counter() - start < 1
    assert pattern.read('-'.join(['ab'] * 60) + '_xyz') == {'x': 'xyz'}
    pattern = NamePattern({'string': '*_AA_*_BB_*_C+_*', 'a': 'AA', 'b': 'BB', 'c': 'C'})
    assert pattern.read('x_12_y_z_34_t_567_u') == {'a': '12', 'b': '34', 'c': '567'}
    # The field with "+" is shorter if this is needed
    pattern = NamePattern({'string': '*A+*cam*', 'a': 'A'})
    assert pattern.read('mouse1cam2') == {'a': 'mouse1'}
