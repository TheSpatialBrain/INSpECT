import json
import sys
from pathlib import Path
import openpyxl
import pytest
from PySide6 import QtWidgets
from PySide6.QtCore import QEvent, QPoint, QPointF, QSettings, Qt, QTimer, qWarning
from PySide6.QtGui import (QDesktopServices, QImage, QKeySequence, QMouseEvent, QShortcut,
                           QTextCursor, QWheelEvent)
from conftest import N_FRAMES, frame_id, make_video
from core import about, crud
from core.crud import LabelFilter
from core.log import log
from core.models import Category
from core.name_pattern import NamePattern
from core.snippets import read_snippets, write_annotation_file
from core.video_reader import ALL_CAMERAS
import gui.controls
from gui.controls import (AT_LEAST_ONE, MUST_HAVE, MUST_NOT_HAVE, Display, FilterDialog,
                          LabelButton, LabelText, NamePatternDialog, NameTable, ShortcutDialog,
                          SnippetsDialog, VideoTab, best_grid, simplify_key)
from gui.ui import UI, main, show_exception

LABELS = {'move': ['walk', 'run'], 'other': ['groom']}


@pytest.fixture
def write_json(write_json):
    "Annotation files contain labels, unless they are None"
    def _write(content, *args):
        if 'segments' in content:
            content = {'labels': LABELS, **content}
        return write_json(content, *args)
    return _write


@pytest.fixture
def errors(monkeypatch):
    "Error messages shown to the user"
    shown = []
    monkeypatch.setattr(QtWidgets.QMessageBox, 'critical', lambda *args: shown.append(args[1:]))
    return shown


@pytest.fixture(autouse=True)
def warnings(monkeypatch):
    "Warnings shown to the user"
    shown = []
    monkeypatch.setattr(QtWidgets.QMessageBox, 'warning', lambda *args: shown.append(args[1:]))
    return shown


@pytest.fixture(autouse=True)
def preferences(tmp_path):
    "Do not use, or change, the ones of the user who runs the tests"
    QSettings.setPath(QSettings.IniFormat, QSettings.UserScope, str(tmp_path / 'preferences'))


@pytest.fixture
def ui(qtbot, monkeypatch, errors):
    # Show the segments in the order of the file
    monkeypatch.setattr(crud.np.random, 'permutation', lambda x: crud.np.asarray(x))
    ui = UI()
    qtbot.addWidget(ui, before_close_func=lambda w: setattr(w.project, 'unsaved', False))
    ui.user_cb.setEditText('me')
    return ui


@pytest.fixture
def import_labels(ui, tmp_path, monkeypatch):
    def _import(labels=LABELS):
        path = tmp_path / 'labels.txt'
        path.write_text('\n'.join(f'{name}\n' + '\n'.join(f'- {lb}' for lb in lbs)
                                  for name, lbs in labels.items()))
        monkeypatch.setattr(QtWidgets.QFileDialog, 'getOpenFileName',
                            lambda *args: (str(path), ''))
        ui.import_labels_action.trigger()
    return _import


def click(ui, label):
    next(g.buttons[label] for g in ui.panel.groups.values() if label in g.buttons).click()


def ticked(ui):
    return ui.get_labels_ticked()


def annotations(ui, ix=0):
    return [(a.user, 'new' if a.date == ui.project.date else a.date, a.labels)
            for a in ui.project.vb.segments[ix].annotations]


def saved(ui, ix=0):
    content = json.loads(ui.project.path.read_text())
    return [(a['user'], a['labels']) for a in content['segments'][ix]['annotations']]


def file_labels(ui):
    return json.loads(ui.project.path.read_text())['labels']


def edit(ui, monkeypatch, category, label, new_name):
    "Add (empty label), or rename a label, as done by the label editor"
    if label == '':
        ui.label_editor.add_label.emit(category, new_name)
    else:
        ui.label_editor.rename_label.emit(category, label, new_name)


def test_annotations_are_saved_when_clicking(ui, segment, write_json):
    source = write_json({'segments': [segment()]})
    before = Path(source).read_text()
    ui.open_file(source)
    click(ui, 'walk')
    click(ui, 'groom')
    assert saved(ui) == [('me', ['move - walk', 'other - groom'])]
    click(ui, 'walk')
    assert saved(ui) == [('me', ['other - groom'])]
    # Same file, with its previous version in the history
    assert ui.project.path == Path(source)
    versions = crud.list_versions(source)
    assert [v.read_text() for v in versions] == [before]
    assert crud.is_version(versions[0])
    assert versions[0].parent == Path(source).parent / '.annotation_history'


def test_old_versions_are_moved(ui, segment, write_json, errors, monkeypatch):
    content = {'segments': [segment()]}
    source = Path(write_json(content))
    old = source.parent / '.base_2026_01_01-10_00_00.json'
    old.write_text(source.read_text())
    ui.open_file(str(source))
    version = source.parent / '.annotation_history' / 'base_2026_01_01-10_00_00.json'
    assert not old.exists() and crud.list_versions(source) == [version]
    assert '1 previous version moved' in ui.console.toPlainText()
    ui.open_file(str(version))
    assert len(errors) == 1 and 'history' in str(errors[0]) and ui.project.path == source
    # The file can be opened even if this is not possible
    old.write_text(source.read_text())

    def rename(*args):
        raise PermissionError('read only')
    monkeypatch.setattr(Path, 'rename', rename)
    ui.open_file(str(source))
    assert 'could not be moved' in ui.console.toPlainText() and len(errors) == 1
    assert len(crud.list_versions(source)) == 2


def test_previous_sessions_are_preserved(ui, segment, write_json):
    old = [('me', 'd1', ['move - walk']), ('me', 'd2', ['other - groom'])]
    ui.open_file(write_json({'segments': [segment(annotations=old)]}))
    assert ticked(ui) == ['move - walk', 'other - groom']
    click(ui, 'run')
    assert annotations(ui) == [*old, ('me', 'new', ['move - run'])]


def test_adding_a_label_keeps_the_annotations(ui, segment, write_json, monkeypatch):
    ui.open_file(write_json({'segments': [segment(annotations=[('me', 'd1', ['walk'])])]}))
    edit(ui, monkeypatch, 'move', '', 'jump')
    assert ticked(ui) == ['move - walk']
    click(ui, 'jump')
    assert annotations(ui) == [('me', 'd1', ['move - walk']), ('me', 'new', ['move - jump'])]
    assert file_labels(ui)['move'] == ['walk', 'run', 'jump']


def test_renaming_a_label(ui, segment, write_json, monkeypatch):
    ui.open_file(write_json({'segments': [segment(annotations=[('me', 'd1', ['walk'])])]}))
    edit(ui, monkeypatch, 'move', 'walk', 'stroll')
    assert ticked(ui) == ['move - stroll']
    assert saved(ui) == [('me', ['move - stroll'])]


def test_invalid_label(ui, import_labels, monkeypatch, errors):
    import_labels()
    edit(ui, monkeypatch, 'move', '', '')
    assert len(errors) == 1
    assert list(ui.panel.groups['move'].buttons) == ['walk', 'run']


def use_editor(ui, monkeypatch, *select, confirm=True):
    "Item of a category, or of a category and a label, in the label editor"
    if not ui.is_editing:
        ui.edit_labels_action.trigger()
    Box = QtWidgets.QMessageBox
    asked = []
    monkeypatch.setattr(Box, 'question', lambda *args: asked.append(args[2]) or (
        Box.Yes if confirm else Box.No))
    return ui.label_editor.item(*select), asked


def type_name(ui, qtbot, text, key=Qt.Key_Return):
    field = ui.label_editor._field
    field.selectAll()
    qtbot.keyClicks(field, text)
    qtbot.keyClick(field, key)


def focused(ui):
    item = ui.focusWidget()
    return item.category, item.label


@pytest.fixture
def editing(ui, qtbot, segment, write_json):
    walk = 'move - walk'
    ui.open_file(write_json({
        'segments': [segment('a', [('me', 'd', [walk])]), segment('b', [('you', 'd', [walk])])],
        'shortcuts': {'me': {walk: 'W'}}}))
    ui.activateWindow()
    qtbot.waitUntil(ui.isActiveWindow)
    ui.next_seg()  # The first one was seen by the user, and is shown last
    assert ui.c_seg.uid == 'a'
    ui.edit_labels_action.trigger()
    return ui.label_editor


def test_edit_mode(ui, editing, qtbot):
    assert editing.isVisible() and not ui._panel_area.isVisible()
    assert ui.edit_labels_action.isChecked() and focused(ui) == ('move', '')
    # The shortcuts of the labels do nothing, but the other ones can be used
    qtbot.keyClick(ui.focusWidget(), Qt.Key_W)
    assert ticked(ui) == ['move - walk']
    qtbot.keyClick(ui.focusWidget(), Qt.Key_Left)
    assert ui.c_seg.uid == 'b'
    ui.user_cb.setEditText('you')
    qtbot.keyClick(ui.focusWidget(), Qt.Key_Escape)
    assert not editing.isVisible() and ui._panel_area.isVisible()
    ui.user_cb.setEditText('me')
    assert ticked(ui) == []
    qtbot.keyClick(ui.focusWidget(), Qt.Key_W)
    assert ticked(ui) == ['move - walk']
    # Closed with the project
    for leave in (editing.done_btn.click, ui.edit_labels_action.trigger,
                  lambda: ui.open_file(str(ui.project.path)), ui.close_file):
        ui.edit_labels_action.trigger()
        assert editing.isVisible()
        leave()
        assert not editing.isVisible()
    assert ui.no_labels.isVisible() and not ui.edit_labels_action.isEnabled()


def test_names_in_the_editor(ui, editing, qtbot, errors):
    editing.add_btn.click()
    type_name(ui, qtbot, ' new ')
    assert file_labels(ui) == {**LABELS, 'new': []} and focused(ui) == ('new', '')
    editing.box('new').add_btn.click()
    type_name(ui, qtbot, 'jump')
    assert file_labels(ui)['new'] == ['jump'] and focused(ui) == ('new', 'jump')
    qtbot.mouseDClick(editing.item('move', 'walk'), Qt.LeftButton)
    type_name(ui, qtbot, 'slow walk')
    assert file_labels(ui)['move'] == ['slow walk', 'run']
    assert saved(ui) == [('me', ['move - slow walk'])]
    assert focused(ui) == ('move', 'slow walk')
    qtbot.keyClick(editing.item('move'), Qt.Key_F2)
    type_name(ui, qtbot, 'Locomotion')
    assert list(file_labels(ui)) == ['Locomotion', 'other', 'new']
    assert ticked(ui) == ['Locomotion - slow walk'] and errors == []
    # Cancelled, not changed, or impossible
    before = ui.project.path.read_text()
    for start in (editing.add_btn.click, editing.box('other').add_btn.click,
                  editing.item('other').rename):
        for text, key in (('x', Qt.Key_Escape), (' ', Qt.Key_Return)):
            start()
            type_name(ui, qtbot, text, key)
    editing.item('other').rename()
    type_name(ui, qtbot, 'other')
    assert ui.project.path.read_text() == before and errors == [] and ui.is_editing
    editing.item('other').rename()
    type_name(ui, qtbot, 'new')
    assert len(errors) == 1 and ui.project.path.read_text() == before
    assert editing.item('other').text_lbl.isVisible()


def test_name_accepted_by_clicking_elsewhere(ui, editing, qtbot):
    editing.item('move', 'walk').rename()
    qtbot.keyClicks(editing._field, 'stroll')
    qtbot.mouseClick(editing.item('other', 'groom'), Qt.LeftButton)
    qtbot.waitUntil(lambda: file_labels(ui)['move'] == ['stroll', 'run'])
    # When starting another change, or leaving
    editing.item('move', 'run').rename()
    qtbot.keyClicks(editing._field, 'sprint')
    editing.add_btn.click()
    assert file_labels(ui)['move'] == ['stroll', 'sprint']
    editing.item('other', 'groom').rename()
    qtbot.keyClicks(editing._field, 'wash')
    editing.done_btn.click()
    assert file_labels(ui)['other'] == ['wash'] and not ui.is_editing
    assert list(ui.panel.groups['other'].buttons) == ['wash']
    ui.edit_labels_action.trigger()
    editing.item('other', 'wash').rename()
    qtbot.keyClicks(editing._field, 'lick')
    ui.setAttribute(Qt.WA_DeleteOnClose, False)
    ui.close()
    assert file_labels(ui)['other'] == ['lick']


def test_moving_labels(ui, editing, qtbot, errors):
    walk = 'move - walk'

    def order():
        labels = {name: list(group.buttons) for name, group in ui.panel.groups.items()}
        assert list(labels.items()) == list(file_labels(ui).items())  # Dicts ignore the order
        return labels

    def press(category, label, key, modifier=Qt.NoModifier):
        qtbot.keyClick(editing.item(category, label), key, modifier)
    press('move', 'walk', Qt.Key_Down, Qt.AltModifier)
    assert order() == {'move': ['run', 'walk'], 'other': ['groom']}
    assert focused(ui) == ('move', 'walk')
    press('move', 'walk', Qt.Key_Down, Qt.AltModifier)  # Already the last one
    assert order()['move'] == ['run', 'walk']
    press('other', '', Qt.Key_Up, Qt.AltModifier)
    assert list(order()) == ['other', 'move'] and focused(ui) == ('other', '')
    press('other', '', Qt.Key_Down)
    assert focused(ui) == ('other', 'groom')
    press('other', 'groom', Qt.Key_Up)
    press('other', '', Qt.Key_Up)
    assert focused(ui) == ('other', '')
    # Everything else is the same
    assert ticked(ui) == [walk] and saved(ui) == [('me', [walk])]
    assert file_shortcuts(ui) == {walk: 'W'} and errors == []


def test_moving_to_another_category(ui, editing, monkeypatch, errors):
    item, asked = use_editor(ui, monkeypatch, 'move', 'walk', confirm=False)
    before = ui.project.path.read_text()
    editing.move_to(item, 'other', 0)
    assert '2 snippets' in asked[0] and '"move - walk" becomes "other - walk"' in asked[0]
    assert ui.project.path.read_text() == before
    item, asked = use_editor(ui, monkeypatch, 'move', 'walk')
    editing.move_to(item, 'other', 0)
    assert len(asked) == 1 and file_labels(ui) == {'move': ['run'], 'other': ['walk', 'groom']}
    assert ticked(ui) == ['other - walk'] and focused(ui) == ('other', 'walk')
    assert [saved(ui, ix) for ix in range(2)] == [
        [('me', ['other - walk'])], [('you', ['other - walk'])]]
    assert file_shortcuts(ui) == {'other - walk': 'W'}
    # With the menu. No question if the label was not used
    menu = editing.item_menu(editing.item('move', 'run'))
    submenu = menu.findChild(QtWidgets.QMenu)
    submenu.actions()[0].trigger()
    assert file_labels(ui) == {'move': [], 'other': ['walk', 'groom', 'run']} and len(asked) == 1
    # Already in this category
    editing.add_label.emit('move', 'walk')
    editing.move_to(editing.item('other', 'walk'), 'move', 0)
    assert len(errors) == 1 and 'already exists' in str(errors[0]) and len(asked) == 1


def send_drag(item, target, below=False, right=False, release=True):
    "Drag an item on a part of another widget"
    x = int(target.width() * (.75 if right else .25))
    y = target.height() - 2 if below else 2
    end = QPointF(target.mapToGlobal(QPoint(x, y)))
    start = QPointF(item.mapToGlobal(QPoint(20, 5)))
    events = [(QEvent.MouseButtonPress, start, Qt.LeftButton), (QEvent.MouseMove, end, Qt.NoButton)]
    if release:
        events.append((QEvent.MouseButtonRelease, end, Qt.LeftButton))
    for kind, pos, button in events:
        QtWidgets.QApplication.sendEvent(item, QMouseEvent(
            kind, QPointF(item.mapFromGlobal(pos.toPoint())), pos, button, Qt.LeftButton,
            Qt.NoModifier))


