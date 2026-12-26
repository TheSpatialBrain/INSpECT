import json
import os
import pytest
from core import crud
from core.models import Annotation, Category, Frames, Segment, VideoBase


@pytest.fixture
def categories():
    return [Category(name='move', labels=['walk', 'run']), Category(name='other', labels=['groom'])]


def content(seg: Segment):
    return [(a.user, a.date, a.labels) for a in seg.annotations]


# Models
@pytest.mark.parametrize('begin, end', [(5, 2), (5, 5)])
def test_invalid_frames(begin, end):
    with pytest.raises(ValueError, match='before last frame'):
        Frames(begin=begin, end=end)


def test_user_labels(make_vb):
    seg = make_vb([('me', 'd1', ['walk']), ('you', 'd1', ['groom']),
                   ('me', 'd2', ['walk', 'run'])]).segments[0]
    assert seg.user_labels('me') == ['walk', 'run']


# Files
def test_labels_of_the_file(segment, write_json, tmp_path):
    labels = {'move': ['walk', 'run'], 'other': ['walk']}
    vb = crud.load_videobase(write_json({'labels': labels, 'segments': [segment()]}))
    assert [(c.name, c.labels) for c in vb.get_categories()] == list(labels.items())
    vb.set_categories(vb.get_categories()[::-1])
    crud.save_json(vb, tmp_path / 'out.json')
    content = json.loads((tmp_path / 'out.json').read_text())
    assert list(content) == ['labels', 'shortcuts', 'name_pattern', 'segments', 'notes']
    assert list(content['labels'].items()) == list(labels.items())[::-1]


def test_invalid_labels_in_the_file(segment, write_json):
    with pytest.raises(ValueError, match='label "walk" is twice in "move"'):
        crud.load_videobase(write_json({'labels': {'move': ['walk', 'walk']},
                                        'segments': [segment()]}))


def test_undefined_labels(categories, make_vb):
    vb = make_vb([('me', 'd', ['move - walk', 'run', 'move - jump', 'sniff'])])
    assert crud.undefined_labels(vb, categories) == ['move - jump', 'sniff']


def test_save_keeps_all_the_content(segment, write_json, tmp_path):
    seg = segment(uid='é', annotations=[('me', 'd', ['walk'])])
    seg['subject'] = 484
    seg['weight'] = 300
    seg['annotations'][0]['confidence'] = .5
    crud.save_json(crud.load_videobase(write_json({'segments': [seg]})), tmp_path / 'out.json')
    seg['subject'] = '484'
    assert json.loads((tmp_path / 'out.json').read_text()) == {
        'labels': None, 'shortcuts': None, 'segments': [seg], 'name_pattern': None, 'notes': None}


def test_failed_save_keeps_the_previous_file(make_vb, tmp_path, monkeypatch):
    path = tmp_path / 'out.json'
    path.write_text('previous')

    def fail(*args):
        raise OSError('Disk full')
    monkeypatch.setattr(os, 'fsync', fail)
    with pytest.raises(OSError):
        crud.save_json(make_vb([]), path)
    assert path.read_text() == 'previous'
    assert os.listdir(tmp_path) == ['out.json']


def test_dated_path_never_exists(tmp_path):
    first = crud.dated_path(tmp_path / 'base.json', 'date')
    assert first == tmp_path / 'base_date.json'
    first.touch()
    assert crud.dated_path(tmp_path / 'base.json', 'date') == tmp_path / 'base_date_2.json'


