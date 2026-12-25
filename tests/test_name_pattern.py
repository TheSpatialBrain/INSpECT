import pytest
from core.models import Frames, Segment
from core.name_pattern import NamePattern, segment_name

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
def test_segment_name(uid, files, expected):
    segment = Segment(subject='', date='', session='', uid=uid, folder='.', files=files,
                      frames=Frames(begin=0, end=1), annotations=[])
    assert segment_name(segment) == expected
