"""
Export the annotations of a user to a spreadsheet (.xlsx), for analyses.

Labels are named as in the annotation file: "category - label".
"""
from collections import Counter
from io import BytesIO
from pathlib import Path
from typing import Any, List, Sequence, Tuple, Union
from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter
from core.crud import missing_categories
from core.models import VideoBase

NO_LABEL = '(no label)'
NOT_SEEN = '(not seen yet)'
PERCENTAGE = '0.0%'
Table = List[List[Any]]  # The first row contains the titles


def labels_of_user(vb: VideoBase, user: str) -> Tuple[List[str], List[List[str]]]:
    """
    Returns
    -------
    labels: list of str
        All the labels of the project, in their order. Then the ones that are not in the project
        anymore, if the user has annotations with them.
    selected: list of lists of str
        Labels of each snippet, in the same order
    """
    categories = vb.get_categories()
    labels = [full for category in categories for full in category.full_labels()]
    renamed = missing_categories(categories)  # Labels of old files have no category
    found = [{renamed.get(label, label) for label in segment.user_labels(user)}
             for segment in vb.segments]
    labels += sorted(set().union(*found) - set(labels))
    return labels, [[label for label in labels if label in used] for used in found]


def annotation_table(vb: VideoBase, user: str) -> Table:
    """
    One row per snippet, and one column per label: 1 if it is selected, 0 otherwise. The columns
    before the labels are the name of the snippet, the fields read from the names if any, and
    whether the user has seen the snippet, even without any label.
    """
    labels, selected = labels_of_user(vb, user)
    contents = [{'subject': segment.subject, 'date': segment.date, 'session': segment.session,
                 **(segment.__pydantic_extra__ or {})} for segment in vb.segments]
    names = dict.fromkeys(name for content in contents for name in content)
    fields = [name for name in names if any(content.get(name) for content in contents)]
    rows = [[segment.uid, *(content.get(field, '') for field in fields),
             int(segment.is_seen_by(user)), *(int(label in used) for label in labels)]
            for segment, content, used in zip(vb.segments, contents, selected, strict=True)]
    # Two columns can not have the same title
    others = {'snippet', 'seen', *labels}
    titles = [f'{field} (from the name)' if field in others else field for field in fields]
    return [['snippet', *titles, 'seen', *labels], *rows]


def label_counts(vb: VideoBase, user: str) -> Table:
    """Number of snippets with each label, alone or with other ones"""
    labels, selected = labels_of_user(vb, user)
    counts = Counter(label for used in selected for label in used)
    return [['label', 'snippets', 'percentage'],
            *([label, counts[label], counts[label] / len(vb.segments)] for label in labels)]


def combination_counts(vb: VideoBase, user: str) -> Table:
    """
    Number of snippets with exactly these labels, starting with the most frequent ones. Each
    snippet is counted once: the sum of the percentages is 100%.
    """
    _, selected = labels_of_user(vb, user)
    names = [' + '.join(used) or (NO_LABEL if segment.is_seen_by(user) else NOT_SEEN)
             for segment, used in zip(vb.segments, selected, strict=True)]
    counts = Counter(zip(names, map(len, selected), strict=True))
    return [['labels', 'number of labels', 'snippets', 'percentage'],
            *([name, n_labels, n, n / len(vb.segments)] for (name, n_labels), n in
              sorted(counts.items(), key=lambda item: (-item[1], item[0])))]


def annotation_warnings(vb: VideoBase, user: str) -> List[str]:
    """Tell if the work of the user does not seem to be finished"""
    n_total = len(vb.segments)
    n_unseen = n_total - sum(vb.segments_seen_by(user))
    n_unlabelled = n_total - sum(vb.segments_labeled_by(user))
    warnings = []
    if n_unseen:
        warnings.append('Warning: not all snippets have been seen '
                        f'(unseen = {n_unseen}/{n_total})')
    if n_unlabelled:
        warnings.append('Warning: not all snippets have labels '
                        f'(unlabelled = {n_unlabelled}/{n_total})')
    return warnings


def export_annotations(vb: VideoBase, user: str, path: Union[Path, str]) -> None:
    """Spreadsheet with one row per snippet. See annotation_table."""
    save_tables([('Annotations', annotation_table(vb, user))], path,
                annotation_warnings(vb, user))


def export_counts(vb: VideoBase, user: str, path: Union[Path, str]) -> None:
    """Spreadsheet with two sheets. See label_counts and combination_counts."""
    save_tables([('Labels', label_counts(vb, user)),
                 ('Combinations', combination_counts(vb, user))], path)


def save_tables(tables: Sequence[Tuple[str, Table]], path: Union[Path, str],
                warnings: Sequence[str] = ()) -> None:
    """One sheet per table, whose titles stay visible. Warnings are below the table, after a gap"""
    book = Workbook(write_only=True)
    for name, (titles, *rows) in tables:
        sheet = book.create_sheet(name)
        sheet.freeze_panes = 'B2'
        for ix, title in enumerate(titles, start=1):
            longest = max(len(str(row[ix - 1])) for row in [titles, *rows[:1000]])
            if title == 'percentage':
                longest = len(title)
            sheet.column_dimensions[get_column_letter(ix)].width = min(longest, 60) + 2
        for row in [titles, *rows]:
            cells = []
            for title, value in zip(titles, row, strict=True):
                if isinstance(value, str):  # Some invisible characters are refused by Excel
                    value = ILLEGAL_CHARACTERS_RE.sub('', value)
                cell = WriteOnlyCell(sheet, value=value)
                if isinstance(value, str):
                    cell.data_type = 's'  # Not a formula, even if it starts with "="
                if row is titles:
                    cell.font = Font(bold=True)
                elif title == 'percentage':
                    cell.number_format = PERCENTAGE
                cells.append(cell)
            sheet.append(cells)
        if warnings:
            sheet.append([])
        for warning in warnings:
            cell = WriteOnlyCell(sheet, value=warning)
            cell.font = Font(bold=True, color='D35400')  # Orange
            sheet.append([cell])
    # An existing file is only replaced once everything is ready
    content = BytesIO()
    book.save(content)
    Path(path).write_bytes(content.getvalue())