def test_versions(tmp_path):
    path = tmp_path / 'my [base].json'
    history = tmp_path / '.annotation_history'
    assert crud.list_versions(path) == [] and not history.exists()
    # Not versions of this file
    history.mkdir()
    others = [history / 'my [base]_2026.json', history / 'my [base]_x_2026_01_01-00_00_00.json',
              tmp_path / 'my [base]_2026_01_01-00_00_00.json']
    for other in others:
        other.touch()
    assert crud.list_versions(path) == []
    dates = [f'2026_01_{day:02}-10_00_00' for day in (1, 2, 3, 4, 5, 5)]
    for n, date in enumerate(dates):
        path.write_text(str(n))
        version = crud.save_version(path, date, max_versions=3)
        assert crud.is_version(version) and version.read_text() == str(n)
        assert version.parent == history
    # The first one, and the last three
    assert [v.read_text() for v in crud.list_versions(path)] == ['0', '3', '4', '5']
    assert crud.list_versions(path)[-1].name == 'my [base]_2026_01_05-10_00_00_2.json'
    assert all(other.exists() for other in others)
    assert not crud.is_version(path) and not crud.is_version(others[-1])


def test_moving_old_versions(tmp_path):
    "They were next to the annotation file"
    path = tmp_path / 'base.json'
    path.write_text('current')
    old = {'.base_2026_01_01-10_00_00.json': '1', '.base_2026_01_01-10_00_00_2.json': '2',
           '.base_2026_01_03-10_00_00.json': '4', '.other_2026_01_01-10_00_00.json': 'other'}
    kept = ['base_2026_01_01-10_00_00.json', '.base_2026.json', '.hidden.json']
    for name, text in [*old.items(), *((name, 'kept') for name in kept)]:
        (tmp_path / name).write_text(text)
    # They are listed even if they are not moved
    crud.save_version(path, '2026_01_02-10_00_00')
    assert [v.read_text() for v in crud.list_versions(path)] == ['1', '2', 'current', '4']
    assert crud.is_version(tmp_path / '.base_2026_01_03-10_00_00.json')
    # A file of the history is never replaced
    (tmp_path / '.annotation_history' / 'base_2026_01_03-10_00_00.json').write_text('3')
    assert crud.move_old_versions(path) == 4 and crud.move_old_versions(path) == 0
    assert [v.read_text() for v in crud.list_versions(path)] == ['1', '2', 'current', '3', '4']
    assert crud.list_versions(tmp_path / 'other.json')[0].read_text() == 'other'
    assert sorted(p.name for p in tmp_path.iterdir()) == sorted(
        [*kept, 'base.json', '.annotation_history'])


@pytest.mark.parametrize('location, folder', [
    ('v.avi', 'nowhere'), ('sub/v.avi', 'sub'), ('v.avi', '.')])
def test_video_relative_to_the_json_file(tmp_path, location, folder):
    video = tmp_path / location
    video.parent.mkdir(exist_ok=True)
    video.touch()
    assert crud.resolve_video_path('v.avi', folder, tmp_path / 'base.json') == video


def test_missing_video(tmp_path):
    with pytest.raises(FileNotFoundError, match='v.avi'):
        crud.resolve_video_path('v.avi', '.', tmp_path / 'base.json')


# Order
def test_order(make_vb):
    vb = make_vb([], [('me', 'd', ['move - walk'])], [], [('you', 'd', ['other - groom'])])
    for user, labeled in [('Me', {1}), ('you', {3}), ('', set())]:
        order = crud.create_order(vb, user)
        n = 4 - len(labeled)
        assert set(order[:n]) == {0, 1, 2, 3} - labeled and set(order[n:]) == labeled


# Annotations
def test_create_annotation(make_vb):
    seg = make_vb([('me', 'old', ['walk'])]).segments[0]
    crud.create_annotation(seg, 'me', 'new', 'walk')  # Already there
    crud.create_annotation(seg, 'me', 'new', 'run')
    crud.create_annotation(seg, 'me', 'new', 'groom')
    crud.create_annotation(seg, 'you', 'new', 'walk')
    assert content(seg) == [('me', 'old', ['walk']), ('me', 'new', ['run', 'groom']),
                            ('you', 'new', ['walk'])]


