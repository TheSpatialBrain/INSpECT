import json
from pathlib import Path
import pytest
from PySide6 import QtWidgets
from PySide6.QtCore import Qt
from PySide6.QtGui import QDesktopServices, QImage
from conftest import N_FRAMES, make_video
from core import crud
from core.log import log
from gui.controls import VideoTab
from gui.ui import UI

LABELS = {'groups': [{'name': 'move', 'labels': ['walk', 'run']},
                     {'name': 'other', 'labels': ['groom']}]}


@pytest.fixture
def errors(monkeypatch):
    "Error messages shown to the user"
    shown = []
    monkeypatch.setattr(QtWidgets.QMessageBox, 'critical', lambda *args: shown.append(args[1:]))
    return shown


@pytest.fixture
def make_ui(qtbot, write_json, monkeypatch, errors):
    # Show the segments in the order of the file
    monkeypatch.setattr(crud.np.random, 'permutation', lambda x: crud.np.asarray(x))

    def _make(**kwargs):
        ui = UI(json_path=write_json(LABELS, 'labels.json'), **kwargs)
        qtbot.addWidget(ui, before_close_func=lambda w: setattr(w, '_unsaved', False))
        ui.user_le.setText('me')
        return ui
    return _make


@pytest.fixture
def ui(make_ui):
    return make_ui()


def click(ui, label):
    next(g.checkboxes[label] for g in ui.panel.groups.values() if label in g.checkboxes).click()


def ticked(ui):
    return ui.get_labels_ticked()


def annotations(ui, ix=0):
    return [(a.user, 'new' if a.date == ui._now else a.date, a.labels)
            for a in ui._vb.segments[ix].annotations]


def saved(ui, ix=0):
    content = json.loads(ui.c_path.read_text())
    return [(a['user'], a['labels']) for a in content['segments'][ix]['annotations']]


def edit(ui, monkeypatch, *values):
    monkeypatch.setattr(ui.label_add, 'edit_label', lambda categories: values)
    ui.edit_labels()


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
    assert ui.c_path == Path(source)
    versions = crud.list_versions(source)
    assert [v.read_text() for v in versions] == [before]
    assert crud.is_version(versions[0])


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
    assert crud.load_labels(ui.json_path)[0].labels == ['walk', 'run', 'jump']


def test_renaming_a_label(ui, segment, write_json, monkeypatch):
    ui.open_file(write_json({'segments': [segment(annotations=[('me', 'd1', ['walk'])])]}))
    edit(ui, monkeypatch, 'move', 'walk', 'stroll')
    assert ticked(ui) == ['move - stroll']
    assert saved(ui) == [('me', ['move - stroll'])]


def test_invalid_label(ui, monkeypatch, errors):
    edit(ui, monkeypatch, 'move', '', '')
    assert len(errors) == 1
    assert crud.load_labels(ui.json_path)[0].labels == ['walk', 'run']


def test_label_dialog_is_reset(ui, monkeypatch):
    monkeypatch.setattr(ui.label_add, 'exec', lambda: ui.label_add.label_le.setText('x'))
    for _ in range(2):
        ui.label_add.edit_label(ui.categories)
        assert ui.label_add.cat_cb.count() == 2
    assert ui.label_add.labels_cb.count() == 3  # Empty, walk, run


def test_changing_user(ui, segment, write_json):
    ui.open_file(write_json({'segments': [segment(annotations=[('me', 'd1', ['walk'])])]}))
    ui.user_le.setText('you')
    assert ticked(ui) == []
    click(ui, 'run')
    assert annotations(ui) == [('me', 'd1', ['move - walk']), ('you', 'new', ['move - run'])]
    ui.user_le.setText('')
    assert not ui.panel.isEnabled()
    ui.user_le.setText('me')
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
    assert ui.c_path.name == f'base_{ui._now}.json' and len(errors) == 1
    assert ui.path_picker.path_le.text() == str(ui.c_path)
    click(ui, 'groom')
    assert saved(ui) == [('me', ['move - walk', 'move - run', 'other - groom'])]
    assert len(errors) == 1


def test_history_can_not_be_modified(ui, segment, write_json, errors):
    ui.open_file(write_json({'segments': [segment()]}, '.base_2026_12_24-11_00_00.json'))
    assert len(errors) == 1 and ui.c_seg is None