def test_dragging_labels(ui, editing, qtbot, monkeypatch):
    for name in ('jump', 'climb'):
        editing.add_label.emit('move', name)
    editing.add_category.emit('new')
    use_editor(ui, monkeypatch, 'new')

    def move(source, target, **kwargs):
        qtbot.wait(5)  # Until the layout is updated
        send_drag(editing.item(*source), editing.item(*target), **kwargs)
        return file_labels(ui)
    assert move(('move', 'walk'), ('move', 'jump'), below=True)['move'] == [
        'run', 'jump', 'walk', 'climb']
    assert move(('move', 'climb'), ('move', 'run'))['move'] == ['climb', 'run', 'jump', 'walk']
    assert move(('move', 'climb'), ('move', 'climb'), below=True)['move'][0] == 'climb'
    assert move(('move', 'jump'), ('move', ''))['move'] == ['jump', 'climb', 'run', 'walk']
    # In another category, which can be empty
    assert move(('move', 'jump'), ('new', ''))['new'] == ['jump']
    assert move(('move', 'walk'), ('other', 'groom'), below=True)['other'] == ['groom', 'walk']
    assert ticked(ui) == ['other - walk']
    # A category takes the place of the one under the mouse
    assert list(move(('new', ''), ('move', 'run'))) == ['new', 'move', 'other']
    assert list(move(('new', ''), ('move', ''))) == ['move', 'new', 'other']
    assert list(move(('move', ''), ('other', 'groom'))) == ['new', 'other', 'move']
    assert list(move(('move', ''), ('move', ''), below=True)) == ['new', 'other', 'move']
    # Or of the nearest one, and it can be dragged from anywhere in the box
    qtbot.wait(5)
    send_drag(editing.box('new'), editing.add_btn)
    assert list(file_labels(ui)) == ['other', 'move', 'new']
    # In the empty place after the last one
    qtbot.wait(5)
    last = editing.rect_of(editing.box('new'))
    target = editing.find_target(editing.item('other'), last.center() + QPoint(last.width(), 0))
    assert target.position == 2 and target.rect == last
    # Outside, or cancelled
    before = ui.project.path.read_text()
    qtbot.wait(5)
    send_drag(editing.item('move', 'run'), ui.nav.next_btn)
    send_drag(editing.item('move', 'run'), editing.item('new'), release=False)
    assert editing._line.isVisible() and editing._ghost.isVisible()
    qtbot.keyClick(editing.item('move', 'run'), Qt.Key_Escape)
    assert not editing._line.isVisible() and not editing._ghost.isVisible() and ui.is_editing
    assert ui.project.path.read_text() == before


def test_deleting_from_the_editor(ui, editing, qtbot, monkeypatch):
    item, asked = use_editor(ui, monkeypatch, 'move', 'run')
    item.delete_btn.click()
    qtbot.keyClick(editing.item('move'), Qt.Key_Delete)
    assert len(asked) == 2 and file_labels(ui) == {'other': ['groom']}
    editing.item('other').delete()
    # A category can still be added
    assert ui.project.categories == [] and editing.add_btn.isVisible()
    assert not ui.no_labels.isVisible()
    editing.add_btn.click()
    type_name(ui, qtbot, 'new')
    assert file_labels(ui) == {'new': []}


NAMES_TABLE = 'string\tDDDDDDDD_SS_TT_AAAA\ndate\tDDDDDDDD\nsession\tSS\ntrial\tTT\nsubject\tAAAA'


def use_names_dialog(ui, monkeypatch, text, accept=True):
    "Type a table in the dialog, and return it"
    dialogs = []

    def fake_exec(dialog):
        dialogs.append((dialog, dialog.text_edit.toPlainText()))
        dialog.text_edit.setPlainText(text)
        dialogs.append([[dialog.table.item(row, column).text() for column in
                         range(dialog.table.columnCount())]
                        for row in range(dialog.table.rowCount())])
        dialogs.append((dialog.apply_btn.isEnabled(), dialog.message_lbl.text()))
        return accept and dialog.apply_btn.isEnabled()
    monkeypatch.setattr(NamePatternDialog, 'exec', fake_exec)
    ui.names_action.trigger()
    (_, initial), rows, (enabled, message) = dialogs
    return initial, rows, enabled, message


def test_reading_the_names(ui, segment, write_json, monkeypatch, errors):
    files = {'a': '20211213_02_07_RF12-cam_1.avi', 'b': '20211214_03_01_RF13-cam_1.avi',
             'c': 'other.avi'}
    ui.open_file(write_json({'segments': [segment(k, files=[f]) for k, f in files.items()]}))
    errors.clear()

    def content():
        return json.loads(Path(ui.project.path).read_text())
    before = content()
    # Nothing is saved without a valid table that matches some of the names
    for text, expected in [('', 'no "string" line'), ('string XX_YY\nx XX', '0 of the 3 names')]:
        initial, _, enabled, message = use_names_dialog(ui, monkeypatch, text)
        assert initial.startswith('string\t20211213_02_07_RF12-cam_1\ndate\t\n')
        assert not enabled and expected in message
    use_names_dialog(ui, monkeypatch, NAMES_TABLE, accept=False)
    assert content() == before
    _, rows, enabled, message = use_names_dialog(ui, monkeypatch, NAMES_TABLE)
    assert enabled and message.startswith('Found in 2 of the 3 names. In the string')
    assert rows[0] == ['other', '-', '-', '-', '-']  # Problems first
    assert rows[1] == ['20211213_02_07_RF12-cam_1', '20211213', '02', '07', 'RF12']
    after = content()
    keys = ('date', 'session', 'trial', 'subject')
    assert [[seg[k] for k in keys] for seg in after['segments']] == [
        ['20211213', '02', '07', 'RF12'], ['20211214', '03', '01', 'RF13'], ['', '', '', '']]
    assert after['name_pattern']['string'] == 'DDDDDDDD_SS_TT_AAAA'
    console = ui.console.toPlainText()
    assert 'was not found in 1 of the 3 names' in console and '- other' in console
    assert len(crud.list_versions(ui.project.path)) == 1
    # Can be changed. Fields that are not used anymore are removed
    initial, *_ = use_names_dialog(ui, monkeypatch, 'string DDDDDDDD_BB\ndate DDDDDDDD\nbox BB')
    assert initial == NAMES_TABLE
    first = content()['segments'][0]
    assert first['box'] == '02' and 'trial' not in first and first['subject'] == ''
    ui.open_file(str(ui.project.path))
    assert ui.project.vb.name_pattern == {'string': 'DDDDDDDD_BB', 'date': 'DDDDDDDD', 'box': 'BB'}
    assert errors == [] or all('not' in str(e) for e in errors)  # Missing videos


def test_name_table(qtbot):
    window = QtWidgets.QWidget()
    qtbot.addWidget(window)
    used = []
    for key in (Qt.Key_D, Qt.Key_Right):
        QShortcut(QKeySequence(key), window, lambda: used.append(1))
    table = NameTable(window)
    table.resize(400, 300)
    table.set_text('string\t20211213_RF12\ndate\t')
    window.show()
    window.activateWindow()
    qtbot.waitUntil(window.isActiveWindow)
    # Typing is not using the shortcuts
    table.setFocus()
    table.setCurrentCell(1, 1)
    qtbot.keyClick(table, Qt.Key_D)
    qtbot.keyClick(table, Qt.Key_Right)
    assert used == []
    # A line can be added
    for (row, column), text in {(0, 1): 'DDDDDDDD_AAAA', (1, 1): 'DDDDDDDD', (2, 0): 'subject',
                                (2, 1): 'AAAA'}.items():
        table.item(row, column).setText(text)
    assert table.rowCount() == 4
    assert table.text() == 'string\tDDDDDDDD_AAAA\ndate\tDDDDDDDD\nsubject\tAAAA'
    # Paste a table, or a single cell
    table.paste('string\tDDDDDDDD_SS\r\nday\tDDDDDDDD\r\n')
    assert table.text() == 'string\tDDDDDDDD_SS\nday\tDDDDDDDD'
    table.setCurrentCell(1, 0)
    table.paste('date\n')
    assert table.text().endswith('date\tDDDDDDDD')
    qtbot.keyClick(table, Qt.Key_Delete)
    assert table.text() == 'string\tDDDDDDDD_SS\n\tDDDDDDDD'


def test_name_to_fill(ui, segment, write_json):
    names = ['20211213_a', '20211214_b']
    ui.open_file(write_json({'segments': [segment(n, files=[f'{n}.avi']) for n in names]}))
    for name in names:
        assert ui.names_text().splitlines()[0] == f'string\t{name}'
        ui.next_seg()
    # Until there is one in the file
    ui.apply_names(NamePattern.from_text('string DDDDDDDD_*\nday DDDDDDDD'))
    assert ui.names_text() == 'string\tDDDDDDDD_*\nday\tDDDDDDDD'
    first = json.loads(Path(ui.project.path).read_text())['segments'][0]
    # Not after the annotations, where it would seem to be a part of them
    assert first['day'] == '20211213' and list(first)[-1] == 'annotations'


def test_copying_from_the_console(ui, qtbot, segment, write_json, monkeypatch):
    exported = []
    for name in ('export_action', 'export_counts_action'):
        action = getattr(ui, name)
        action.triggered.disconnect()
        action.triggered.connect(lambda *_, name=name: exported.append(name))
    ui.open_file(write_json({'segments': [segment('a')]}))
    ui.activateWindow()
    qtbot.waitUntil(ui.isActiveWindow)
    ui.console.setFocus()
    qtbot.keyClick(ui.console, Qt.Key_A, Qt.ControlModifier)
    qtbot.keyClick(ui.console, Qt.Key_C, Qt.ControlModifier)
    assert exported == [] and ui.console.textCursor().selectedText().count('opened') == 1
    assert 'Annotation file opened' in QtWidgets.QApplication.clipboard().text()
    ui.focus_cameras()
    qtbot.keyClick(ui.focusWidget(), Qt.Key_A, Qt.ControlModifier)
    qtbot.keyClick(ui.focusWidget(), Qt.Key_C, Qt.ControlModifier)
    assert exported == ['export_action', 'export_counts_action']
    # Also when the menu is closed
    qtbot.keyClick(ui.focusWidget(), Qt.Key_K, Qt.ControlModifier)
    assert ui.player.progress.isHidden()


def test_names_of_new_snippets_are_read(ui, monkeypatch, tmp_path):
    folder = tmp_path / 'snippets'
    folder.mkdir()
    for name in ('m1_s01', 'm2_s01'):
        make_video(folder / f'{name}.avi', 0)
    ui.set_categories([Category(name='move', labels=['walk'])])
    path = write_annotation_file(read_snippets(folder, n_cameras=1), ui.project.categories,
                                 tmp_path / 'a.json')
    ui.open_file(str(path))
    use_names_dialog(ui, monkeypatch, 'string A+_sSS\nsubject A\nsession SS')
    make_video(folder / 'mouse3_s02.avi', 0)
    make_video(folder / 'wrong.avi', 0)
    Box = QtWidgets.QMessageBox
    monkeypatch.setattr(Box, 'question', lambda *args: Box.Yes)  # There is a single camera
    choose_folder(ui, monkeypatch, folder, None)
    segments = {seg.uid: (seg.subject, seg.session) for seg in ui.project.vb.segments}
    assert segments == {'m1_s01': ('m1', '01'), 'm2_s01': ('m2', '01'),
                        'mouse3_s02': ('mouse3', '02'), 'wrong': ('', '')}
    assert 'was not found in 1 of the 2 names' in ui.console.toPlainText()


def test_deleting_labels(ui, segment, write_json, monkeypatch, errors):
    ui.open_file(write_json({'segments': [
        segment('a', [('me', 'd', ['walk', 'move - run']), ('you', 'd', ['move - walk'])]),
        segment('b', [('you', 'd', ['move - walk'])]),
        segment('c', [('you', 'd', ['other - groom'])])]}))
    ui.seg_ix = 2  # The only one labeled by this user
    item, asked = use_editor(ui, monkeypatch, 'move', 'walk', confirm=False)
    item.delete_btn.click()
    assert '"move - walk"' in asked[0] and 'annotations of 2 snippets' in asked[0]
    assert ticked(ui) == ['move - walk', 'move - run'] and crud.list_versions(ui.project.path) == []
    use_editor(ui, monkeypatch, 'move', 'walk')[0].delete_btn.click()
    assert file_labels(ui) == {'move': ['run'], 'other': ['groom']}
    assert [saved(ui, ix) for ix in range(3)] == [
        [('me', ['move - run']), ('you', [])], [('you', [])], [('you', ['other - groom'])]]
    assert ui.stats.c_count_lbl.text() == '1 / 3'
    assert focused(ui) == ('move', '')
    # Including the changes made just before, in the same session
    click(ui, 'groom')
    item, asked = use_editor(ui, monkeypatch, 'other')
    item.delete_btn.click()
    assert 'the category "other" and its 1 labels' in asked[0] and '2 snippets' in asked[0]
    assert file_labels(ui) == {'move': ['run']} and list(ui.panel.groups) == ['move']
    version = json.loads(crud.list_versions(ui.project.path)[-1].read_text())
    assert version['segments'][0]['annotations'][-1]['labels'] == ['other - groom']
    # Without any labels left
    use_editor(ui, monkeypatch, 'move')[0].delete_btn.click()
    ui.label_editor.done_btn.click()
    assert file_labels(ui) is None and ui.no_labels.isVisible() and errors == []


def use_filter(ui, monkeypatch, all_of=(), any_of=(), none_of=(), not_seen=False):
    "Return the result displayed in the dialog, and whether the filter could be applied"
    result = []

    def fill(dialog):
        dialog.clear_btn.click()
        for condition, labels in {MUST_HAVE: all_of, AT_LEAST_ONE: any_of,
                                  MUST_NOT_HAVE: none_of}.items():
            dialog.condition_btns[condition].click()
            for label in labels:
                dialog.labels[label].click()
        if not_seen:
            dialog.not_seen_cb.click()
        result.extend([dialog.result_lbl.text(), dialog.apply_btn.isEnabled()])
        return dialog.apply_btn.isEnabled()
    monkeypatch.setattr(FilterDialog, 'exec', fill)
    ui.filter_action.trigger()
    return result


def scroll(ui):
    "Names of the snippets that can be displayed"
    ui.seg_ix = 0
    seen = [ui.c_seg.uid]
    for _ in range(10):
        ui.next_seg()
        if ui.c_seg.uid != seen[-1]:
            seen.append(ui.c_seg.uid)
    return ''.join(seen)