def test_remove_annotation_from_all_sessions_of_the_user(make_vb):
    seg = make_vb([('me', 'd1', ['walk', 'run']), ('me', 'd2', ['walk']),
                   ('you', 'd1', ['walk'])]).segments[0]
    crud.remove_annotation(seg, 'me', 'walk')
    assert content(seg) == [('me', 'd1', ['run']), ('you', 'd1', ['walk'])]
    assert not seg.annotations[0].seen
    # Without any label, only one session is kept
    crud.create_annotation(seg, 'me', 'd2', 'walk')
    crud.remove_annotation(seg, 'me', 'run')
    crud.remove_annotation(seg, 'me', 'walk')
    assert content(seg) == [('you', 'd1', ['walk']), ('me', 'd2', [])]
    assert seg.annotations[1].seen


# Labels
def test_create_label(categories):
    crud.create_label(categories, 'move', 'jump')
    crud.create_label(categories, 'move', 'jump')
    crud.create_label(categories, 'new', 'sniff')
    assert [c.labels for c in categories] == [['walk', 'run', 'jump'], ['groom'], ['sniff']]


@pytest.mark.parametrize('category, label', [('move', ' '), ('', 'jump')])
def test_create_invalid_label(categories, category, label):
    with pytest.raises(ValueError):
        crud.create_label(categories, category, label)
    assert [c.labels for c in categories] == [['walk', 'run'], ['groom']]


def test_same_label_in_two_categories(categories):
    crud.create_label(categories, 'other', 'walk')
    assert [c.labels for c in categories] == [['walk', 'run'], ['groom', 'walk']]
    assert crud.category_problems(categories) == []


def test_ambiguous_full_label():
    categories = [Category(name='a', labels=['b - c']), Category(name='a - b', labels=['d'])]
    with pytest.raises(ValueError, match='already exists'):
        crud.create_label(categories, 'a - b', 'c')
    categories[1].labels.append('c')
    assert len(crud.category_problems(categories)) == 1


def test_rename_label(categories, make_vb):
    crud.create_label(categories, 'other', 'walk')
    vb = make_vb([('me', 'd', ['move - walk', 'other - walk'])], [('you', 'd', ['move - walk'])])
    crud.rename_label(categories, vb, 'move', 'walk', 'stroll')
    assert [c.labels for c in categories] == [['stroll', 'run'], ['groom', 'walk']]
    assert [content(s)[0][2] for s in vb.segments] == [
        ['move - stroll', 'other - walk'], ['move - stroll']]
    crud.rename_label(categories, None, 'move', 'stroll', 'walk')
    assert categories[0].labels == ['walk', 'run']


def test_change_category(categories, make_vb):
    vb = make_vb([('me', 'd', ['move - walk', 'other - groom'])], [('you', 'd', ['move - run'])])
    vb.set_user_shortcuts('me', {'move - walk': 'W'})
    crud.change_category(categories, vb, 'move', 'walk', 'other', 1)
    assert [c.labels for c in categories] == [['run'], ['groom', 'walk']]
    assert [content(s)[0][2] for s in vb.segments] == [
        ['other - walk', 'other - groom'], ['move - run']]
    assert vb.user_shortcuts('me') == {'other - walk': 'W'}
    crud.create_label(categories, 'other', 'run')
    for args in [('move', 'run', 'other', 0), ('move', 'x', 'other', 0), ('move', 'run', 'x', 0)]:
        with pytest.raises(ValueError):
            crud.change_category(categories, vb, *args)
    assert [c.labels for c in categories] == [['run'], ['groom', 'walk', 'run']]


@pytest.mark.parametrize('category, old, new', [
    ('move', 'unknown', 'x'), ('unknown', 'walk', 'x'), ('other', 'walk', 'x'),
    ('move', 'walk', ''), ('move', 'walk', 'run')])