def test_failed_save(ui, segment, write_json, monkeypatch, errors):
    ui.open_file(write_json({'segments': [segment('a'), segment('b')]}))
    save = crud.save_json

    def fail(*args):
        raise OSError('Disk full')
    monkeypatch.setattr(crud, 'save_json', fail)
    click(ui, 'walk')
    assert len(errors) == 1
    # Can not leave without confirming
    monkeypatch.setattr(ui, 'confirm_close', lambda: False)
    assert not ui.close()
    ui.open_file(write_json({'segments': [segment('c')]}, 'other.json'))
    assert ui.c_seg.uid == 'a'
    # Saved as soon as it is possible again
    monkeypatch.setattr(crud, 'save_json', save)
    ui.next_seg()
    assert saved(ui) == [('me', ['move - walk'])]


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


def test_filter_and_counts(ui, segment, write_json):
    click(ui, 'groom')
    ui.open_file(write_json({'segments': [
        segment('a'), segment('b', [('me', 'd', ['walk'])]),
        segment('c', [('me', 'd', ['groom'])])]}))
    assert ui.c_seg.uid == 'c'
    assert ui.stats.c_filter_lbl.text() == 'Shown first: 1 with other - groom'
    assert ui.stats.c_count_lbl.text() == '2 / 3'
    click(ui, 'groom')
    assert ui.stats.c_count_lbl.text() == '1 / 3'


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
    assert [tabs.tabText(ix) for ix in range(tabs.count())] == ['0', '1', '2']
    tabs.setCurrentIndex(1)
    ui.video_tabs.next_tab()  # From the tab which is displayed
    assert tabs.currentIndex() == ui.video_reader.camera == 2
    ui.next_seg()
    assert tabs.count() == 1 and ui.video_reader.camera == 0
    assert tabs.tabText(0) == 'Camera 1'  # No other video to compare with
    ui.prev_seg()
    assert tabs.count() == 3


def test_missing_video(ui, segment, write_json, videos):
    ui.open_file(write_json({'segments': [
        segment('a', files=[videos[0], 'missing.avi']), segment('b', files=['missing.avi']),
        segment('c')]}))
    assert 'missing.avi' in ui.statusBar().currentMessage()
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
    ui.player.speed_sl.setValue(-200)
    assert not ui.video_reader.playing
    ui.player.next_frame_btn.click()
    assert ui.video_reader.c_frame == frame + 1
    ui.player.play_btn.click()
    assert ui.video_reader.playing


def test_typed_path(ui, qtbot, segment, write_json):
    source = write_json({'segments': [segment('a')]})
    ui.path_picker.path_le.setText(source)
    qtbot.keyClick(ui.path_picker.path_le, Qt.Key_Return)
    assert ui.c_path == Path(source)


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


def choose(ui, monkeypatch, path, save_as=''):
    monkeypatch.setattr(QtWidgets.QFileDialog, 'getOpenFileName', lambda *args: (str(path), ''))
    monkeypatch.setattr(QtWidgets.QFileDialog, 'getSaveFileName', lambda *args: (str(save_as), ''))
    is_document = Path(path).suffix != '.json'
    (ui.import_labels_action if is_document else ui.load_labels_action).trigger()


def test_loading_another_label_file(ui, segment, write_json, tmp_path, monkeypatch):
    old = [('me', 'd1', ['move - walk', 'new - jump'])]
    ui.open_file(write_json({'segments': [segment(annotations=old)]}))
    default = ui.json_path
    before = default.read_text()
    (tmp_path / 'elsewhere').mkdir()
    other = write_json({'groups': [{'name': 'new', 'labels': ['jump', 'sniff']}]},
                       'elsewhere/other.json')
    choose(ui, monkeypatch, other)
    assert ui.labels_file_lbl.text() == 'Labels file: other.json'
    assert ticked(ui) == ['new - jump']
    click(ui, 'sniff')
    assert annotations(ui) == [*old, ('me', 'new', ['new - sniff'])]
    # Edited labels go to the file in use
    edit(ui, monkeypatch, 'new', '', 'rest')
    assert crud.load_labels(other)[0].labels == ['jump', 'sniff', 'rest']
    assert default.read_text() == before


@pytest.mark.parametrize('typed', ['mine.json', 'mine'])
def test_loading_labels_from_a_document(ui, tmp_path, monkeypatch, errors, typed):
    source = tmp_path / 'doc.txt'
    source.write_text('new\n- jump\n')
    choose(ui, monkeypatch, source)  # Cancelled when asking where to save
    assert ui.json_path.name == 'labels.json'
    choose(ui, monkeypatch, source, tmp_path / typed)
    assert ui.json_path == (tmp_path / 'mine.json').resolve() and list(ui.panel.groups) == ['new']
    assert errors == []


