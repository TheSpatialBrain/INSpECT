import json
import os
from pathlib import Path
import numpy as np
import pytest
from core import crud
from core.models import Annotation, Category, Frames, Segment, VideoBase


@pytest.fixture
def make_vb(segment):
    def _make(*annotations):
        segs = [segment(uid=str(i), annotations=a) for i, a in enumerate(annotations)]
        return VideoBase.model_validate({'segments': segs})
    return _make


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
def test_repository_labels_are_valid():
    groups = crud.load_labels(Path(__file__).parents[1] / 'labels.json')
    labels = [lb for g in groups for lb in g.labels]
    assert len(labels) == len(set(labels)) > 0


def test_save_keeps_all_the_content(segment, write_json, tmp_path):
    seg = segment(uid='é', annotations=[('me', 'd', ['walk'])])
    seg['subject'] = 484
    seg['weight'] = 300
    seg['annotations'][0]['confidence'] = .5
    crud.save_json(crud.load_videobase(write_json({'segments': [seg]})), tmp_path / 'out.json')
    seg['subject'] = '484'
    assert json.loads((tmp_path / 'out.json').read_text()) == {'segments': [seg], 'notes': None}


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


def test_annotated_path_never_exists(tmp_path):
    first = crud.annotated_path(tmp_path / 'base.json', 'date')
    assert first == tmp_path / 'base_date.json'
    first.touch()
    assert crud.annotated_path(tmp_path / 'base.json', 'date') == tmp_path / 'base_date_2.json'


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
@pytest.mark.parametrize('ticked, first', [
    (None, {0, 1, 2, 3}),
    ([], {0, 2}),
    ([['move', 'walk']], {1}),
    ([['move', 'walk'], ['other', 'groom']], {1, 3}),
    ([['move', 'run']], set())])
def test_order(make_vb, ticked, first):
    vb = make_vb([], [('me', 'd', ['walk'])], [], [('you', 'd', ['groom'])])
    order, n_first = crud.create_order(vb, ticked)
    assert n_first == len(first)
    assert set(order[:n_first]) == first
    np.testing.assert_array_equal(np.sort(order), np.arange(4))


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


# Labels
def test_create_label(categories):
    crud.create_label(categories, 'move', 'jump')
    crud.create_label(categories, 'move', 'jump')
    crud.create_label(categories, 'new', 'sniff')
    assert [c.labels for c in categories] == [['walk', 'run', 'jump'], ['groom'], ['sniff']]


@pytest.mark.parametrize('category, label', [('move', ' '), ('', 'jump'), ('move', 'groom')])
def test_create_invalid_label(categories, category, label):
    with pytest.raises(ValueError):
        crud.create_label(categories, category, label)
    assert [c.labels for c in categories] == [['walk', 'run'], ['groom']]


def test_rename_label(categories, make_vb):
    vb = make_vb([('me', 'd', ['walk', 'run'])], [('you', 'd', ['walk'])])
    crud.rename_label(categories, vb, 'walk', 'stroll')
    assert categories[0].labels == ['stroll', 'run']
    assert [content(s)[0][2] for s in vb.segments] == [['stroll', 'run'], ['stroll']]
    crud.rename_label(categories, None, 'stroll', 'walk')
    assert categories[0].labels == ['walk', 'run']


@pytest.mark.parametrize('old, new', [('unknown', 'x'), ('walk', ''), ('walk', 'groom')])
def test_invalid_rename(categories, make_vb, old, new):
    vb = make_vb([('me', 'd', ['walk', 'groom'])])
    with pytest.raises(ValueError):
        crud.rename_label(categories, vb, old, new)
    assert vb.segments[0].annotations == [Annotation(user='me', date='d', labels=['walk', 'groom'])]