def test_filter(ui, segment, write_json, monkeypatch, errors):
    assert not ui.filter_action.isEnabled()
    ui.open_file(write_json({'segments': [
        segment('a', [('me', 'd', ['walk'])]),  # From a previous version
        segment('b', [('me', 'd1', ['move - walk']), ('me', 'd2', ['other - groom'])]),
        segment('c', [('me', 'd', ['other - groom']), ('you', 'd', ['move - walk'])]),
        segment('d')]}))
    walk, run, groom = 'move - walk', 'move - run', 'other - groom'
    assert scroll(ui) == 'dabc'
    # Nothing to apply
    assert use_filter(ui, monkeypatch) == ['Choose at least one label', False]
    assert use_filter(ui, monkeypatch, [run]) == ['<b>No snippet matches</b>', False]
    assert use_filter(ui, monkeypatch, [walk, run])[1] is False
    assert scroll(ui) == 'dabc' and not ui.stats.filter_btn.isVisible()
    # Another snippet is displayed if the current one does not match
    assert use_filter(ui, monkeypatch, [walk, groom]) == ['1 snippet matches', True]
    assert ui.c_seg.uid == 'b' and scroll(ui) == 'b'
    assert ui.stats.filter_lbl.text() == f'Filter: 1 / 1, must have {walk}, {groom}'
    # Filters are applied to all the snippets, not to the previous filter
    assert use_filter(ui, monkeypatch, any_of=[walk, groom]) == ['3 snippets match', True]
    assert ui.c_seg.uid == 'b'
    assert ui.stats.filter_lbl.text() == (
        f'Filter: 2 / 3, must have at least one of {walk}, {groom}')
    assert scroll(ui) == 'abc'
    use_filter(ui, monkeypatch, none_of=[walk])
    assert scroll(ui) == 'dc'
    use_filter(ui, monkeypatch, [walk], none_of=[groom])
    assert scroll(ui) == 'a'
    use_filter(ui, monkeypatch, not_seen=True)
    assert scroll(ui) == 'd'
    use_filter(ui, monkeypatch, [walk])
    assert scroll(ui) == 'ab' and ui.stats.filter_lbl.text() == f'Filter: 2 / 2, must have {walk}'
    # The snippet does not disappear while it is edited
    ui.seg_ix = 0
    click(ui, 'walk')
    assert ui.c_seg.uid == 'a' and scroll(ui) == 'ab'
    ui.stats.filter_btn.click()
    assert ui.c_seg.uid == 'b' and scroll(ui) == 'dabc' and ui.stats.filter_lbl.text() == ''
    # A snippet has no label anymore, but was seen
    assert ui.stats.c_count_lbl.text() == '3 / 4' and errors == []
    assert ui.stats.labeled_lbl.text() == '2 / 4'


def test_filter_is_removed_when_it_is_not_valid_anymore(ui, segment, write_json, monkeypatch):
    ui.open_file(write_json({'segments': [segment('a', [('me', 'd', ['move - walk'])]),
                                          segment('b')]}))

    def filtered():
        return ui.stats.filter_btn.isVisible() and scroll(ui) == 'a'
    use_filter(ui, monkeypatch, ['move - walk'])
    edit(ui, monkeypatch, 'move', '', 'jump')
    assert filtered()
    edit(ui, monkeypatch, 'move', 'walk', 'stroll')
    assert not filtered() and scroll(ui) == 'ba'
    use_filter(ui, monkeypatch, ['move - stroll'])
    assert filtered()
    ui.user_cb.setEditText('you')
    assert not filtered() and scroll(ui) == 'ba'
    ui.user_cb.setEditText('me')
    use_filter(ui, monkeypatch, ['move - stroll'])
    ui.open_file(str(ui.project.path))
    assert not filtered() and scroll(ui) == 'ba'