def test_invalid_rename(categories, make_vb, category, old, new):
    labels = ['move - walk', 'move - run']
    vb = make_vb([('me', 'd', labels)])
    with pytest.raises(ValueError):
        crud.rename_label(categories, vb, category, old, new)
    assert vb.segments[0].annotations == [Annotation(user='me', date='d', labels=labels)]
    assert categories[0].labels == ['walk', 'run']


def test_add_categories_to_previous_annotations(categories, make_vb):
    crud.create_label(categories, 'other', 'run')
    vb = make_vb([('me', 'd', ['walk', 'move - walk', 'run', 'unknown', 'groom'])])
    assert crud.add_categories(vb, categories)
    # "run" is ambiguous
    assert content(vb.segments[0]) == [
        ('me', 'd', ['move - walk', 'run', 'unknown', 'other - groom'])]
    assert not crud.add_categories(vb, categories)


def test_rename_category(categories, make_vb):
    vb = make_vb([('me', 'd', ['move - walk', 'other - groom', 'move - removed', 'unknown'])],
                 [('you', 'd', ['move - run'])])
    crud.rename_category(categories, vb, 'move', 'Locomotion')
    assert [(c.name, c.labels) for c in categories] == [
        ('Locomotion', ['walk', 'run']), ('other', ['groom'])]
    assert [content(s)[0][2] for s in vb.segments] == [
        ['Locomotion - walk', 'other - groom', 'Locomotion - removed', 'unknown'],
        ['Locomotion - run']]
    crud.rename_category(categories, None, 'Locomotion', 'move')
    assert categories[0].name == 'move'


def test_rename_category_with_a_similar_name(make_vb):
    categories = [Category(name='a', labels=['x']), Category(name='a - b', labels=['y'])]
    vb = make_vb([('me', 'd', ['a - x', 'a - b - y', 'a - b - removed'])])
    crud.rename_category(categories, vb, 'a', 'c')
    assert content(vb.segments[0])[0][2] == ['c - x', 'a - b - y', 'a - b - removed']


def test_mark_seen(make_vb):
    vb = make_vb([('me', 'd0', []), ('you', 'd', ['a - x'])], [])
    first, second = vb.segments
    # An empty annotation of an old file is not enough
    assert not first.is_seen_by('me') and first.is_seen_by('you')
    assert not crud.mark_seen(first, 'you', 'd1')  # Known from the labels
    assert crud.mark_seen(first, 'Me', 'd1') and not crud.mark_seen(first, 'me', 'd2')
    assert content(first) == [('me', 'd0', []), ('you', 'd', ['a - x']), ('me', 'd1', [])]
    assert vb.segments_seen_by('ME') == [True, False] and not second.has_annotations()
    assert vb.segments_labeled_by('me') == [False, False]
    # Only written if needed
    dumped = first.model_dump()['annotations']
    assert [an.get('seen') for an in dumped] == [None, None, True]
    assert VideoBase.model_validate(vb.model_dump()) == vb
    # Still seen after adding and removing labels
    crud.create_annotation(first, 'me', 'd1', 'a - x')
    assert first.user_labels('me') == ['a - x'] and len(first.annotations) == 3
    crud.remove_annotation(first, 'me', 'a - x')
    crud.remove_annotation(first, 'you', 'a - x')
    assert vb.segments_seen_by('me') == vb.segments_seen_by('you') == [True, False]
    assert vb.segments_labeled_by('you') == [False, False]


def test_filter_seen(make_vb):
    vb = make_vb([('me', 'd', ['a - x'])], [], [('you', 'd', ['a - x'])])
    crud.mark_seen(vb.segments[2], 'me', 'd')
    categories = [Category(name='a', labels=['x'])]

    def matching(**conditions):
        label_filter = crud.LabelFilter(**conditions)
        assert not label_filter.is_empty() and label_filter.describe()
        return crud.filter_segments(vb, categories, 'me', label_filter)
    assert matching(not_seen=True) == [1] and matching(no_label=True) == [2]
    assert matching(none_of=('a - x',)) == [1, 2]


