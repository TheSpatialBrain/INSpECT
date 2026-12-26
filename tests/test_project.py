import json
from pathlib import Path
import pytest
from core import crud
from core.models import Category
from core.project import Project

LABELS = {'move': ['walk', 'run'], 'other': ['groom']}


@pytest.fixture
def path(segment, write_json):
    segments = [segment('a', [('me', 'old', ['move - walk'])]), segment('b')]
    return Path(write_json({'labels': LABELS, 'segments': segments}))


@pytest.fixture
def project(path):
    project = Project()
    project.open(path)
    return project


def labels_in(path):
    "Labels of all the users, for each snippet"
    segments = json.loads(Path(path).read_text())['segments']
    return [[lb for an in seg['annotations'] for lb in an['labels']] for seg in segments]


def files(path):
    "Annotation files in the folder, without the history"
    return sorted(file.name for file in Path(path).parent.glob('*.json'))


def modify(path, notes='from someone else'):
    content = json.loads(path.read_text())
    path.write_text(json.dumps({**content, 'notes': notes}))


def test_without_file():
    project = Project()
    assert project.vb is None and project.current is None and project.save() is None
    project.change_labels(lambda: crud.create_label(project.categories, 'move', 'walk'))
    assert project.labels_only_here and not project.unsaved
    assert project.count_snippets(['move - walk']) == 0


def test_labels_are_saved_once(project, path):
    before = path.read_text()
    assert project.save() is None and path.read_text() == before  # Nothing to save
    assert project.user_labels('me') == ['move - walk']
    project.set_label('me', 'other - groom', True)
    project.set_label('me', 'move - walk', False)
    assert project.unsaved and path.read_text() == before
    assert project.save() is None and not project.unsaved
    assert labels_in(path) == [['other - groom'], []]
    project.set_label('me', 'move - run', True)
    project.save()
    versions = crud.list_versions(path)  # A single one for the session
    assert [version.read_text() for version in versions] == [before]


def test_new_version_before_an_important_change(project, path):
    project.set_label('me', 'move - run', True)
    project.save()
    project.change_labels(
        lambda: crud.delete_label(project.categories, project.vb, 'move', 'run'), new_version=True)
    project.save()
    assert labels_in(path) == [['move - walk'], []]
    assert labels_in(crud.list_versions(path)[-1]) == [['move - walk', 'move - run'], []]


def test_labels_are_not_changed_if_it_is_not_possible(project):
    with pytest.raises(ValueError, match='already exists'):
        project.change_labels(lambda: crud.create_category(project.categories, 'move'))
    assert not project.unsaved


def test_file_modified_by_someone_else(project, path):
    modify(path)
    project.set_label('me', 'move - run', True)
    assert project.save() == path and project.path != path
    assert labels_in(path) == [['move - walk'], []]
    assert labels_in(project.path) == [['move - walk', 'move - run'], []]
    project.set_label('me', 'other - groom', True)
    assert project.save() is None and len(files(path)) == 2  # Always in the same one


def test_failure(project, path, monkeypatch):
    before = path.read_text()

    def fail(*args):
        raise OSError('Disk full')
    project.set_label('me', 'move - run', True)
    with monkeypatch.context() as m:
        m.setattr(crud, 'save_json', fail)
        for _ in range(2):
            with pytest.raises(OSError, match='Disk full'):
                project.save()
    assert project.unsaved and path.read_text() == before
    assert project.save() is None and labels_in(path)[0] == ['move - walk', 'move - run']
    assert len(crud.list_versions(path)) == 1


def test_mark_seen(project):
    assert not project.mark_seen('me') and not project.unsaved  # Already has a label
    project.order.position = 1
    assert project.mark_seen('me') and project.unsaved
    assert not project.mark_seen('me')


@pytest.mark.parametrize('content', ['{', '{"segments": []}', None])
def test_invalid_file_changes_nothing(project, path, tmp_path, content):
    other = tmp_path / 'other.json'
    if content is not None:
        other.write_text(content)
    project.set_label('me', 'move - run', True)
    before = dict(vars(project))
    with pytest.raises((OSError, ValueError)):
        project.open(other)
    assert vars(project) == before


def test_first_versions(segment, write_json):
    "No list of labels, and no category in the annotations"
    path = write_json({'segments': [segment('a', [('me', 'd', ['walk'])])]})
    project = Project()
    project.categories = [Category(name=name, labels=list(lbs)) for name, lbs in LABELS.items()]
    project.labels_only_here = True
    project.open(path)
    assert not project.labels_only_here and project.user_labels('me') == ['move - walk']
    # Another label with the same name: the annotation is still the one of the first category
    project.change_labels(lambda: crud.create_label(project.categories, 'other', 'walk'))
    assert project.user_labels('me') == ['move - walk']
    # The labels of the previous file are not used for another one
    project.open(path)
    assert project.categories == []


def test_close(project):
    project.set_label('me', 'move - run', True)
    project.close()
    assert project.vb is None and project.path is None and project.categories == []
    assert not project.unsaved and project.current is None and len(project.order) == 0
