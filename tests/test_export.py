import openpyxl
import pytest
from core import crud
from core.export import (NO_LABEL, NOT_SEEN, annotation_table, annotation_warnings,
                         combination_counts, export_annotations, export_counts, label_counts)
from core.models import Category

WALK, RUN, GROOM = 'move - walk', 'move - run', 'other - groom'


@pytest.fixture
def vb(make_vb):
    vb = make_vb([('me', 'd1', [WALK]), ('me', 'd2', [RUN]), ('you', 'd', [GROOM])],
                 [('me', 'd', [WALK])], [('you', 'd', [WALK])], [('me', 'd', [RUN, WALK])])
    vb.set_categories([Category(name='move', labels=['walk', 'run']),
                       Category(name='other', labels=['groom'])])
    return vb


def test_annotations(vb):
    titles, *rows = annotation_table(vb, 'Me')
    n = titles.index(WALK)
    assert titles[0] == 'snippet' and titles[n:] == [WALK, RUN, GROOM]
    assert [row[n:] for row in rows] == [[1, 1, 0], [1, 0, 0], [0, 0, 0], [1, 1, 0]]
    assert [row[0] for row in rows] == [segment.uid for segment in vb.segments]
    assert [row[n:] for row in annotation_table(vb, 'you')[1:]] == [
        [0, 0, 1], [0, 0, 0], [1, 0, 0], [0, 0, 0]]


def test_fields_of_the_names(vb):
    for segment in vb.segments:
        segment.subject, segment.date, segment.session = 'RF12', '', '00'
    vb.segments[1].__pydantic_extra__['trial'] = '07'
    titles, *rows = annotation_table(vb, 'me')
    # Not the empty ones
    assert titles[:5] == ['snippet', 'subject', 'session', 'trial', 'seen']
    assert [row[1:4] for row in rows[:2]] == [['RF12', '00', ''], ['RF12', '00', '07']]


def test_counts(vb):
    assert label_counts(vb, 'me')[1:] == [[WALK, 3, .75], [RUN, 2, .5], [GROOM, 0, 0]]
    rows = combination_counts(vb, 'me')[1:]
    # The order in which the labels were selected does not matter
    assert rows[0] == [f'{WALK} + {RUN}', 2, 2, .5]
    assert sorted(rows[1:]) == [[NOT_SEEN, 0, 1, .25], [WALK, 1, 1, .25]]
    assert combination_counts(vb, 'nobody')[1:] == [[NOT_SEEN, 0, 4, 1]]


def test_seen_without_label(vb):
    crud.mark_seen(vb.segments[2], 'me', 'd')
    titles, *rows = annotation_table(vb, 'me')
    n = titles.index('seen')
    assert [row[n:] for row in rows[2:]] == [[1, 0, 0, 0], [1, 1, 1, 0]]
    assert [row[n] for row in annotation_table(vb, 'you')[1:]] == [1, 0, 1, 0]
    assert [NO_LABEL, 0, 1, .25] in combination_counts(vb, 'me')
    assert label_counts(vb, 'me')[1:] == [[WALK, 3, .75], [RUN, 2, .5], [GROOM, 0, 0]]


def test_labels_of_old_files(make_vb):
    "Without a category, or not in the project anymore"
    vb = make_vb([('me', 'd', ['walk', 'removed'])])
    vb.set_categories([Category(name='move', labels=['walk', 'run'])])
    titles, row = annotation_table(vb, 'me')
    assert titles[-3:] == [WALK, RUN, 'removed'] and row[-3:] == [1, 0, 1]


def test_warnings(vb, tmp_path):
    path = tmp_path / 'a.xlsx'

    def below_table(user):
        export_annotations(vb, user, path)
        rows = list(openpyxl.load_workbook(path).active.values)[1 + len(vb.segments):]
        assert all(value is None for row in rows for value in row[1:])
        return [row[0] for row in rows]
    unseen, unlabelled = (f'Warning: not all snippets have {text}/4)' for text in (
        'been seen (unseen = 1', 'labels (unlabelled = 1'))
    assert below_table('me') == [None, unseen, unlabelled]
    crud.mark_seen(vb.segments[2], 'me', 'd')
    assert below_table('me') == [None, unlabelled]
    crud.create_annotation(vb.segments[2], 'me', 'd', WALK)
    assert below_table('me') == []


def test_files(vb, tmp_path):
    vb.set_categories([Category(name='=1+1', labels=['é']), *vb.get_categories()])
    crud.create_annotation(vb.segments[2], 'me', 'd', '=1+1 - é')
    vb.segments[0].session = '00'
    path = tmp_path / 'a.xlsx'
    export_annotations(vb, 'me', path)
    book = openpyxl.load_workbook(path)
    assert book.sheetnames == ['Annotations']
    expected = [[value if value != '' else None for value in row]
                for row in annotation_table(vb, 'me')]
    assert annotation_warnings(vb, 'me') == []
    cells = [list(row) for row in book['Annotations'].iter_rows()]
    assert [[cell.value for cell in row] for row in cells] == expected
    # Text, and not a formula or a number
    assert not any(cell.data_type == 'f' for row in cells for cell in row)
    assert '00' in [cell.value for cell in cells[1]]
    export_counts(vb, 'me', path)
    book = openpyxl.load_workbook(path)
    assert book.sheetnames == ['Labels', 'Combinations']
    assert list(book['Labels'].values)[1:] == [tuple(row) for row in label_counts(vb, 'me')[1:]]
    assert book['Labels']['C2'].number_format == '0.0%'
    percentages = [row[3] for row in book['Combinations'].values][1:]
    assert sum(percentages) == pytest.approx(1)


def test_fields_named_as_other_columns(vb):
    for segment in vb.segments:
        segment.__pydantic_extra__.update({'seen': 'x', 'snippet': 'y', 'mouse': 'z'})
    titles, row, *_ = annotation_table(vb, 'me')
    n = titles.index('seen')
    assert titles[n - 3:n] == ['seen (from the name)', 'snippet (from the name)', 'mouse']
    assert row[n - 3:n + 1] == ['x', 'y', 'z', 1] and len(set(titles)) == len(titles)


def test_invisible_characters(vb, tmp_path):
    vb.set_categories([Category(name='move', labels=['wa\x07lk'])])
    export_annotations(vb, 'me', tmp_path / 'a.xlsx')
    titles = next(openpyxl.load_workbook(tmp_path / 'a.xlsx').active.values)
    assert 'move - walk' in titles