def test_move():
    categories = [Category(name=n, labels=list('xyz')) for n in 'abc']
    crud.move_category(categories, 'a', 2)
    assert [c.name for c in categories] == ['b', 'c', 'a']
    crud.move_category(categories, 'a', 0)
    assert [c.name for c in categories] == ['a', 'b', 'c']
    crud.move_label(categories, 'b', 'z', 0)
    crud.move_label(categories, 'c', 'x', 1)
    assert [c.labels for c in categories] == [list('xyz'), list('zxy'), list('yxz')]
    for args in (('unknown', 'x', 0), ('a', 'unknown', 0)):
        with pytest.raises(ValueError):
            crud.move_label(categories, *args)
    with pytest.raises(ValueError):
        crud.move_category(categories, 'unknown', 0)


def test_rename_category_does_not_take_the_labels_of_another_one(make_vb):
    categories = [Category(name='a', labels=['b - c']), Category(name='a - b', labels=['x'])]
    vb = make_vb([('me', 'd', ['a - b - c', 'a - b - x', 'a - b - removed'])])
    crud.rename_category(categories, vb, 'a - b', 'z')
    assert content(vb.segments[0])[0][2] == ['a - b - c', 'z - x', 'z - removed']


@pytest.mark.parametrize('old, new', [('unknown', 'x'), ('move', ''), ('move', 'other')])
def test_invalid_rename_category(categories, make_vb, old, new):
    vb = make_vb([('me', 'd', ['move - walk'])])
    with pytest.raises(ValueError):
        crud.rename_category(categories, vb, old, new)
    assert [c.name for c in categories] == ['move', 'other']
    assert content(vb.segments[0]) == [('me', 'd', ['move - walk'])]


def test_restore_version(make_vb, tmp_path):
    path = tmp_path / 'base.json'
    for n in range(4):
        crud.save_json(make_vb([('me', 'd', [str(n)])]), path)
        if n < 3:
            crud.save_version(path, f'2026_01_0{n + 1}-10_00_00')
    versions = crud.list_versions(path)
    assert crud.version_date(versions[1]).day == 2

    def current():
        return content(crud.load_videobase(path).segments[0])[0][2]
    crud.restore_version(path, versions[1])
    assert current() == ['1']
    # Cancel
    assert len(crud.list_versions(path)) == 4
    crud.restore_version(path, crud.list_versions(path)[-1])
    assert current() == ['3']
    # Nothing changes if the version is damaged
    versions[0].unlink()  # Hidden files can not be overwritten on Windows
    versions[0].write_text('{')
    with pytest.raises(ValueError):
        crud.restore_version(path, versions[0])
    assert current() == ['3'] and len(crud.list_versions(path)) == 5


def test_restore_a_version_about_to_be_deleted(make_vb, tmp_path):
    path = tmp_path / 'base.json'
    for n in range(crud.MAX_VERSIONS + 1):
        crud.save_json(make_vb([('me', 'd', [str(n)])]), path)
        crud.save_version(path, f'2026_01_{n + 1:02}-10_00_00')
    crud.restore_version(path, crud.list_versions(path)[1])
    assert content(crud.load_videobase(path).segments[0])[0][2] == ['1']
    assert len(crud.list_versions(path)) == crud.MAX_VERSIONS + 1


def test_create_category(categories):
    crud.create_category(categories, 'new')
    assert (categories[2].name, categories[2].labels) == ('new', [])
    for name in ['move', ' ']:
        with pytest.raises(ValueError):
            crud.create_category(categories, name)