def test_filter_dialog(qtbot):
    walk, run, groom = 'move - walk', 'move - run', 'other - groom'
    categories = [Category(name=name, labels=labels) for name, labels in LABELS.items()]
    current = LabelFilter(all_of=(walk,), none_of=(groom,))
    dialog = FilterDialog(categories, lambda f: 3, current)
    qtbot.addWidget(dialog)
    dialog.show()
    assert dialog.filter() == current and dialog.apply_btn.isEnabled()

    def color(label):
        image = dialog.labels[label].grab().toImage()
        return image.pixelColor(image.width() - 8, image.height() // 2).name()
    assert (color(walk), color(groom)) == ('#a5d6a7', '#ef9a9a')
    assert dialog.labels[walk].text() == '✓  walk' and dialog.labels[run].text() == 'run'
    # The first condition is selected by default. A label has a single condition
    dialog.labels[groom].click()
    assert dialog.filter() == LabelFilter(all_of=(walk, groom)) and color(groom) == '#a5d6a7'
    dialog.condition_btns[MUST_NOT_HAVE].click()
    dialog.labels[walk].click()
    dialog.labels[run].click()
    dialog.labels[run].click()  # Cancel
    assert dialog.filter() == LabelFilter(all_of=(groom,), none_of=(walk,))
    assert dialog.description_lbl.text() == f'must have {groom}; must not have {walk}'
    dialog.not_seen_cb.click()
    assert dialog.filter() == LabelFilter(not_seen=True) and not dialog.area.isEnabled()
    dialog.clear_btn.click()
    assert dialog.filter().is_empty() and dialog.area.isEnabled()
    assert not dialog.apply_btn.isEnabled()


def test_changing_user(ui, segment, write_json):
    ui.open_file(write_json({'segments': [segment(annotations=[('me', 'd1', ['walk'])])]}))
    ui.user_cb.setEditText('you')
    assert ticked(ui) == []
    click(ui, 'run')
    assert annotations(ui) == [('me', 'd1', ['move - walk']), ('you', 'new', ['move - run'])]
    ui.user_cb.setEditText('')
    assert not ui.panel.isEnabled()
    ui.user_cb.setEditText('me')
    assert ui.panel.isEnabled() and ticked(ui) == ['move - walk']


def test_one_version_per_session(ui, segment, write_json, errors):
    source = write_json({'segments': [segment()]})
    for n, label in enumerate(['walk', 'run', 'groom']):
        ui.open_file(source)
        assert len(crud.list_versions(source)) == n  # Nothing modified yet
        click(ui, label)
        click(ui, label)
        click(ui, label)
        assert len(crud.list_versions(source)) == n + 1
    labels = [label for _, labels in saved(ui) for label in labels]
    assert labels == ['move - walk', 'move - run', 'other - groom']
    assert errors == []


def test_file_modified_by_someone_else(ui, segment, write_json, errors):
    source = write_json({'segments': [segment('a')]})
    ui.open_file(source)
    click(ui, 'walk')
    other = json.dumps({'segments': [segment('a', [('you', 'd', ['other - groom'])])]})
    Path(source).write_text(other)
    click(ui, 'run')
    # Both are kept
    assert Path(source).read_text() == other
    assert ui.project.path.name == f'base_{ui.project.date}.json' and len(errors) == 1
    assert ui.path_le.text() == str(ui.project.path)
    click(ui, 'groom')
    assert saved(ui) == [('me', ['move - walk', 'move - run', 'other - groom'])]
    assert len(errors) == 1


def test_history_can_not_be_modified(ui, segment, write_json, errors):
    ui.open_file(write_json({'segments': [segment()]}, '.base_2026_12_24-11_00_00.json'))
    assert len(errors) == 1 and ui.c_seg is None


def test_failed_save(ui, segment, write_json, monkeypatch, errors):
    ui.show()
    source = write_json({'segments': [segment('a'), segment('b')]})
    ui.open_file(source)
    save = crud.save_json

    def fail(*args):
        raise OSError('Disk full')
    monkeypatch.setattr(crud, 'save_json', fail)
    click(ui, 'walk')
    assert len(errors) == 1 and 'Disk full' in str(errors[0]) and ui.unsaved_lbl.isVisible()
    # A single window with the error, as long as the user only annotates
    click(ui, 'run')
    ui.next_seg()
    ui.prev_seg()
    assert len(errors) == 1 and ticked(ui) == ['move - walk', 'move - run']
    ui.names_action.trigger()  # This function needs the file to be saved
    assert len(errors) == 2
    # Can not leave without confirming
    Box = QtWidgets.QMessageBox
    answers = [Box.No, Box.No]
    monkeypatch.setattr(Box, 'question', lambda *args: answers.pop(0))
    assert not ui.close()
    other = write_json({'segments': [segment('c')]}, 'other.json')
    ui.open_file(other)
    assert ui.c_seg.uid == 'a' and ui.project.unsaved and answers == []
    # Saved as soon as it is possible again
    monkeypatch.setattr(crud, 'save_json', save)
    ui.next_seg()
    assert saved(ui) == [('me', ['move - walk', 'move - run'])]
    assert not ui.unsaved_lbl.isVisible() and len(errors) == 2
    # Another file can be opened, even if the first one can not be saved anymore
    monkeypatch.setattr(crud, 'save_json', fail)
    click(ui, 'groom')
    assert len(errors) == 3
    answers.append(Box.Yes)
    ui.open_file('missing.json')  # Then nothing is lost yet
    assert ui.project.unsaved and len(errors) == 4
    answers.append(Box.Yes)
    ui.open_file(other)
    assert ui.c_seg.uid == 'c' and not ui.project.unsaved and not ui.unsaved_lbl.isVisible()
    assert 'groom' not in Path(source).read_text().split('segments')[1]


def test_long_names(ui, qtbot, segment, write_json):
    label, category = 'a long label & ' * 12, 'a long category ' * 12
    ui.show()
    ui.open_file(write_json({'segments': [segment('a')], 'labels': {'move': ['walk']}}))
    qtbot.wait(10)
    width = ui.minimumSizeHint().width()
    ui.open_file(write_json({'segments': [segment('a')], 'labels': {category: [label, 'x']},
                             'shortcuts': {'me': {f'{category} - {label}': 'W'}}}, 'long.json'))
    qtbot.wait(10)
    button = ui.panel.button(f'{category} - {label}')
    assert button.width() <= 400 and button.shown_text().endswith('[W]')
    assert label in button.toolTip() and ui.panel.button(f'{category} - x').toolTip() == ''
    assert ui.minimumSizeHint().width() < width + 400
    ui.edit_labels_action.trigger()
    qtbot.wait(10)
    item = ui.label_editor.item(category, label)
    assert ui.minimumSizeHint().width() < width + 500 and item.toolTip() == label
    item.rename()  # The whole name can be edited
    assert ui.label_editor._field.text() == label


def test_names_are_not_shortened_for_nothing(qtbot, monkeypatch):
    monkeypatch.setattr(gui.controls, 'MAX_LABEL_WIDTH', 1000)  # Some systems have large fonts
    for text in ('Walking', 'Sniffing_rearing  [S]', 'R&&D'):
        button = LabelButton(text)
        qtbot.addWidget(button)
        button.resize(button.sizeHint())
        assert button.shown_text() == text.replace('&&', '&')


def test_restoring_does_not_save_meanwhile(ui, segment, write_json, monkeypatch):
    ui.open_file(write_json({'segments': [segment('a'), segment('b')]}))
    click(ui, 'walk')
    ui.next_seg()
    active = []
    monkeypatch.setattr(QtWidgets.QInputDialog, 'getItem', lambda *args: (
        active.append(ui._seen_timer.isActive()), ('', False))[1])
    ui.restore_file()
    assert active == [False] and ui._seen_timer.isActive()


def test_navigation(ui, qtbot, segment, write_json):
    ui.open_file(write_json({'segments': [
        segment('a', [('me', 'd', ['walk'])]), segment('b'), segment('c')]}))
    seen = []
    for step in [None, ui.prev_seg, ui.next_seg, ui.next_seg, ui.next_seg, ui.prev_seg]:
        if step is not None:
            step()
        seen.append((ui.c_seg.uid, ticked(ui)))
    # Unlabeled segments first
    assert seen == [('b', []), ('b', []), ('c', []), ('a', ['move - walk']),
                    ('a', ['move - walk']), ('c', [])]


def test_counts_and_order_depend_on_the_user(qtbot, ui, segment, write_json):
    walk = ['move - walk']
    marie, paul = ('marie', 'd', walk), ('paul', 'd', walk)
    count = ui.stats.c_count_lbl
    path = write_json({'segments': [
        segment('a', [marie, paul]), segment('b', [marie]), segment('c', [paul]), segment('d')]})
    ui.user_cb.setEditText('')
    ui.open_file(path)
    assert ui.c_seg.uid == 'a' and count.text() == '- / 4'
    # The snippet does not change while typing the name
    line = ui.user_cb.lineEdit()
    qtbot.keyClicks(line, 'marie')
    assert ui.c_seg.uid == 'a' and count.text() == '2 / 4'
    qtbot.keyClick(line, Qt.Key_Return)
    assert ui.c_seg.uid == 'c' and scroll(ui) == 'cdab'
    # The current snippet is not labeled by the other user: it stays on display
    ui.seg_ix = 3
    ui.user_cb.setEditText('paul')
    line.editingFinished.emit()
    assert ui.c_seg.uid == 'b' and count.text() == '2 / 4'
    assert scroll(ui) == 'bdac'
    # Everything is labeled: stay on the same one
    for ix in (0, 1):
        ui.seg_ix = ix
        click(ui, 'walk')
    assert count.text() == '4 / 4'
    ui.user_cb.setEditText('')
    ui.order_for_user()
    ui.seg_ix = 2
    shown = ui.c_seg.uid
    ui.user_cb.setEditText('paul')
    line.editingFinished.emit()
    assert ui.c_seg.uid == shown and ui.seg_ix == 0


def test_clicking_just_after_typing_the_user_name(ui, qtbot, segment, write_json):
    """
    The field loses the focus when the mouse is pressed: the snippet must not change before the
    button is released, otherwise the label would be given to another snippet.
    """
    walked = [('marie', 'd', ['move - walk'])]
    ui.open_file(write_json({'segments': [segment('a', walked), segment('b', walked),
                                          segment('c'), segment('d')]}))
    ui.activateWindow()
    qtbot.waitUntil(ui.isActiveWindow)

    def type_marie_on(uid):
        ui.user_cb.setEditText('me')
        ui.user_confirmed()
        ui.seg_ix = [seg.uid for seg in ui.project.order.segments].index(uid)
        ui.user_cb.setFocus()
        ui.user_cb.lineEdit().selectAll()
        qtbot.keyClicks(ui.user_cb.lineEdit(), 'marie')
        assert ui.c_seg.uid == uid
    type_marie_on('a')
    qtbot.mouseClick(ui.panel.button('move - run'), Qt.LeftButton)
    assert ui.c_seg.uid == 'a' and saved(ui, 0)[-1] == ('marie', ['move - run'])
    assert [saved(ui, ix) for ix in (2, 3)] == [[], []]
    # The first snippet that was not seen is not skipped
    type_marie_on('b')
    qtbot.mouseClick(ui.nav.next_btn, Qt.LeftButton)
    assert ui.c_seg.uid == 'c' and ui.seg_ix == 1


def test_next_snippet_before_leaving_the_user_field(ui, segment, write_json):
    ui.open_file(write_json({'segments': [
        segment('a', [('zoe', 'd', ['move - walk'])]), segment('b'), segment('c')]}))
    ui.user_cb.setEditText('zoe')
    ui.next_seg()  # Not skipped
    assert ui.c_seg.uid == 'b'
    ui.next_seg()
    assert ui.c_seg.uid == 'c'


def test_counts(ui, segment, write_json):
    ui.open_file(write_json({'segments': [
        segment('a', [('me', 'd', ['walk'])]), segment('b'), segment('c', [('me', 'd', ['x'])])]}))
    assert ui.stats.c_count_lbl.text() == '2 / 3'
    click(ui, 'groom')
    assert ui.stats.c_count_lbl.text() == '3 / 3'


@pytest.mark.parametrize('content', [{'segments': []}, {'wrong': 1}])
def test_invalid_file(ui, segment, write_json, errors, content):
    ui.open_file(write_json({'segments': [segment('a')]}))
    ui.open_file(write_json(content, 'invalid.json'))
    assert len(errors) == 1
    click(ui, 'walk')
    assert annotations(ui) == [('me', 'new', ['move - walk'])]


def test_tabs_follow_the_number_of_cameras(ui, segment, write_json, videos):
    ui.open_file(write_json({'segments': [segment('a'), segment('b', files=videos[:1])]}))
    tabs = ui.video_tabs.tabs
    assert [tabs.tabText(ix) for ix in range(tabs.count())] == ['0', '1', '2', 'All cameras']
    tabs.setCurrentIndex(1)
    ui.video_tabs.next_tab()  # From the tab which is displayed
    assert tabs.currentIndex() == ui.video_reader.camera == 2
    ui.next_seg()
    assert tabs.count() == 1 and ui.video_reader.camera == 0
    assert tabs.tabText(0) == 'Camera 1'  # No other video to compare with
    ui.prev_seg()
    assert tabs.count() == 4


def test_all_the_cameras(ui, qtbot, segment, write_json, videos):
    ui.open_file(write_json({'segments': [
        segment('a'), segment('b', files=[videos[0], 'missing.avi']),
        segment('c', files=videos[:1])]}))
    tabs, mosaic = ui.video_tabs.tabs, ui.video_tabs.mosaic
    ui.video_reader.stop()
    ui.video_reader.c_frame = 7

    def shown():
        "Number written in each image of the mosaic"
        ids = []
        for image in mosaic._images:
            pixels = [image.pixelColor(b * 16 + 8, 32).lightness() for b in range(8)
                      ] if not image.isNull() else None
            ids.append(pixels and sum((value > 127) << b for b, value in enumerate(pixels)))
        return ids
    qtbot.keyClick(ui, Qt.Key_4, Qt.AltModifier)
    assert ui.video_tabs.shows_all() and ui.video_reader.camera == ALL_CAMERAS
    assert shown() == [frame_id(camera, 7) for camera in range(3)]
    ui.player.next_frame_btn.click()
    assert shown() == [frame_id(camera, 8) for camera in range(3)]
    mosaic.grab()  # Paints it
    # Kept for the next snippets, even if a video is missing
    ui.next_seg()
    ui.video_reader.stop()
    ui.video_reader.c_frame = 3
    assert ui.video_tabs.shows_all() and shown() == [frame_id(0, 3), None]
    mosaic.grab()
    # Images as large as possible, without overlap
    cells = mosaic.cells()
    assert all(mosaic.rect().toRectF().contains(cell) for cell in cells)
    assert not cells[0].intersects(cells[1])
    # A single camera
    ui.next_seg()
    assert tabs.count() == 1 and ui.video_reader.camera == 0
    ui.prev_seg()
    assert tabs.count() == 3 and tabs.currentIndex() == 0
    # Double-click to enlarge a camera
    ui.seg_ix = 0
    tabs.setCurrentWidget(mosaic)
    qtbot.wait(50)
    qtbot.mouseDClick(mosaic, Qt.LeftButton, pos=mosaic.cells()[1].center().toPoint())
    assert tabs.currentIndex() == 1 and ui.video_reader.camera == 1
    # Kept when opening a file
    tabs.setCurrentWidget(mosaic)
    ui.open_file(str(ui.project.path))
    assert ui.video_tabs.shows_all() and None not in shown()
    ui.close_file()
    assert tabs.count() == 0


@pytest.mark.parametrize('n, size, expected', [
    (1, (800, 600), (1, 1)), (2, (800, 600), (1, 2)), (2, (1200, 600), (2, 1)),
    (4, (800, 600), (2, 2)), (6, (1000, 600), (3, 2)), (6, (300, 1500), (1, 6))])
def test_best_grid(n, size, expected):
    assert best_grid(n, 4 / 3, *size) == expected


def test_missing_video(ui, segment, write_json, videos, warnings):
    ui.open_file(write_json({'segments': [
        segment('a', files=[videos[0], 'missing.avi']), segment('b', files=['missing.avi']),
        segment('c')]}))
    assert 'missing.avi' in ui.statusBar().currentMessage()
    # All the videos are checked when opening the file
    assert len(warnings) == 1 and '2 of the 6 videos' in warnings[0][1]
    assert '2 of the 6 videos' in ui.console.toPlainText()
    assert ui.video_reader.playing
    ui.next_seg()
    assert not ui.video_reader.playing
    click(ui, 'walk')
    ui.next_seg()
    assert ui.video_reader.playing and ui.statusBar().currentMessage() == ''


def test_whole_videos_are_played(ui, segment, write_json):
    ui.open_file(write_json({'segments': [segment(begin=10, end=20)]}))
    assert ui.video_reader.c_frame == 0
    ui.video_reader.prev_frame()
    assert ui.video_reader.c_frame == N_FRAMES - 1


def test_keyboard_and_player(ui, qtbot, segment, write_json):
    ui.open_file(write_json({'segments': [segment('a'), segment('b')]}))
    ui.activateWindow()
    qtbot.waitUntil(ui.isActiveWindow)
    ui.setFocus()
    qtbot.keyClick(ui, Qt.Key_Right)
    assert ui.c_seg.uid == 'b'
    qtbot.keyClick(ui, Qt.Key_PageDown)
    assert ui.video_reader.camera == 1
    qtbot.keyClick(ui, Qt.Key_3, Qt.AltModifier)
    assert ui.video_reader.camera == 2
    ui.player.next_frame_btn.click()
    frame = ui.video_reader.c_frame
    ui.player.speed_sl.setValue(0)
    assert not ui.video_reader.playing
    ui.player.next_frame_btn.click()
    assert ui.video_reader.c_frame == frame + 1
    ui.player.play_btn.click()
    assert ui.video_reader.playing


def test_controls_are_grayed_out_without_a_file(ui, import_labels, segment, write_json):
    player = ui.player
    controls = [player.play_btn, player.prev_frame_btn, player.next_frame_btn,
                player.speed_sl, ui.nav.prev_btn, ui.nav.next_btn]

    def enabled():
        return {control.isEnabled() for control in controls}
    assert enabled() == {False} and not player.normal_speed_btn.isEnabled()
    import_labels()
    assert enabled() == {False}
    ui.open_file(write_json({'segments': [segment('a')]}))
    assert enabled() == {True} and not player.normal_speed_btn.isEnabled()  # Already normal
    player.speed_sl.setValue(0)
    assert player.normal_speed_btn.isEnabled()
    ui.close_file()
    assert enabled() == {False} and not player.normal_speed_btn.isEnabled()


def test_top_bar(ui, segment, write_json):
    assert ui.path_le.isReadOnly() and ui.path_le.text() == ''
    source = write_json({'segments': [segment('a')]})
    ui.open_file(source)
    assert ui.path_le.text() == str(Path(source))
    ui.open_file('missing.json')
    assert ui.path_le.text() == str(Path(source))  # Still the one which is open


def test_open_from_the_start_screen(ui, segment, write_json, monkeypatch):
    source = write_json({'segments': [segment('a')]})
    monkeypatch.setattr(QtWidgets.QFileDialog, 'getOpenFileName', lambda *args: (source, ''))
    ui.no_labels.open_btn.click()
    assert ui.c_seg.uid == 'a' and not ui.no_labels.isVisible()


def test_playback_speed(ui, segment, write_json):
    player, timer = ui.player, ui.video_reader._timer
    ui.open_file(write_json({'segments': [segment('a')]}))  # Videos at 30 fps
    assert player.speed_lbl.text() == '×1 (30 fps)' and timer.interval() == 33
    assert not player.normal_speed_btn.isEnabled()
    ui.video_reader.stop()
    seen = []
    for position in range(player.speed_sl.minimum(), player.speed_sl.maximum() + 1):
        player.speed_sl.setValue(position)
        seen.append((player.speed_lbl.text(), timer.interval()))
    assert (seen[0], seen[4], seen[-1]) == (
        ('×0.1 (3 fps)', 333), ('×0.75 (22.5 fps)', 44), ('×4 (120 fps)', 8))
    player.normal_speed_btn.click()
    assert timer.interval() == 33 and not ui.video_reader.playing


def test_videos_start_at_normal_speed(ui, segment, write_json, tmp_path):
    slow = tmp_path / 'slow.avi'
    make_video(slow, 0, frame_rate=10)
    source = write_json({'segments': [segment('a'), segment('b', files=[str(slow)]),
                                      segment('c', files=['missing.avi']), segment('d')]})
    ui.open_file(source)

    def speeds():
        ui.seg_ix = 0
        seen = [ui.player.speed_lbl.text()]
        for _ in range(3):
            ui.next_seg()
            seen.append(ui.player.speed_lbl.text())
        return seen
    # The one of each video, or 30 fps if it is not known
    normal = ['×1 (30 fps)', '×1 (10 fps)', '×1 (30 fps)', '×1 (30 fps)']
    assert speeds() == normal
    # The speed that the user chose is kept for the next snippets
    ui.player.speed_sl.setValue(ui.player.SPEEDS.index(.5))
    assert speeds() == ['×0.5 (15 fps)', '×0.5 (5 fps)', '×0.5 (15 fps)', '×0.5 (15 fps)']
    # Until going back to the normal one, or opening a file
    ui.player.normal_speed_btn.click()
    assert speeds() == normal
    ui.player.speed_sl.setValue(0)
    ui.open_file(source)
    assert speeds() == normal


def test_about(ui, monkeypatch):
    shown = []
    monkeypatch.setattr(QtWidgets.QMessageBox, 'about', lambda *args: shown.append(args[2]))
    ui.about_action.trigger()
    assert about.get_version() and f'<b>Version:</b> {about.get_version()}' in shown[0]
    assert 'Romain Fayat, Rémi Proville, Guillaume Dugué' in shown[0]
    assert 'Fayat et al., 2025, DOI: <a href="https://doi.org/10.1371/journal.pbio.' in shown[0]
    for version, text in [('1.0.0', '1.0.0<br>'),
                          ('1.1.0.dev0', '1.1.0.dev0 (development version, not released yet)<br>')]:
        monkeypatch.setattr(about, 'get_version', lambda version=version: version)
        ui.about_action.trigger()
        assert text in shown[-1]


def test_cameras_can_be_changed_after_opening_a_file(ui, qtbot, segment, write_json):
    source = write_json({'segments': [segment('a')]})
    ui.activateWindow()
    qtbot.waitUntil(ui.isActiveWindow)
    ui.open_file(source)
    ui.video_tabs.tabs.setCurrentIndex(2)
    ui.open_file(source)
    assert ui.video_reader.camera == 0 and ui.video_tabs.tabs.tabBar().hasFocus()
    # From the tabs, then from anywhere
    key = Qt.MetaModifier if sys.platform == 'darwin' else Qt.ControlModifier
    qtbot.keyClick(ui.video_tabs.tabs.tabBar(), Qt.Key_Tab, key)
    assert ui.video_reader.camera == 1
    button = ui.panel.groups['move'].buttons['walk']
    button.setFocus()
    qtbot.keyClick(button, Qt.Key_Tab, key)
    assert ui.video_reader.camera == 2


def test_user_names_are_not_case_sensitive(ui, qtbot, segment, write_json, monkeypatch):
    ui.open_file(write_json({'segments': [
        segment('a', [('Marie', 'd1', ['move - walk']), ('MARIE', 'd2', ['other - groom'])]),
        segment('b')]}))
    ui.user_cb.setEditText(' MaRie')
    assert ticked(ui) == ['move - walk', 'other - groom']
    click(ui, 'run')
    click(ui, 'walk')
    assert saved(ui) == [('marie', ['other - groom']), ('marie', ['move - run'])]
    use_filter(ui, monkeypatch, ['move - run'])
    ui.user_cb.setEditText('marie')
    assert ui.stats.filter_btn.isVisible()  # Same user
    ui.user_cb.setEditText('MARIE')
    qtbot.keyClick(ui.user_cb.lineEdit(), Qt.Key_Return)
    assert ui.user_cb.currentText() == 'marie'


@pytest.mark.parametrize('size', [(600, 800), (1200, 500)])
def test_image_is_not_distorted(qtbot, size):
    tab = VideoTab()
    qtbot.addWidget(tab)
    tab.resize(*size)
    tab.show()
    image = QImage(400, 300, QImage.Format_RGB888)
    image.fill(Qt.red)
    tab.on_new_image(image)
    shown = tab.grab().toImage()
    red = [(x, y) for x in range(shown.width()) for y in range(shown.height())
           if shown.pixelColor(x, y) == Qt.red]
    width, height = (max(v) - min(v) + 1 for v in zip(*red, strict=True))
    assert width / height == pytest.approx(4 / 3, rel=.02)


def wheel(widget, position, notches):
    event = QWheelEvent(QPointF(position), widget.mapToGlobal(QPointF(position)), QPoint(),
                        QPoint(0, 120 * notches), Qt.NoButton, Qt.NoModifier, Qt.NoScrollPhase,
                        False)
    QtWidgets.QApplication.sendEvent(widget, event)


def test_zoom(qtbot):
    display = Display()
    qtbot.addWidget(display)
    display.resize(400, 300)
    display.show()
    wheel(display, QPoint(100, 100), 1)  # No image
    assert display.zoom == 1
    image = QImage(400, 300, QImage.Format_RGB888)
    image.fill(Qt.red)
    display.on_image_received(image)
    whole = display.image_rect()
    wheel(display, QPoint(100, 100), -1)  # Not smaller than the widget
    assert display.zoom == 1
    # What is under the cursor does not move
    position = QPointF(200, 100)
    part = display.part_at(position)
    for _ in range(4):
        wheel(display, position.toPoint(), 1)
        assert (display.part_at(position) - part).manhattanLength() < 1e-6
    assert display.zoom == pytest.approx(1.25 ** 4)
    # Drag. There is no empty space on the sides
    qtbot.mousePress(display, Qt.LeftButton, pos=QPoint(200, 100))
    qtbot.mouseMove(display, QPoint(220, 110))
    assert (display.part_at(QPointF(220, 110)) - part).manhattanLength() < 1e-6
    qtbot.mouseMove(display, QPoint(2000, 2000))
    qtbot.mouseRelease(display, Qt.LeftButton, pos=QPoint(2000, 2000))
    assert display.image_rect().topLeft() == QPointF(display.contentsRect().topLeft())
    qtbot.mouseMove(display, QPoint(0, 0))
    assert display.image_rect().topLeft() == QPointF(display.contentsRect().topLeft())
    # Kept for the next images of the video, and there is a limit
    display.on_image_received(image.copy())
    wheel(display, QPoint(100, 100), 50)
    assert display.zoom == Display.MAX_ZOOM
    display.grab()
    qtbot.mouseDClick(display, Qt.LeftButton)
    assert display.zoom == 1 and display.image_rect() == whole
    # Back to the whole image, with the wheel or for another snippet
    wheel(display, QPoint(100, 100), 3)
    wheel(display, QPoint(300, 200), -3)
    assert display.zoom == 1 and display.image_rect() == whole
    wheel(display, QPoint(100, 100), 3)
    display.on_image_received(QImage())
    assert display.zoom == 1


def test_play_and_pause(qtbot, ui, segment, write_json):
    button, reader = ui.player.play_btn, ui.video_reader
    qtbot.keyClick(ui, Qt.Key_Space)  # No file
    assert not reader.playing and not button.playing
    ui.open_file(write_json({'segments': [segment('a'), segment('b')]}))
    ui.activateWindow()
    qtbot.waitUntil(ui.isActiveWindow)
    assert reader.playing and button.playing and button.toolTip() == 'Pause (space bar)'
    icons = [button.grab().toImage()]
    button.click()
    assert not reader.playing and not button.playing and button.toolTip() == 'Play (space bar)'
    icons.append(button.grab().toImage())
    assert icons[0] != icons[1]
    # The space bar does not select the label, or click on the button, that has the focus
    label = ui.panel.groups['move'].buttons['walk']
    for widget in (ui, label, button, ui.nav.next_btn, ui.console):
        widget.setFocus()
        for _ in range(2):
            playing = reader.playing
            qtbot.keyClick(widget, Qt.Key_Space)
            assert reader.playing != playing and button.playing == reader.playing
    assert ticked(ui) == [] and ui.c_seg.uid == 'a'
    # Can be typed in a name
    ui.user_cb.lineEdit().setFocus()
    ui.user_cb.lineEdit().setText('a')
    playing = reader.playing
    qtbot.keyClicks(ui.user_cb.lineEdit(), ' b')
    assert ui.user == 'a b' and reader.playing == playing
    # The other functions change the button too
    ui.next_seg()
    assert button.playing
    ui.player.next_frame_btn.click()
    assert not button.playing
    button.click()
    assert button.playing
    ui.close_file()
    assert not button.playing


def test_symbols_of_the_player(ui):
    "They are different, and have a name"
    player = ui.player
    buttons = [player.prev_frame_btn, player.play_btn, player.next_frame_btn]
    assert [btn.accessibleName() for btn in buttons] == ['Previous frame', 'Play', 'Next frame']
    assert all(btn.accessibleName() in btn.toolTip() for btn in buttons)
    images = [btn.grab().toImage() for btn in buttons]
    assert images[0] != images[1] != images[2] != images[0]


def test_progress_bar(qtbot, ui, segment, write_json):
    bar, reader = ui.player.progress, ui.video_reader
    bar.grab()
    qtbot.mouseClick(bar, Qt.LeftButton, pos=QPoint(5, 5))  # No file
    assert reader.c_frame == 0 and bar.n_frames == 0
    ui.open_file(write_json({'segments': [segment('a'), segment('b')]}))
    n = reader.n_frames
    ui.player.toggle()
    assert (bar.frame, bar.n_frames) == (reader.c_frame, n) and not reader.playing

    def middle_of(frame):
        return QPoint(round((frame + .5) * bar.width() / n), bar.height() // 2)
    for frame in (n - 1, 0, 2):
        qtbot.mouseClick(bar, Qt.LeftButton, pos=middle_of(frame))
        assert reader.c_frame == bar.frame == frame and not reader.playing
    ui.player.next_frame()
    assert bar.frame == 3
    # Drag, even outside of the bar
    qtbot.mousePress(bar, Qt.LeftButton, pos=middle_of(1))
    for x, frame in [(middle_of(2).x(), 2), (10000, n - 1), (-50, 0)]:
        event = QMouseEvent(QEvent.MouseMove, QPointF(x, 5), QPointF(x, 5), Qt.NoButton,
                            Qt.LeftButton, Qt.NoModifier)
        QtWidgets.QApplication.sendEvent(bar, event)
        assert reader.c_frame == frame
    qtbot.mouseRelease(bar, Qt.LeftButton)
    # The video goes on if it is playing
    ui.player.toggle()
    qtbot.mouseClick(bar, Qt.LeftButton, pos=middle_of(1))
    assert reader.playing
    bar.frame_rate = 10
    assert bar.describe(5).startswith(f'0.50 s / {n / 10:.2f} s (frame 6')
    ui.close_file()
    assert bar.n_frames == 0


def test_hidden_progress_bar(qtbot, ui, segment, write_json):
    bar, action = ui.player.progress, ui.progress_action
    assert action.isChecked() and not bar.isHidden()
    ui.show()
    position = ui.player.speed_sl.x()
    action.trigger()
    assert bar.isHidden() and not action.isChecked()
    qtbot.wait(10)
    assert ui.player.speed_sl.x() == position
    ui.open_file(write_json({'segments': [segment('a')]}))
    assert bar.isHidden()
    # Also the next time
    other = UI()
    qtbot.addWidget(other)
    assert other.player.progress.isHidden() and not other.progress_action.isChecked()
    other.progress_action.trigger()
    assert not other.player.progress.isHidden()
    another = UI()
    qtbot.addWidget(another)
    assert another.progress_action.isChecked() and not another.player.progress.isHidden()


def test_recent_files(ui, segment, write_json, tmp_path, monkeypatch, errors):
    def shown():
        ui.fill_recent_menu()  # Done when the menu is opened
        return [a for a in ui.recent_menu.actions() if not a.isSeparator()][:-1]

    def names():
        return [Path(a.data()).name for a in shown()]
    assert shown() == [] and not ui.recent_menu.isEnabled()
    content = {'segments': [segment('a')]}
    paths = [write_json(content, f'{name}.json') for name in ('a', 'b, é & c', 'd')]
    ui.open_file(paths[0])
    assert names() == [] and not ui.recent_menu.isEnabled()  # Already open
    ui.open_file(paths[1])
    assert names() == ['a.json'] and ui.recent_menu.isEnabled()
    ui.open_file(paths[2])
    assert names() == ['b, é & c.json', 'a.json']
    assert shown()[0].text().startswith('&1')
    shown()[0].trigger()
    assert ui.project.path == Path(paths[1]) and names() == ['d.json', 'a.json']
    # Files that can not be opened are not added
    ui.open_file(str(tmp_path / 'missing.json'))
    assert len(errors) == 1 and names() == ['d.json', 'a.json']
    # File which does not exist anymore
    Box = QtWidgets.QMessageBox
    Path(paths[2]).unlink()
    answers = [Box.No, Box.Yes]
    monkeypatch.setattr(Box, 'question', lambda *args: answers.pop(0))
    shown()[0].trigger()
    assert names() == ['d.json', 'a.json']
    shown()[0].trigger()
    assert names() == ['a.json'] and ui.project.path == Path(paths[1]) and answers == []
    for ix in range(12):
        ui.open_file(write_json(content, f'{ix}.json'))
    assert names() == [f'{ix}.json' for ix in range(10, 1, -1)]
    ui.recent_menu.actions()[-1].trigger()
    assert shown() == [] and not ui.recent_menu.isEnabled()


def test_export(ui, segment, write_json, tmp_path, monkeypatch, errors):
    walk = 'move - walk'
    assert not ui.export_action.isEnabled() and not ui.export_counts_action.isEnabled()
    ui.open_file(write_json({'segments': [
        segment('a', [('me', 'd', [walk]), ('you/x', 'd', ['move - run'])]), segment('b')]}))
    proposed = []

    def choose(name):
        def get_name(parent, title, path, *args):
            proposed.append(Path(path).name)
            return str(tmp_path / name) if name else '', ''
        monkeypatch.setattr(QtWidgets.QFileDialog, 'getSaveFileName', get_name)
    choose('')  # Cancelled
    ui.export_action.trigger()
    choose('a')
    ui.export_action.trigger()
    rows = list(openpyxl.load_workbook(tmp_path / 'a.xlsx').active.values)
    column = rows[0].index(walk)
    assert [(row[0], row[column]) for row in rows[1:]] == [
        ('a', 1), ('b', 0), (None, None),
        ('Warning: not all snippets have been seen (unseen = 1/2)', None),
        ('Warning: not all snippets have labels (unlabelled = 1/2)', None)]
    assert 'Exported the annotations of me (1 / 2 snippets seen)' in ui.console.toPlainText()
    assert errors == []
    # A file that was not displayed by the dialog is not replaced
    ui.export_counts_action.trigger()
    assert len(errors) == 1 and 'already exists' in str(errors[0])
    ui.user_cb.setEditText('you/x')
    choose('b.xlsx')
    ui.export_counts_action.trigger()
    counts = {row[0]: row[1] for row in openpyxl.load_workbook(tmp_path / 'b.xlsx').active.values}
    assert counts['move - run'] == 1 and counts[walk] == 0
    stem = ui.project.path.stem
    assert proposed[1:] == [f'{stem}_me_annotations.xlsx', f'{stem}_me_counts.xlsx',
                            f'{stem}_you_x_counts.xlsx']
    # Not possible to write there
    choose('missing/c.xlsx')
    ui.export_action.trigger()
    assert len(errors) == 2
    ui.user_cb.setEditText('')
    ui.export_action.trigger()
    assert len(errors) == 3 and 'user name' in str(errors[2])


def test_long_snippet_name(qtbot, ui, segment, write_json):
    ui.show()
    name = 'subject_' * 30 + 'end'
    ui.open_file(write_json({'segments': [segment('a')]}))
    qtbot.wait(10)  # The layout is not updated at once
    width = ui.minimumSizeHint().width()
    label = ui.stats.c_viewing_lbl
    assert label.shown_text() == 'a'
    label.setText(name)
    qtbot.wait(10)
    assert ui.minimumSizeHint().width() < width + 100
    assert label.shown_text().endswith('end') and len(label.shown_text()) < len(name)
    assert label.toolTip() == name


def test_seen(ui, segment, write_json):
    count, labeled = ui.stats.c_count_lbl, ui.stats.labeled_lbl
    ui.open_file(write_json({'segments': [segment('a'), segment('b'), segment('c')]}))

    def wait():
        "Without really waiting"
        assert ui._seen_timer.isActive()
        ui._seen_timer.stop()
        ui._seen_timer.timeout.emit()

    def seen(user='me'):
        segments = json.loads(Path(ui.project.path).read_text())['segments']
        return [seg['uid'] for seg in segments for an in seg['annotations']
                if an['user'] == user and an.get('seen')]
    first = ui.c_seg.uid
    assert count.text() == '0 / 3' and labeled.text() == '0 / 3'
    # Only looking at the file does not modify it
    before = ui.project.path.read_text()
    wait()
    assert ui.project.path.read_text() == before and count.text() == '0 / 3'
    ui.next_seg()
    assert seen() == [first] and count.text() == '1 / 3'
    # Not if it is only displayed for an instant
    ui.next_seg()
    assert seen() == [first]
    # A label is enough, and the snippet is still seen without it
    click(ui, 'walk')
    assert count.text() == '2 / 3' and labeled.text() == '1 / 3'
    click(ui, 'walk')
    wait()
    assert count.text() == '2 / 3' and labeled.text() == '0 / 3'
    assert sorted(seen()) == sorted([first, ui.c_seg.uid])
    # The other user, once the name is complete
    ui.user_cb.lineEdit().setText('yo')
    ui._seen_timer.start()
    wait()
    ui.user_cb.lineEdit().setText('you')
    ui.user_entered()
    assert seen('yo') == [] and count.text() == '0 / 3'
    assert seen('you') == []  # Maybe only to look at the labels of this user
    path, uid = ui.project.path, ui.c_seg.uid
    ui.next_seg()
    assert seen('you') == [uid]
    wait()  # At once from now on
    assert sorted(seen('you')) == sorted([uid, ui.c_seg.uid])
    # The snippets that were not seen come first
    ui.open_file(str(path))
    assert ui.c_seg.uid != uid
    ui.close_file()
    assert not ui._seen_timer.isActive() and labeled.text() == ''


def test_not_seen(ui, segment, write_json, tmp_path):
    "By mistake"
    def wait_and_read():
        ui._seen_timer.timeout.emit()
        return [an for seg in json.loads(Path(ui.project.path).read_text())['segments']
                for an in seg['annotations'] if an.get('seen')]
    # No user
    ui.user_cb.setEditText('')
    ui.open_file(write_json({'segments': [segment('a'), segment('b')]}))
    assert wait_and_read() == []
    # The user was chosen by INSpECT, and has not done anything yet
    ui.open_file(write_json({'segments': [segment('a'), segment('b')],
                             'shortcuts': {'marie': {'move - walk': 'W'}}}, 'marie.json'))
    assert ui.user == 'marie' and wait_and_read() == []
    ui.next_seg()  # The first one is now seen
    ui._seen_timer.stop()
    assert ui.stats.c_count_lbl.text() == '1 / 2'
    assert [an['user'] for an in wait_and_read()] == ['marie', 'marie']
    # The videos are missing
    ui.user_cb.setEditText('me')
    ui.open_file(write_json({'segments': [segment('a', files=['missing.avi'])]}, 'missing.json'))
    assert wait_and_read() == []


def test_filter_seen_without_label(qtbot, ui, segment, write_json):
    ui.open_file(write_json({'segments': [segment('a'), segment('b')]}))
    click(ui, 'walk')
    click(ui, 'walk')
    dialog = FilterDialog(ui.project.categories, lambda f: len(crud.filter_segments(
        ui.project.vb, ui.project.categories, 'me', f)))
    qtbot.addWidget(dialog)
    dialog.not_seen_cb.click()
    dialog.no_label_cb.click()
    assert dialog.filter() == crud.LabelFilter(no_label=True) and dialog.apply_btn.isEnabled()
    assert not dialog.not_seen_cb.isChecked() and not dialog.area.isEnabled()
    dialog.not_seen_cb.click()
    assert dialog.filter() == crud.LabelFilter(not_seen=True)
    dialog.not_seen_cb.click()
    assert dialog.filter().is_empty() and dialog.area.isEnabled()


def test_no_more_snippets(ui, segment, write_json):
    ui.next_seg()  # No file
    ui.prev_seg()
    ui.open_file(write_json({'segments': [segment('a', [('me', 'd', ['move - run'])]),
                                          segment('b'), segment('c')]}))

    def message(function):
        "Warning displayed by this function"
        ui.console.clear()
        function()
        text = ui.console.toPlainText()
        return text.split('WARNING: ')[1] if text else ''
    assert message(ui.prev_seg) == 'This is the first snippet: there is no previous one'
    assert ui.seg_ix == 0
    assert [message(ui.next_seg) for _ in range(3)] == [
        '', '', 'This is the last snippet: there is no next one']
    assert ui.seg_ix == 2 and message(ui.prev_seg) == ''
    ui.apply_filter(crud.LabelFilter(all_of={'move - run'}))
    assert message(ui.next_seg) == (
        'This is the last snippet that matches the filter: there is no next one')


def test_edge_warning(qtbot, ui, segment, write_json):
    edge = ui.video_tabs.edge
    edge._timer.setInterval(50)
    ui.show()
    qtbot.waitExposed(ui)
    ui.open_file(write_json({'segments': [segment('a'), segment('b')]}))
    ui.user_cb.setEditText('me')
    ui.focus_cameras()

    def n_warnings():
        return ui.console.toPlainText().count('WARNING: This is the')
    # As long as the button is held down
    qtbot.mousePress(ui.nav.prev_btn, Qt.LeftButton)
    qtbot.wait(100)
    area = ui.video_tabs.video_area()
    assert edge.isVisible() and edge.geometry().left() == area.left()
    assert edge.height() == area.height()
    qtbot.mouseRelease(ui.nav.prev_btn, Qt.LeftButton)
    assert not edge.isVisible() and n_warnings() == 1 and ui.seg_ix == 0
    # Not when there is another snippet, even if it is the last one
    qtbot.mousePress(ui.nav.next_btn, Qt.LeftButton)
    assert not edge.isVisible()
    qtbot.mouseRelease(ui.nav.next_btn, Qt.LeftButton)
    assert not edge.isVisible() and n_warnings() == 1 and ui.seg_ix == 1
    # A short press is visible. Going back hides the strip at once
    qtbot.keyClick(ui, Qt.Key_Right)
    assert edge.isVisible() and edge.geometry().right() == area.right() and n_warnings() == 2
    qtbot.waitUntil(lambda: not edge.isVisible())
    qtbot.keyClick(ui, Qt.Key_Right)
    assert edge.isVisible() and n_warnings() == 3
    qtbot.keyClick(ui, Qt.Key_Left)
    assert not edge.isVisible() and ui.seg_ix == 0
    # A single warning when the key is held down
    for _ in range(5):
        qtbot.keyPress(ui, Qt.Key_Left)
    qtbot.wait(100)
    assert edge.isVisible() and n_warnings() == 4
    ui.resize(ui.width() + 50, ui.height() + 50)
    assert edge.height() == ui.video_tabs.video_area().height()
    qtbot.keyRelease(ui, Qt.Key_Left)
    assert not edge.isVisible()
    # The key is released in another window
    qtbot.keyPress(ui, Qt.Key_Left)
    qtbot.wait(100)
    assert edge.isVisible() and n_warnings() == 5
    QtWidgets.QApplication.sendEvent(ui, QEvent(QEvent.WindowDeactivate))
    assert not edge.isVisible()


def test_frame_shortcuts(qtbot, ui, segment, write_json):
    ui.open_file(write_json({'segments': [segment('a'), segment('b')]}))
    uid = ui.c_seg.uid
    ui.player.next_frame()  # Stopped
    frame = ui.video_reader.c_frame
    qtbot.keyClick(ui, Qt.Key_Right, Qt.ControlModifier)
    qtbot.keyClick(ui, Qt.Key_Right, Qt.ControlModifier)
    assert ui.video_reader.c_frame == frame + 2
    qtbot.keyClick(ui, Qt.Key_Left, Qt.ControlModifier)
    assert ui.video_reader.c_frame == frame + 1
    assert ui.c_seg.uid == uid and not ui.video_reader.playing


def test_starting_a_project(ui, import_labels, tmp_path, monkeypatch, errors):
    assert ui.project.categories == [] and ui.no_labels.isVisible()
    assert not ui._panel_area.isVisible()
    for action in [ui.new_action, ui.edit_labels_action, ui.update_action, ui.restore_action]:
        assert not action.isEnabled()
    folder = tmp_path / 'any name'
    folder.mkdir()
    for camera in range(2):
        make_video(folder / f'a_{camera}.avi', camera)
    ui.new_file()  # In case it is called in another way
    assert len(errors) == 1 and 'labels have to be defined first' in errors[0][1]
    import_labels()
    assert not ui.no_labels.isVisible() and ui._panel_area.isVisible()
    assert ui.new_action.isEnabled() and ui.edit_labels_action.isEnabled()
    assert list(ui.panel.groups) == ['move', 'other'] and not ui.panel.isEnabled()
    # The labels can still be changed
    edit(ui, monkeypatch, 'other', '', 'sniff')
    proposed = []
    choose_folder(ui, monkeypatch, folder, tmp_path / 'any name_annotations.json',
                  proposed=proposed)
    assert proposed == [str(tmp_path / 'any name_annotations.json')]
    assert file_labels(ui) == {'move': ['walk', 'run'], 'other': ['groom', 'sniff']}
    assert ui.panel.isEnabled() and ui.update_action.isEnabled()
    click(ui, 'sniff')
    assert saved(ui) == [('me', ['other - sniff'])] and len(errors) == 1


def type_labels(ui, qtbot, *lines):
    "One key at a time. An empty line is pressing Enter again"
    for line in lines:
        qtbot.keyClicks(ui.no_labels.text_edit, line)
        qtbot.keyClick(ui.no_labels.text_edit, Qt.Key_Return)


def test_typing_the_labels(ui, qtbot, tmp_path, monkeypatch, errors):
    panel = ui.no_labels
    assert not panel.use_btn.isEnabled() and panel.message_lbl.text() == ''
    type_labels(ui, qtbot, 'move')
    assert 'category "move" has no label' in panel.message_lbl.text()
    assert not panel.use_btn.isEnabled()
    type_labels(ui, qtbot, 'walk', 'run', '', 'other', 'groom')
    assert panel.text_edit.toPlainText() == 'move\n- walk\n- run\nother\n- groom\n- '
    assert panel.message_lbl.text() == 'Categories: 2, labels: 3'
    panel.use_btn.click()
    assert {c.name: c.labels for c in ui.project.categories} == LABELS and not panel.isVisible()
    assert ui.new_action.isEnabled() and 'Labels defined: 3 labels' in ui.console.toPlainText()
    folder = tmp_path / 'snippets'
    folder.mkdir()
    make_video(folder / 'a_1.avi', 0)
    choose_folder(ui, monkeypatch, folder, tmp_path / 'new.json')
    assert file_labels(ui) == LABELS and not ui.project.labels_only_here and errors == []


def test_editing_the_typed_text(qtbot):
    edit = LabelText()
    qtbot.addWidget(edit)

    def press(text, position):
        edit.setPlainText(text)
        cursor = edit.textCursor()
        cursor.setPosition(position)
        edit.setTextCursor(cursor)
        qtbot.keyClick(edit, Qt.Key_Return)
        return edit.toPlainText()
    assert press('ab', 2) == 'ab\n- '
    assert press('ab', 0) == '\nab'  # Before a category
    assert press('ab\n- c\n- d', 6) == 'ab\n- c\n- \n- d'  # Between two labels
    assert press('ab\n- ', 5) == 'ab\n'
    assert press('', 0) == '\n'


def test_typed_labels_are_not_lost(ui, qtbot, segment, write_json, monkeypatch):
    source = write_json({'segments': [segment('a')]})
    monkeypatch.setattr(QtWidgets.QFileDialog, 'getOpenFileName', lambda *args: (source, ''))
    Box = QtWidgets.QMessageBox
    answers, asked = [], []
    monkeypatch.setattr(Box, 'question', lambda *args: asked.append(args[2]) or answers.pop(0))
    ui.setAttribute(Qt.WA_DeleteOnClose, False)
    type_labels(ui, qtbot, 'new', 'x', '')
    for leave in (ui.open_action.trigger, ui.close, lambda: ui.open_recent(source)):
        answers.append(Box.No)
        leave()
        assert ui.isVisible() and ui.project.path is None and ui.no_labels.use_btn.isEnabled()
    ui.no_labels.use_btn.click()
    answers.append(Box.No)
    ui.close()
    assert ui.isVisible() and ui.project.categories[0].name == 'new' and len(asked) == 4
    answers.append(Box.Yes)
    ui.open_action.trigger()
    assert ui.project.path == Path(source) and list(ui.panel.groups) == ['move', 'other']
    # Saved with the file
    ui.close()
    assert not ui.isVisible() and len(asked) == 5 and answers == []


def test_labels_come_from_the_file(ui, import_labels, segment, write_json):
    import_labels({'imported': ['x']})
    ui.open_file(write_json({'segments': [segment()], 'labels': {'a': ['b']}}))
    assert list(ui.panel.groups) == ['a']
    ui.open_file(write_json({'segments': [segment()]}, 'other.json'))
    assert list(ui.panel.groups) == ['move', 'other']
    # Without labels, the ones of the previous file must not be added to this one
    ui.open_file(write_json({'segments': [segment()], 'labels': None}, 'old.json'))
    assert ui.no_labels.isVisible() and not ui.new_action.isEnabled()
    assert 'This file has no labels' in ui.console.toPlainText()
    import_labels()
    assert ui.project.path.name == 'old.json' and file_labels(ui) == LABELS


def test_importing_labels_before_opening_a_previous_file(ui, import_labels, segment, write_json):
    import_labels()
    ui.open_file(write_json({'segments': [segment(annotations=[('me', 'd', ['walk'])])],
                             'labels': None}))
    assert ticked(ui) == ['move - walk'] and file_labels(ui) is None
    click(ui, 'run')
    assert file_labels(ui) == LABELS


def test_importing_labels_with_an_open_file(ui, import_labels, segment, write_json, monkeypatch):
    source = write_json({'segments': [segment(annotations=[('me', 'd', ['move - walk'])])]})
    before = Path(source).read_text()
    ui.open_file(source)
    monkeypatch.setattr(ui, 'confirm_new_project', lambda: False)
    import_labels({'new': ['x']})
    assert list(ui.panel.groups) == ['move', 'other'] and ui.project.path == Path(source)
    monkeypatch.setattr(ui, 'confirm_new_project', lambda: True)
    import_labels({'new': ['x']})
    assert ui.c_seg is None and ui.project.path is None and ui.path_le.text() == ''
    assert ui.video_tabs.tabs.count() == 0 and ui.stats.c_count_lbl.text() == ''
    assert list(ui.panel.groups) == ['new'] and not ui.panel.isEnabled()
    assert ui.new_action.isEnabled() and not ui.restore_action.isEnabled()
    ui.next_seg()
    # The file is never modified
    assert Path(source).read_text() == before


@pytest.mark.parametrize('button, expected', [('Start a new project', True), ('Cancel', False)])
def test_confirm_new_project(ui, segment, write_json, monkeypatch, button, expected):
    ui.open_file(write_json({'segments': [segment()]}))

    def press():
        box = QtWidgets.QApplication.activeModalWidget()
        next(b for b in box.buttons() if b.text().replace('&', '') == button).click()
    QTimer.singleShot(100, press)
    assert ui.confirm_new_project() is expected


def test_importing_invalid_labels(ui, import_labels, errors):
    import_labels({'a': ['x', 'x']})
    assert len(errors) == 1 and 'twice' in str(errors[0][1])
    assert ui.project.categories == [] and ui.no_labels.isVisible()


def test_different_numbers_of_frames(ui, import_labels, tmp_path, monkeypatch, errors):
    folder = tmp_path / 'snippets'
    folder.mkdir()
    for camera in range(2):
        make_video(folder / f'a_{camera}.avi', camera, n_frames=5 + camera)
    import_labels()
    Box = QtWidgets.QMessageBox
    shown = []
    for answer in [Box.No, Box.Yes]:
        monkeypatch.setattr(Box, 'warning', lambda *args, a=answer: shown.append(args[2]) or a)
        choose_folder(ui, monkeypatch, folder, tmp_path / 'new.json')
        assert (tmp_path / 'new.json').exists() == (answer == Box.Yes)
    assert 'a_: 5 for 0, 6 for 1' in shown[0] and errors == []
    assert 'WARNING: The videos of these snippets' in ui.console.toPlainText()


def test_same_label_in_two_categories(ui, segment, write_json, monkeypatch):
    ui.open_file(write_json({'segments': [segment()]}))
    edit(ui, monkeypatch, 'other', '', 'walk')
    ui.panel.groups['other'].buttons['walk'].click()
    assert saved(ui) == [('me', ['other - walk'])] and ticked(ui) == ['other - walk']
    ui.panel.groups['move'].buttons['walk'].click()
    assert saved(ui) == [('me', ['other - walk', 'move - walk'])]
    edit(ui, monkeypatch, 'other', 'walk', 'stroll')
    assert saved(ui) == [('me', ['other - stroll', 'move - walk'])]
    ui.panel.groups['other'].buttons['stroll'].click()
    assert saved(ui) == [('me', ['move - walk'])]


def test_annotations_of_previous_versions(ui, segment, write_json):
    old = [('me', 'd1', ['walk', 'unknown']), ('you', 'd1', ['groom'])]
    ui.open_file(write_json({'segments': [segment('a', old), segment('b', old)]}))
    # Displayed, without any modification
    assert ticked(ui) == ['move - walk']
    assert annotations(ui) == old and crud.list_versions(ui.project.path) == []
    # The whole file is completed when it is saved
    click(ui, 'walk')
    assert saved(ui) == [('me', ['unknown']), ('you', ['other - groom'])]
    assert saved(ui, 1) == [('me', ['move - walk', 'unknown']), ('you', ['other - groom'])]


def test_previous_annotations_before_a_label_becomes_ambiguous(ui, segment, write_json,
                                                               monkeypatch):
    ui.open_file(write_json({'segments': [segment(annotations=[('me', 'd1', ['walk'])])]}))
    edit(ui, monkeypatch, 'other', '', 'walk')
    assert saved(ui) == [('me', ['move - walk'])]


def test_renaming_a_category(ui, segment, write_json):
    # Including annotations of previous versions, and the ones of other segments
    ui.open_file(write_json({'segments': [
        segment('a', [('me', 'd1', ['walk'])]), segment('b', [('you', 'd1', ['move - run'])])]}))
    ui.next_seg()
    ui.label_editor.rename_category.emit('move', 'Locomotion')
    assert ticked(ui) == ['Locomotion - walk']
    assert saved(ui) == [('me', ['Locomotion - walk'])]
    assert saved(ui, 1) == [('you', ['Locomotion - run'])]
    assert list(file_labels(ui)) == ['Locomotion', 'other']


def test_menu(ui, qtbot, segment, write_json, monkeypatch):
    # QAction.menu() deletes the menu afterwards in old versions of PySide
    all_menus = ui.menu_bar.findChildren(QtWidgets.QMenu)
    menus = {menu.title().replace('&', ''): [a.text().replace('&', '') for a in menu.actions()
                                             if not a.isSeparator()] for menu in all_menus}
    assert menus == {
        'File': ['Import labels from a document...',
                 'New annotation file (define the labels first)', 'Open an annotation file...',
                 'Recent annotation files...',
                 'Export annotations...', 'Export counts...', 'Quit'],
        'Recent annotation files...': [],
        'Edit': ['Edit labels', 'Keyboard shortcuts...'],
        'View': ['Progress bar'],
        'Tools': ['Filter snippets by labels...', 'Update from a snippets folder...',
                  'Read information from the names...', 'Restore a previous version...'],
        'Help': ['INSpECT help', 'About INSpECT']}
    actions = [a for menu in all_menus for a in menu.actions() if not a.isSeparator()]
    shortcuts = [a.shortcut().toString() for a in actions if not a.shortcut().isEmpty()]
    assert len(actions) == 16 and len(set(shortcuts)) == len(shortcuts) == 14
    source = write_json({'segments': [segment('a')]})
    monkeypatch.setattr(QtWidgets.QFileDialog, 'getOpenFileName', lambda *args: (source, ''))
    ui.activateWindow()
    qtbot.waitUntil(ui.isActiveWindow)
    qtbot.keyClick(ui, Qt.Key_O, Qt.ControlModifier)  # While the menu is closed
    assert ui.c_seg.uid == 'a' and ui.new_action.text() == '&New annotation file...'
    opened = []
    monkeypatch.setattr(QDesktopServices, 'openUrl', opened.append)
    ui.help_action.trigger()
    assert len(opened) == 1
    ui.setAttribute(Qt.WA_DeleteOnClose, False)  # Done by qtbot
    ui.quit_action.trigger()
    assert not ui.isVisible()


def choose_folder(ui, monkeypatch, folder, save_as, guess=0, proposed=None, shown=None):
    def get_save_name(parent, title, path, *args):
        if proposed is not None:
            proposed.append(path)
        return str(save_as), ''

    def fake_exec(dialog):
        "guess: index of the choice (the last one is a single camera), or table"
        if isinstance(guess, str):
            dialog.choice_cb.setCurrentIndex(len(dialog.readings))
            dialog.name_table.set_text(guess)
        else:
            dialog.choice_cb.setCurrentIndex(guess % len(dialog.readings))
        if shown is not None:
            shown.append((dialog.message_lbl.text(), dialog.ok_btn.isEnabled(), [
                [item.text() if (item := dialog.preview.item(row, column)) else '' for column in
                 range(dialog.preview.columnCount())] for row in range(dialog.preview.rowCount())]))
        return dialog.ok_btn.isEnabled()
    monkeypatch.setattr(SnippetsDialog, 'exec', fake_exec)
    monkeypatch.setattr(QtWidgets.QFileDialog, 'getExistingDirectory', lambda *args: str(folder))
    monkeypatch.setattr(QtWidgets.QFileDialog, 'getSaveFileName', get_save_name)
    (ui.new_action if save_as is not None else ui.update_action).trigger()


def test_new_annotation_file(ui, import_labels, tmp_path, monkeypatch, errors):
    import_labels()
    folder = tmp_path / 'snippets'
    folder.mkdir()
    choose_folder(ui, monkeypatch, folder, tmp_path / 'new.json')
    assert len(errors) == 1 and 'there are no videos' in str(errors[0][1])
    name = '20211213_AM-RF012-00-0275967-0276543-cam_{}.avi'
    for camera, cam_id in enumerate(['1', 'imu']):
        make_video(folder / name.format(cam_id), camera)
    choose_folder(ui, monkeypatch, folder, '')  # Cancelled
    assert ui.c_seg is None
    choose_folder(ui, monkeypatch, folder, tmp_path / 'new')
    assert ui.project.path == tmp_path / 'new.json' and ui.video_reader.playing
    assert ui.video_tabs.tabs.count() == 3
    # The names are not read until the user describes them
    assert (ui.c_seg.subject, ui.c_seg.date, ui.c_seg.session) == ('', '', '')
    assert 'Read information from the names' in ui.console.toPlainText()
    click(ui, 'walk')
    # Replacing the file: the annotations are in the history
    choose_folder(ui, monkeypatch, folder, tmp_path / 'new.json')
    assert ui.c_seg.annotations == [] and len(errors) == 1
    assert 'move - walk' in crud.list_versions(ui.project.path)[-1].read_text()
    # Another reading of the names
    choose_folder(ui, monkeypatch, folder, tmp_path / 'other.json', guess=-1)
    assert len(ui.project.vb.segments) == 2 and ui.video_tabs.tabs.count() == 1


def test_update_from_a_folder(ui, import_labels, tmp_path, monkeypatch, errors):
    import_labels()
    folder = tmp_path / 'snippets'
    folder.mkdir()
    for camera in range(2):
        make_video(folder / f'a-cam_{camera}.avi', camera)
    assert not ui.update_action.isEnabled()
    choose_folder(ui, monkeypatch, folder, tmp_path / 'new.json')
    click(ui, 'walk')
    choose_folder(ui, monkeypatch, folder, None)
    assert len(crud.list_versions(ui.project.path)) == 1  # Nothing new
    text = ui.console.toPlainText()
    assert text.count('Number of cameras guessed from the names: 2') == 2  # Once per function
    assert 'New snippets: 0' in text
    for snippet in 'bc':
        for camera in range(2):
            make_video(folder / f'{snippet}-cam_{camera}.avi', camera)
    choose_folder(ui, monkeypatch, folder, None)
    assert len(crud.list_versions(ui.project.path)) == 2
    assert ui.c_seg.uid == 'a-cam_' and ticked(ui) == ['move - walk']
    assert ui.stats.c_count_lbl.text() == '1 / 3'
    ui.next_seg()
    assert ui.c_seg.uid == 'b-cam_'
    click(ui, 'run')
    content = json.loads(ui.project.path.read_text())['segments']
    assert [(s['uid'], len(s['annotations'])) for s in content] == [
        ('a-cam_', 1), ('b-cam_', 1), ('c-cam_', 0)]
    assert errors == []


def test_update_while_the_file_can_not_be_saved(ui, import_labels, tmp_path, monkeypatch):
    "The window with the error makes the field of the user name lose the focus"
    import_labels()
    folder = tmp_path / 'snippets'
    folder.mkdir()
    make_video(folder / 'a.avi', 0)
    make_video(folder / 'b.avi', 0)
    choose_folder(ui, monkeypatch, folder, tmp_path / 'new.json', guess=-1)
    make_video(folder / 'c.avi', 0)
    ui.user_cb.setEditText('someone else')

    def fail(*args):
        raise OSError('Disk full')
    monkeypatch.setattr(crud, 'save_json', fail)
    monkeypatch.setattr(QtWidgets.QMessageBox, 'critical', lambda *args: ui.user_entered())
    choose_folder(ui, monkeypatch, folder, None, guess=-1)
    assert sorted(seg.uid for seg in ui.project.order.segments) == ['a', 'b', 'c']


def test_filter_while_the_file_can_not_be_saved(ui, segment, write_json, monkeypatch):
    "The current snippet does not match: what happens during the window with the error?"
    walk = [('me', 'd', ['move - walk'])]
    ui.open_file(write_json({'segments': [segment('a', walk), segment('b'), segment('c')]}))
    ui.seg_ix = [seg.uid for seg in ui.project.order.segments].index('c')
    displayed = []

    def fail(*args):
        raise OSError('Disk full')
    monkeypatch.setattr(crud, 'save_json', fail)
    monkeypatch.setattr(QtWidgets.QMessageBox, 'critical',
                        lambda *args: displayed.append((ui.c_seg.uid, ui._seen_timer.isActive())))
    ui.project.unsaved = True
    ui.apply_filter(LabelFilter(all_of=('move - walk',)))
    assert displayed == [('a', False)]
    assert ui.c_seg.uid == 'a' and ui.stats.c_viewing_lbl.text() == 'a'


def test_restore(ui, segment, write_json, monkeypatch, errors):
    proposed = []

    def get_item(parent, title, text, choices, *args):
        proposed.append(choices)
        return choices[0], True
    monkeypatch.setattr(QtWidgets.QInputDialog, 'getItem', get_item)
    assert not ui.restore_action.isEnabled()
    ui.open_file(write_json({'segments': [segment('a', [('me', 'd', ['move - walk'])]),
                                          segment('b')]}))
    ui.next_seg()
    source = ui.project.path
    ui.restore_action.trigger()
    assert proposed == [] and 'has no previous version' in ui.console.toPlainText()
    click(ui, 'walk')
    click(ui, 'run')
    ui.restore_action.trigger()
    assert ui.project.path == source and ticked(ui) == ['move - walk']
    assert saved(ui) == [('me', ['move - walk'])]
    assert len(proposed[0]) == 1 and proposed[0][0].endswith(': 1 / 2 snippets seen')
    ui.restore_action.trigger()  # Cancel
    assert ticked(ui) == ['move - run'] and len(proposed[1]) == 2
    click(ui, 'groom')
    assert ticked(ui) == ['move - run', 'other - groom']
    assert errors == []


def test_annotations_are_not_a_filter(ui, segment, write_json):
    ui.open_file(write_json({'segments': [segment('a')]}))
    click(ui, 'walk')
    ui.open_file(write_json({'segments': [segment('b', [('me', 'd', ['move - walk'])]),
                                          segment('c')]}, 'other.json'))
    assert ui.c_seg.uid == 'c'


def test_folder_with_a_single_camera(ui, import_labels, tmp_path, monkeypatch, errors):
    import_labels()
    folder = tmp_path / 'snippets'
    folder.mkdir()
    for name in ['ab', 'cd_e', 'kk']:
        make_video(folder / f'{name}.avi', 0, n_frames=2)
    # No common pattern: the user has to choose
    monkeypatch.setattr(SnippetsDialog, 'exec', lambda dialog: (
        dialog.uses_table() and dialog.ok_btn.isEnabled()))
    monkeypatch.setattr(QtWidgets.QFileDialog, 'getExistingDirectory', lambda *args: str(folder))
    ui.new_action.trigger()
    assert ui.c_seg is None and 'do not have a common pattern' in ui.console.toPlainText()
    choose_folder(ui, monkeypatch, folder, tmp_path / 'a.json')
    assert len(ui.project.vb.segments) == 3 and errors == []


def test_folder_with_a_missing_video(ui, import_labels, tmp_path, monkeypatch, errors):
    import_labels()
    folder = tmp_path / 'snippets'
    folder.mkdir()
    for snippet, cameras in [('a', '123'), ('b', '123'), ('c', '13')]:
        for camera in cameras:
            make_video(folder / f'{snippet}_{camera}.avi', 0, n_frames=2)
    shown = []
    choose_folder(ui, monkeypatch, folder, tmp_path / 'a.json', shown=shown)
    message, enabled, rows = shown[0]
    assert not enabled and '1 missing video' in message and ui.c_seg is None
    assert rows[0] == ['c_', 'found', 'MISSING', 'found']
    assert rows[1:] == [[uid, 'found', 'found', 'found'] for uid in ('a_', 'b_')]


def test_table_with_the_camera(ui, import_labels, tmp_path, monkeypatch, errors):
    "The camera is in the middle of the names, which can not be guessed"
    import_labels()
    folder = tmp_path / 'snippets'
    folder.mkdir()

    def add(subject, trial):
        for camera in (1, 2):
            make_video(folder / f'{subject}_cam{camera}_trial{trial}.avi', 0, n_frames=2)
    for subject, trial in [('m1', 1), ('m1', 2), ('m2', 1), ('m2', 2)]:
        add(subject, trial)
    shown = []
    # Problems in the table
    for text, error in [('string XX_YY\ncamera Y', 'is not in'),
                        ('string mA_camB_x\ncamera B', '8 of the 8 videos'),
                        ('string mA_x\nsubject A', '0 of the 8 names')]:
        choose_folder(ui, monkeypatch, folder, tmp_path / 'a.json', guess=text, shown=shown)
        message, enabled, _ = shown.pop()
        assert not enabled and error in message and ui.c_seg is None
    table = 'string\tAA_camC_trialT\ncamera\tC\nsubject\tAA\ntrial\tT'
    choose_folder(ui, monkeypatch, folder, tmp_path / 'a.json', guess=table, shown=shown)
    message, enabled, rows = shown.pop()
    assert enabled and message == '4 snippets, 2 cameras: 1, 2'
    assert rows[0] == ['m1_cam_trial1', 'found', 'found', 'm1', '1']
    segments = json.loads((tmp_path / 'a.json').read_text())['segments']
    assert [(seg['uid'], seg['subject'], seg['trial']) for seg in segments] == [
        (f'{m}_cam_trial{t}', m, str(t)) for m in ('m1', 'm2') for t in (1, 2)]
    assert 'camera' not in segments[0] and len(segments[0]['files']) == 2
    tabs = ui.video_tabs.tabs
    assert [tabs.tabText(ix) for ix in range(tabs.count())] == ['1', '2', 'All cameras']
    assert ui.names_text() == table
    # The same table is used first for the update
    add('m3', 1)
    monkeypatch.setattr(SnippetsDialog, 'exec', lambda dialog: (
        dialog.uses_table() and dialog.name_table.text() == table and dialog.ok_btn.isEnabled()))
    ui.update_action.trigger()
    assert [(seg.uid, seg.subject) for seg in ui.project.vb.segments[4:]] == [
        ('m3_cam_trial1', 'm3')]
    # With another table, all the snippets are read again. The snippets are the same
    choose_folder(ui, monkeypatch, folder, None, guess='string A+_*C_\ncamera C\nmouse A')
    assert [seg.__pydantic_extra__ for seg in ui.project.vb.segments] == [
        {'mouse': m} for m in ('m1', 'm1', 'm2', 'm2', 'm3')]
    # The names of the tabs are updated without losing the images
    ui.apply_names(NamePattern.from_text('string *_D+_trialT\ncamera D\ntrial T'))
    assert [tabs.tabText(ix) for ix in range(tabs.count())] == ['cam1', 'cam2', 'All cameras']
    assert ui.project.vb.segments[4].uid == 'm3_cam_trial1' and errors == []


def test_console_colors(ui):
    def color(line):
        block = ui.console.document().findBlockByLineNumber(line)
        fragments = [f.fragment().charFormat().foreground().color().name() for f in block]
        assert len(set(fragments)) == 1
        return fragments[0]
    normal = ui.console.palette().text().color().name()
    log.info('a')
    log.warning('b\nc')
    # Even if the user clicks somewhere else
    ui.console.moveCursor(QTextCursor.Start)
    log.info('d')
    log.error('e')
    ui.console.moveCursor(QTextCursor.Start)
    log.warning('f')
    assert [color(line) for line in range(6)] == [
        normal, '#d35400', '#d35400', normal, '#c62828', '#d35400']


def test_console(ui, qtbot, tmp_path, errors):
    assert ui.console.isReadOnly()
    log.info('first\nsecond')
    log.warning('third')
    ui.open_file(str(tmp_path / 'missing.json'))
    lines = ui.console.toPlainText().splitlines()
    assert lines[0][8:] == '  first' and lines[1] == ' ' * 10 + 'second'
    assert lines[2][8:] == '  WARNING: third'
    assert lines[3][8:] == '  ERROR: Can not open this file' and len(errors) == 1
    # Not used anymore once closed
    n_handlers = len(log.handlers)
    ui.setAttribute(Qt.WA_DeleteOnClose, False)
    ui.close()
    assert len(log.handlers) == n_handlers - 1


def test_no_warning_if_all_the_videos_are_found(ui, segment, write_json, warnings):
    ui.open_file(write_json({'segments': [segment('a')]}))
    assert warnings == []


def test_layout(ui, qtbot, segment, write_json):
    ui.open_file(write_json({'segments': [segment('a')]}))
    qtbot.wait(50)

    def right(widget):
        return widget.mapTo(ui, widget.rect().topRight()).x()
    tabs = ui.video_tabs.tabs
    assert right(ui.user_cb) == right(tabs)
    assert abs(right(ui.user_cb) - right(tabs.currentWidget().display)) <= 3
    # The limit between the videos and the controls can be moved
    height = tabs.height()
    top, bottom = ui.left_splitter.sizes()
    ui.left_splitter.setSizes([top - 100, bottom + 100])
    qtbot.wait(50)
    assert tabs.height() == height - 100


def use_shortcuts(ui, monkeypatch, qtbot, keys, save=True):
    """
    Click on labels and press a key (or a key with modifiers) for each of them.
    Return the messages of the dialog.
    """
    messages = []

    def fill(dialog):
        dialog.show()
        for full_label, key in keys:
            dialog.labels[full_label].click()
            key, modifiers = key if isinstance(key, tuple) else (key, Qt.NoModifier)
            qtbot.keyClick(dialog, key, modifiers)
            messages.append(dialog.message_lbl.text())
        dialog.hide()
        return save
    monkeypatch.setattr(ShortcutDialog, 'exec', fill)
    ui.shortcuts_action.trigger()
    return messages


def file_shortcuts(ui, user='me'):
    return json.loads(ui.project.path.read_text())['shortcuts'][user]


def label_text(ui, category, label):
    return ui.panel.groups[category].buttons[label].text()


def test_shortcuts(ui, qtbot, segment, write_json, monkeypatch):
    walk, run, groom = 'move - walk', 'move - run', 'other - groom'
    assert not ui.shortcuts_action.isEnabled()
    ui.open_file(write_json({'segments': [segment('a'), segment('b')]}))
    ui.activateWindow()
    qtbot.waitUntil(ui.isActiveWindow)
    use_shortcuts(ui, monkeypatch, qtbot, [(walk, Qt.Key_W)], save=False)
    assert label_text(ui, 'move', 'walk') == 'walk' and crud.list_versions(ui.project.path) == []
    use_shortcuts(ui, monkeypatch, qtbot, [
        (walk, Qt.Key_W), (run, (Qt.Key_W, Qt.ShiftModifier)), (groom, Qt.Key_5)])
    assert file_shortcuts(ui) == {walk: 'W', run: 'Shift+W', groom: '5'}
    assert label_text(ui, 'move', 'run') == 'run  [Shift+W]'

    # Wherever the focus is, including in the texts that can not be edited
    for widget in [ui.video_tabs.tabs.tabBar(), ui.console, ui.path_le,
                   ui.panel.groups['move'].buttons['walk']]:
        widget.setFocus()
        qtbot.keyClick(widget, Qt.Key_W)
        assert ticked(ui) == [walk]
        qtbot.keyClick(widget, Qt.Key_W)
        assert ticked(ui) == []
    tabs = ui.video_tabs.tabs.tabBar()
    qtbot.keyClick(tabs, Qt.Key_W, Qt.ShiftModifier)
    qtbot.keyClick(tabs, Qt.Key_5)
    assert saved(ui) == [('me', [run, groom])]
    qtbot.keyClick(tabs, Qt.Key_Right)
    assert ui.c_seg.uid == 'b' and ticked(ui) == []

    # The name of the user can still be typed
    ui.user_cb.setFocus()
    ui.user_cb.clearEditText()
    qtbot.keyClicks(ui.user_cb.lineEdit(), 'w5')
    assert ui.user_cb.currentText() == 'w5' and ticked(ui) == []
    qtbot.keyClick(ui.user_cb.lineEdit(), Qt.Key_Return)
    assert tabs.hasFocus()
    qtbot.keyClick(tabs, Qt.Key_W)
    assert ticked(ui) == []  # The shortcuts are the ones of the other user
    use_shortcuts(ui, monkeypatch, qtbot, [(walk, Qt.Key_W)])
    qtbot.keyClick(tabs, Qt.Key_W)
    assert saved(ui, 1) == [('w5', [walk])]
    # Without a user
    ui.user_cb.setEditText('')
    qtbot.keyClick(tabs, Qt.Key_W)
    assert saved(ui, 1) == [('w5', [walk])]


def test_shortcuts_follow_the_labels(ui, qtbot, segment, write_json, monkeypatch):
    shortcuts = {'move - walk': 'W', 'move - run': 'R', 'other - groom': 'G'}
    source = write_json({'segments': [segment('a')], 'shortcuts': {'me': shortcuts}})
    ui.open_file(source)
    ui.activateWindow()
    qtbot.waitUntil(ui.isActiveWindow)
    edit(ui, monkeypatch, 'move', 'walk', 'stroll')
    ui.label_editor.rename_category.emit('move', 'Locomotion')
    use_editor(ui, monkeypatch, 'other', 'groom')[0].delete()
    ui.label_editor.done_btn.click()
    assert file_shortcuts(ui) == {'Locomotion - stroll': 'W', 'Locomotion - run': 'R'}
    qtbot.keyClick(ui.video_tabs.tabs.tabBar(), Qt.Key_W)
    assert ticked(ui) == ['Locomotion - stroll']
    # Each file has its own shortcuts
    ui.open_file(write_json({'segments': [segment('b')]}, 'other.json'))
    qtbot.keyClick(ui.video_tabs.tabs.tabBar(), Qt.Key_W)
    assert ticked(ui) == [] and label_text(ui, 'move', 'walk') == 'walk'


def test_invalid_shortcuts_in_a_file(ui, qtbot, segment, write_json):
    "Modified by hand: unknown label, same key twice, key of another function"
    ui.open_file(write_json({'segments': [segment('a')], 'shortcuts': {'me': {
        'unknown': 'U', 'move - walk': 'W', 'move - run': 'W', 'other - groom': 'Right'}}}))
    assert [label_text(ui, *names) for names in [
        ('move', 'walk'), ('move', 'run'), ('other', 'groom')]] == ['walk  [W]', 'run', 'groom']


def test_shortcut_dialog(ui, qtbot, segment, write_json, monkeypatch):
    walk, run, groom = 'move - walk', 'move - run', 'other - groom'
    ui.open_file(write_json({'segments': [segment('a')], 'shortcuts': {'me': {walk: 'W'}}}))
    # Keys that can not be used
    messages = use_shortcuts(ui, monkeypatch, qtbot, [
        (run, Qt.Key_Right), (run, Qt.Key_F1), (run, Qt.Key_PageDown), (run, Qt.Key_Space),
        (run, (Qt.Key_A, Qt.ControlModifier)), (run, Qt.Key_Shift)])
    assert all('already used by INSpECT' in m for m in messages[:4])
    assert 'Press a key alone' in messages[4] and messages[5].endswith('press a key')
    # Another label has the key
    Box = QtWidgets.QMessageBox
    asked = []
    for answer, expected in [(Box.No, {walk: 'W'}), (Box.Yes, {run: 'W'})]:
        monkeypatch.setattr(Box, 'warning', lambda *args, a=answer: asked.append(args[2]) or a)
        use_shortcuts(ui, monkeypatch, qtbot, [(run, Qt.Key_W)])
        assert ui.project.vb.shortcuts == {'me': expected}
    assert f'"W" is already the shortcut of "{walk}"' in asked[0]
    # No question for the label itself, or if the key is free
    use_shortcuts(ui, monkeypatch, qtbot, [(run, Qt.Key_W), (run, Qt.Key_R), (walk, Qt.Key_W),
                                           (groom, Qt.Key_G), (groom, Qt.Key_Delete)])
    assert len(asked) == 2 and file_shortcuts(ui) == {run: 'R', walk: 'W'}

    dialog = ShortcutDialog(ui.project.categories, {walk: 'W', groom: 'G'})
    qtbot.addWidget(dialog)
    assert dialog.labels[walk].text() == '[W]  walk' and not dialog.remove_btn.isEnabled()
    dialog.labels[walk].click()
    dialog.remove_btn.click()
    assert dialog.shortcuts == {groom: 'G'} and not dialog.remove_btn.isEnabled()
    dialog.remove_all_btn.click()
    assert dialog.shortcuts == {} and not dialog.remove_all_btn.isEnabled()


def test_shortcuts_depend_on_the_user(ui, qtbot, segment, write_json, monkeypatch, errors):
    walk, run = 'move - walk', 'move - run'
    ui.open_file(write_json({'segments': [segment('a')], 'shortcuts': {'You': {walk: 'W'}}}))
    use_shortcuts(ui, monkeypatch, qtbot, [(run, Qt.Key_W)])
    assert label_text(ui, 'move', 'walk') == 'walk'
    assert label_text(ui, 'move', 'run') == 'run  [W]'
    ui.user_cb.setEditText('YOU')
    assert label_text(ui, 'move', 'walk') == 'walk  [W]'
    assert label_text(ui, 'move', 'run') == 'run'
    # Labels are renamed for all the users
    ui.label_editor.rename_category.emit('move', 'new')
    assert file_shortcuts(ui) == {'new - run': 'W'}
    assert file_shortcuts(ui, 'you') == {'new - walk': 'W'}
    use_shortcuts(ui, monkeypatch, qtbot, [('new - walk', Qt.Key_Delete)])
    assert json.loads(ui.project.path.read_text())['shortcuts'] == {'me': {'new - run': 'W'}}
    ui.user_cb.setEditText('')
    ui.shortcuts_action.trigger()
    assert len(errors) == 1 and errors[0][0] == 'No user name'


def users(ui):
    return [ui.user_cb.itemText(ix) for ix in range(ui.user_cb.count())]


def test_list_of_users(ui, qtbot, segment, write_json):
    assert users(ui) == []
    source = write_json({'segments': [
        segment('a', [('Zoe', 'd', ['move - walk']), ('marie', 'd', ['move - run'])]),
        segment('b', [('ZOE', 'd', ['move - run'])])], 'shortcuts': {'bob': {'move - run': 'R'}}})
    ui.open_file(source)
    # The current user does not change
    assert users(ui) == ['bob', 'marie', 'zoe'] and ui.user == 'me' and ticked(ui) == []
    ui.user_cb.setCurrentIndex(2)
    ui.user_cb.activated.emit(2)
    assert ui.user == 'zoe' and ui.video_tabs.tabs.tabBar().hasFocus() == ui.isActiveWindow()
    # New name, not completed with an existing one
    line = ui.user_cb.lineEdit()
    line.selectAll()
    qtbot.keyClicks(line, 'Mari')
    assert ui.user_cb.currentText() == 'Mari' and ui.user == 'mari'
    qtbot.keyClick(line, Qt.Key_Return)
    assert ui.user_cb.currentText() == 'mari' and users(ui) == ['bob', 'marie', 'zoe']
    click(ui, 'groom')
    assert users(ui) == ['bob', 'mari', 'marie', 'zoe'] and ui.user == 'mari'
    click(ui, 'groom')  # This user has still seen the snippet
    assert users(ui) == ['bob', 'mari', 'marie', 'zoe'] and ui.user == 'mari'
    ui.close_file()
    assert users(ui) == [] and ui.user == 'mari'


def test_the_user_is_empty_at_launch(qtbot, segment, write_json, monkeypatch, errors):
    monkeypatch.setattr(crud.np.random, 'permutation', lambda x: crud.np.asarray(x))
    ui = UI()
    qtbot.addWidget(ui, before_close_func=lambda w: setattr(w.project, 'unsaved', False))

    def highlighted():
        return ui.user_cb.lineEdit().styleSheet() != ''
    assert ui.user == '' and highlighted()
    source = write_json({'segments': [segment('a', [('marie', 'd', ['move - walk'])]),
                                      segment('b', [('zoe', 'd', ['move - run'])])]})
    ui.open_file(source)
    # The snippets can be viewed, but not annotated
    assert ui.video_reader.playing and not ui.panel.isEnabled()
    assert 'Choose or enter your user name' in ui.console.toPlainText()
    for n, action in enumerate([ui.filter_action, ui.shortcuts_action], start=1):
        action.trigger()
        assert len(errors) == n and errors[-1][0] == 'No user name'
    ui.user_cb.setCurrentIndex(0)
    assert ui.panel.isEnabled() and ticked(ui) == ['move - walk'] and not highlighted()


def test_single_user(ui, segment, write_json):
    def make_file(name, *users):
        segments = [segment(user, [(user, 'd', ['move - walk'])]) for user in users]
        return write_json({'segments': segments or [segment('x')]}, name)
    marie, zoe = make_file('marie.json', 'marie'), make_file('zoe.json', 'zoe')
    both, nobody = make_file('both.json', 'marie', 'zoe'), make_file('nobody.json')
    # The name entered by the user is kept
    ui.open_file(marie)
    assert ui.user == 'me' and 'the only one' not in ui.console.toPlainText()
    ui.user_cb.setEditText('')
    ui.open_file(marie)
    assert ui.user == 'marie' and ticked(ui) == ['move - walk'] and ui.panel.isEnabled()
    assert 'WARNING: Current user: marie, the only one in this file' in ui.console.toPlainText()
    # A name that INSpECT chose is not used for someone else
    ui.open_file(zoe)
    assert ui.user == 'zoe'
    ui.open_file(both)
    assert ui.user == ''
    ui.open_file(marie)
    ui.open_file(nobody)
    assert ui.user == ''
    ui.open_file(marie)
    ui.close_file()
    assert ui.user == ''
    # Confirmed by choosing it in the list
    ui.open_file(marie)
    ui.user_cb.activated.emit(0)
    ui.open_file(both)
    assert ui.user == 'marie'


def test_opening_the_same_file_keeps_the_single_user(ui, segment, write_json):
    path = write_json({'segments': [segment('a')], 'shortcuts': {'marie': {'move - walk': 'W'}}})
    ui.user_cb.setEditText('')
    ui.open_file(path)
    assert ui.user == 'marie'
    ui.project.vb.set_user_shortcuts('marie', {})
    ui.project.unsaved = True
    ui.save_annotations()
    ui.open_file(path)  # There is no user in the file anymore
    assert ui.user == 'marie'


def test_removed_camera_tab(ui, segment, write_json, videos):
    ui.open_file(write_json({'segments': [segment('a'), segment('b', files=videos[:2])]}))
    ui.video_tabs.tabs.setCurrentIndex(2)
    ui.next_seg()
    assert not ui.video_tabs.shows_all() and ui.video_tabs.tabs.currentIndex() == 1
    assert ui.video_reader.camera == 1
    ui.video_tabs.tabs.setCurrentIndex(2)
    ui.prev_seg()
    assert ui.video_tabs.shows_all() and ui.video_reader.camera == ALL_CAMERAS


def test_corrupted_video_is_reported(ui, segment, write_json, videos, tmp_path):
    (tmp_path / 'corrupted.avi').write_bytes(b'not a video')
    ui.open_file(write_json({'segments': [segment('a', files=[videos[0], 'corrupted.avi'])]}))
    text = ui.console.toPlainText()
    assert 'WARNING: Can not read' in text and 'corrupted.avi' in text


@pytest.mark.parametrize('key, expected', [
    ('W', 'W'), ('Shift+W', 'Shift+W'), ('1', '1'), ('Shift+1', '1'), ('Shift+.', '.'),
    ('Shift++', '+'), ('Shift+É', 'Shift+É'), ('Shift+F5', 'Shift+F5')])
def test_simplify_key(key, expected):
    assert simplify_key(key) == expected


def test_digits_that_need_shift(qtbot, ui, segment, write_json):
    "On a French keyboard. Files can contain Shift+1, from the first version of the shortcuts"
    walk = 'move - walk'
    ui.open_file(write_json({'segments': [segment('a')], 'shortcuts': {'me': {walk: 'Shift+1'}}}))
    assert label_text(ui, 'move', 'walk') == 'walk  [1]'
    dialog = ShortcutDialog(ui.project.categories, {})
    qtbot.addWidget(dialog)
    dialog.select(walk)
    qtbot.keyClick(dialog, Qt.Key_1, Qt.ShiftModifier)
    assert dialog.shortcuts == {walk: '1'}


def test_unexpected_errors_are_displayed(ui, capsys):
    try:
        raise KeyError('oops')
    except KeyError as e:
        show_exception(type(e), e, e.__traceback__)
    assert "Unexpected problem: KeyError: 'oops'" in ui.console.toPlainText()
    assert 'Traceback' in capsys.readouterr().err
    assert 'in the terminal' in ui.console.toPlainText()


def test_unexpected_problem_without_terminal(ui, monkeypatch):
    "As in the packages on Windows"
    monkeypatch.setattr(sys, 'stderr', None)
    try:
        {}['oops']
    except KeyError as e:
        show_exception(type(e), e, e.__traceback__)
    text = ui.console.toPlainText()
    assert 'Traceback' in text and "{}['oops']" in text and 'in the terminal' not in text


def test_hidden_qt_message(monkeypatch, capfd, qapp):
    def fake_exec(*args):
        qWarning('This plugin supports grabbing the mouse only for popup windows')
        qWarning('Something else')
        return 0
    monkeypatch.setattr(QtWidgets.QApplication, 'exec', fake_exec)
    monkeypatch.setattr(sys, 'excepthook', sys.excepthook)  # Changed by main
    assert main([]) == 0
    written = capfd.readouterr().err
    assert 'Something else' in written and 'grabbing' not in written


def test_the_wheel_does_not_change_the_user(ui, segment, write_json):
    ui.open_file(write_json({'segments': [
        segment('a', [('a', 'd', ['x']), ('b', 'd', ['x'])])]}))
    ui.user_cb.setCurrentIndex(0)
    ui.user_cb.setFocus()
    event = QWheelEvent(QPointF(5, 5), ui.user_cb.mapToGlobal(QPointF(5, 5)), QPoint(0, -120),
                        QPoint(0, -120), Qt.NoButton, Qt.NoModifier, Qt.NoScrollPhase, False)
    QtWidgets.QApplication.sendEvent(ui.user_cb, event)
    assert ui.user == 'a'


def test_a_user_is_needed_to_create_a_file(ui, import_labels, tmp_path, monkeypatch, errors):
    import_labels()
    folder = tmp_path / 'snippets'
    folder.mkdir()
    make_video(folder / 'a_1.avi', 0, n_frames=2)
    ui.user_cb.setEditText('  ')
    choose_folder(ui, monkeypatch, folder, tmp_path / 'new.json')
    assert not (tmp_path / 'new.json').exists() and ui.c_seg is None
    assert len(errors) == 1 and 'Enter your user name first' in errors[0][1]
    ui.user_cb.setEditText('me')
    choose_folder(ui, monkeypatch, folder, tmp_path / 'new.json')
    assert (tmp_path / 'new.json').exists() and len(errors) == 1


@pytest.mark.parametrize('conflict', [True, False])
def test_saving_again_during_the_window_with_the_problem(ui, segment, write_json, monkeypatch,
                                                         tmp_path, conflict):
    "The snippet is marked as seen, which also saves the file, while the window is displayed"
    ui.open_file(write_json({'segments': [segment('a'), segment('b')]}))
    ui.next_seg()

    def fail(*args):
        raise OSError('Disk full')
    if conflict:
        content = json.loads(ui.project.path.read_text())
        ui.project.path.write_text(json.dumps({**content, 'notes': 'from someone else'}))
    else:
        monkeypatch.setattr(crud, 'save_json', fail)
    shown = []

    def show(*args):
        shown.append(args[1])
        if len(shown) < 4:
            ui.snippet_seen()
    monkeypatch.setattr(QtWidgets.QMessageBox, 'critical', show)
    ui.change_labels(lambda: crud.create_label(ui.project.categories, 'move', 'jump'), ('', ''))
    assert len(shown) == 1 and ui.c_seg.is_seen_by('me')
    assert len(list(tmp_path.glob('*.json'))) == 1 + conflict