@pytest.mark.parametrize('name, content', [
    ('bad.txt', '- jump'), ('bad.json', '{"segments": []}'),
    ('bad.json', '{"groups": [{"name": "a", "labels": ["x", "x"]}]}')])
def test_loading_invalid_labels(ui, tmp_path, monkeypatch, errors, name, content):
    (tmp_path / name).write_text(content)
    choose(ui, monkeypatch, tmp_path / name, tmp_path / 'out.json')
    assert len(errors) == 1
    assert list(ui.panel.groups) == ['move', 'other'] and not (tmp_path / 'out.json').exists()


def test_same_label_in_two_categories(ui, segment, write_json, monkeypatch):
    ui.open_file(write_json({'segments': [segment()]}))
    edit(ui, monkeypatch, 'other', '', 'walk')
    ui.panel.groups['other'].checkboxes['walk'].click()
    assert saved(ui) == [('me', ['other - walk'])] and ticked(ui) == ['other - walk']
    ui.panel.groups['move'].checkboxes['walk'].click()
    assert saved(ui) == [('me', ['other - walk', 'move - walk'])]
    edit(ui, monkeypatch, 'other', 'walk', 'stroll')
    assert saved(ui) == [('me', ['other - stroll', 'move - walk'])]
    ui.panel.groups['other'].checkboxes['stroll'].click()
    assert saved(ui) == [('me', ['move - walk'])]


def test_annotations_of_previous_versions(ui, segment, write_json):
    old = [('me', 'd1', ['walk', 'unknown']), ('you', 'd1', ['groom'])]
    ui.open_file(write_json({'segments': [segment('a', old), segment('b', old)]}))
    # Displayed, without any modification
    assert ticked(ui) == ['move - walk']
    assert annotations(ui) == old and crud.list_versions(ui.c_path) == []
    # The whole file is completed when it is saved
    click(ui, 'walk')
    assert saved(ui) == [('me', ['unknown']), ('you', ['other - groom'])]
    assert saved(ui, 1) == [('me', ['move - walk', 'unknown']), ('you', ['other - groom'])]


def test_previous_annotations_before_a_label_becomes_ambiguous(ui, segment, write_json,
                                                               monkeypatch):
    ui.open_file(write_json({'segments': [segment(annotations=[('me', 'd1', ['walk'])])]}))
    edit(ui, monkeypatch, 'other', '', 'walk')
    assert saved(ui) == [('me', ['move - walk'])]


def test_filter_with_annotations_of_previous_versions(ui, segment, write_json):
    click(ui, 'groom')
    ui.open_file(write_json({'segments': [segment('a'), segment('b', [('me', 'd', ['groom'])])]}))
    assert ui.c_seg.uid == 'b'


def test_renaming_a_category(ui, segment, write_json, monkeypatch):
    # Including annotations of previous versions, and the ones of other segments
    ui.open_file(write_json({'segments': [
        segment('a', [('me', 'd1', ['walk'])]), segment('b', [('you', 'd1', ['move - run'])])]}))

    def fill():
        dialog = ui.label_add
        dialog.tabs.setCurrentIndex(1)
        dialog.old_cat_cb.setCurrentText('move')
        dialog.new_cat_le.setText(' Locomotion ')
        return True
    monkeypatch.setattr(ui.label_add, 'exec', fill)
    ui.edit_labels_action.trigger()
    assert list(ui.panel.groups) == ['Locomotion', 'other']
    assert ticked(ui) == ['Locomotion - walk']
    assert saved(ui) == [('me', ['Locomotion - walk'])]
    assert saved(ui, 1) == [('you', ['Locomotion - run'])]
    assert crud.load_labels(ui.json_path)[0].name == 'Locomotion'


def test_menu(ui, qtbot, segment, write_json, monkeypatch):
    actions = [a for a in ui.menu_btn.menu().actions() if not a.isSeparator()]
    shortcuts = [a.shortcut().toString() for a in actions]
    assert len(set(shortcuts)) == len(actions) == 9
    source = write_json({'segments': [segment('a')]})
    monkeypatch.setattr(QtWidgets.QFileDialog, 'getOpenFileName', lambda *args: (source, ''))
    ui.activateWindow()
    qtbot.waitUntil(ui.isActiveWindow)
    qtbot.keyClick(ui, Qt.Key_O, Qt.ControlModifier)  # While the menu is closed
    assert ui.c_seg.uid == 'a'
    opened = []
    monkeypatch.setattr(QDesktopServices, 'openUrl', opened.append)
    ui.help_action.trigger()
    assert len(opened) == 1
    ui.setAttribute(Qt.WA_DeleteOnClose, False)  # Done by qtbot
    ui.quit_action.trigger()
    assert not ui.isVisible()