def test_delete_label_and_category(categories, make_vb):
    crud.create_label(categories, 'other', 'walk')
    vb = make_vb([('me', 'd1', ['move - walk', 'other - walk']), ('you', 'd', ['move - walk'])],
                 [('me', 'd1', ['move - run']), ('me', 'd2', ['other - groom'])])
    assert crud.count_snippets(vb, ['move - walk']) == 1
    crud.delete_label(categories, vb, 'move', 'walk')
    assert [c.labels for c in categories] == [['run'], ['groom', 'walk']]
    assert [content(s) for s in vb.segments] == [
        [('me', 'd1', ['other - walk']), ('you', 'd', [])],
        [('me', 'd1', ['move - run']), ('me', 'd2', ['other - groom'])]]
    assert crud.count_snippets(vb, ['other - walk', 'other - groom']) == 2
    crud.delete_category(categories, vb, 'other')
    assert [c.name for c in categories] == ['move']
    # The snippets were still seen
    assert [content(s) for s in vb.segments] == [
        [('me', 'd1', []), ('you', 'd', [])], [('me', 'd1', ['move - run'])]]
    assert vb.segments_seen_by('you') == [True, False]
    with pytest.raises(ValueError):
        crud.delete_label(categories, vb, 'move', 'unknown')
    with pytest.raises(ValueError):
        crud.delete_category(categories, vb, 'other')
    crud.delete_category(categories, None, 'move')
    assert categories == []


WALK, RUN, GROOM = 'move - walk', 'move - run', 'other - groom'


@pytest.mark.parametrize('conditions, expected, description', [
    ({'all_of': [WALK]}, [0, 1], f'must have {WALK}'),
    ({'all_of': [WALK, GROOM]}, [1], f'must have {WALK}, {GROOM}'),
    ({'any_of': [WALK, GROOM]}, [0, 1, 2], f'must have at least one of {WALK}, {GROOM}'),
    ({'none_of': [WALK]}, [2, 3], f'must not have {WALK}'),
    ({'none_of': [WALK, GROOM]}, [3], f'must not have {WALK}, {GROOM}'),
    ({'all_of': [WALK], 'none_of': [GROOM]}, [0], f'must have {WALK}; must not have {GROOM}'),
    ({'any_of': [WALK, RUN], 'none_of': [GROOM]}, [0],
     f'must have at least one of {WALK}, {RUN}; must not have {GROOM}'),
    ({'all_of': [GROOM], 'any_of': [WALK, RUN]}, [1],
     f'must have {GROOM}; must have at least one of {WALK}, {RUN}'),
    ({'all_of': [RUN]}, [], f'must have {RUN}'),
    ({'not_seen': True}, [3], 'not seen yet')])
def test_filter_segments(categories, make_vb, conditions, expected, description):
    vb = make_vb([('me', 'd', ['walk'])],
                 [('me', 'd1', [WALK]), ('me', 'd2', [GROOM])],
                 [('me', 'd', [GROOM]), ('you', 'd', [WALK])],
                 [('you', 'd', [GROOM])])
    label_filter = crud.LabelFilter(**{k: v if v is True else tuple(v)
                                       for k, v in conditions.items()})
    assert crud.filter_segments(vb, categories, 'me', label_filter) == expected
    assert label_filter.describe() == description and not label_filter.is_empty()


def test_empty_filter():
    assert crud.LabelFilter().is_empty()


def test_shortcuts_shared_by_the_users_of_a_file(segment, write_json):
    "First version of the shortcuts"
    segments = [segment(annotations=[('Me', 'd', ['a - b']), ('you', 'd', ['a - b'])])]
    vb = crud.load_videobase(write_json({'segments': segments, 'shortcuts': {'a - b': 'W'}}))
    assert vb.shortcuts == {'me': {'a - b': 'W'}, 'you': {'a - b': 'W'}}
    vb.set_user_shortcuts('me', {})
    assert vb.shortcuts == {'you': {'a - b': 'W'}} and vb.get_users() == ['me', 'you']
    # Without any user
    vb = crud.load_videobase(write_json({'segments': [segment()], 'shortcuts': {'a - b': 'W'}}))
    assert vb.shortcuts is None and vb.get_users() == []