def choose_folder(ui, monkeypatch, folder, save_as, guess=0):
    def get_item(parent, title, text, choices, *args):
        return choices[guess], True
    monkeypatch.setattr(QtWidgets.QInputDialog, 'getItem', get_item)
    monkeypatch.setattr(QtWidgets.QFileDialog, 'getExistingDirectory', lambda *args: str(folder))
    monkeypatch.setattr(QtWidgets.QFileDialog, 'getSaveFileName', lambda *args: (str(save_as), ''))
    (ui.new_action if save_as is not None else ui.update_action).trigger()


def test_new_annotation_file(ui, tmp_path, monkeypatch, errors):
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
    assert ui.c_path == tmp_path / 'new.json' and ui.video_reader.playing
    assert ui.video_tabs.tabs.count() == 2
    click(ui, 'walk')
    # Replacing the file: the annotations are in the history
    choose_folder(ui, monkeypatch, folder, tmp_path / 'new.json')
    assert ui.c_seg.annotations == [] and len(errors) == 1
    assert 'move - walk' in crud.list_versions(ui.c_path)[-1].read_text()
    # Another reading of the names
    choose_folder(ui, monkeypatch, folder, tmp_path / 'other.json', guess=-1)
    assert len(ui._vb.segments) == 2 and ui.video_tabs.tabs.count() == 1


def test_update_from_a_folder(ui, tmp_path, monkeypatch, errors):
    folder = tmp_path / 'snippets'
    folder.mkdir()
    for camera in range(2):
        make_video(folder / f'a-cam_{camera}.avi', camera)
    assert not ui.update_action.isEnabled()
    choose_folder(ui, monkeypatch, folder, tmp_path / 'new.json')
    click(ui, 'walk')
    choose_folder(ui, monkeypatch, folder, None)
    assert len(crud.list_versions(ui.c_path)) == 1  # Nothing new
    text = ui.console.toPlainText()
    assert text.count('Number of cameras guessed from the names: 2') == 2  # Once per function
    assert 'New snippets: 0' in text
    for snippet in 'bc':
        for camera in range(2):
            make_video(folder / f'{snippet}-cam_{camera}.avi', camera)
    choose_folder(ui, monkeypatch, folder, None)
    assert len(crud.list_versions(ui.c_path)) == 2
    assert ui.c_seg.uid == 'a-cam_' and ticked(ui) == ['move - walk']
    assert ui.stats.c_count_lbl.text() == '1 / 3'
    ui.next_seg()
    assert ui.c_seg.uid == 'b-cam_'
    click(ui, 'run')
    content = json.loads(ui.c_path.read_text())['segments']
    assert [(s['uid'], len(s['annotations'])) for s in content] == [
        ('a-cam_', 1), ('b-cam_', 1), ('c-cam_', 0)]
    assert errors == []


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
    source = ui.c_path
    ui.restore_action.trigger()
    assert proposed == [] and 'has no previous version' in ui.console.toPlainText()
    click(ui, 'walk')
    click(ui, 'run')
    ui.restore_action.trigger()
    assert ui.c_path == source and ticked(ui) == ['move - walk']
    assert saved(ui) == [('me', ['move - walk'])]
    assert len(proposed[0]) == 1 and proposed[0][0].endswith(': 1 / 2 snippets labeled')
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
    assert ui.c_seg.uid == 'c' and ui.stats.c_filter_lbl.text() == ''


def test_folder_with_a_single_camera(ui, tmp_path, monkeypatch, errors):
    folder = tmp_path / 'snippets'
    folder.mkdir()
    for name in ['ab', 'cd', 'x']:
        make_video(folder / f'{name}.avi', 0, n_frames=2)
    Box = QtWidgets.QMessageBox
    monkeypatch.setattr(Box, 'question', lambda *args: Box.No)
    choose_folder(ui, monkeypatch, folder, tmp_path / 'new.json')
    assert ui.c_seg is None
    monkeypatch.setattr(Box, 'question', lambda *args: Box.Yes)
    choose_folder(ui, monkeypatch, folder, tmp_path / 'new.json')
    assert [s.uid for s in ui._vb.segments] == ['ab', 'cd', 'x'] and errors == []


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
