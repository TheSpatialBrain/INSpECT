import argparse
import sys
from contextlib import contextmanager
from datetime import datetime
from functools import partial
from getpass import getuser
from pathlib import Path
from typing import List, Optional, Tuple
import numpy as np
from PySide6 import QtWidgets, QtCore, QtGui
from PySide6.QtCore import Slot, Qt
from core import crud
from core.log import log
from core.label_import import DOCUMENT_SUFFIXES, read_labels
from core.snippets import (InconsistentNames, Snippets, camera_names, choose_snippets,
                           default_annotation_path, describe, guess_snippets, read_snippets,
                           update_from_snippets, write_annotation_file)
from core.models import Category, Segment, VideoBase
from core.video_reader import VideoReader
import gui.controls as ctrl

GUI_DIR = Path(__file__).resolve().parent
HELP_URL = 'https://github.com/TheSpatialBrain/INSpECT#gui-use'


@contextmanager
def wait_cursor():
    QtWidgets.QApplication.setOverrideCursor(Qt.WaitCursor)
    try:
        yield
    finally:
        QtWidgets.QApplication.restoreOverrideCursor()


class UI(QtWidgets.QMainWindow):
    """
    Main window.

    A project starts with the labels, imported from a document. An annotation file, which contains
    these labels, can then be created from a snippets folder. When an existing annotation file is
    opened, its own labels are used.
    """

    def __init__(self, parent: Optional[QtWidgets.QWidget] = None):
        super().__init__(parent)
        self.categories: List[Category] = []
        # Annotations
        self._vb: Optional[VideoBase] = None
        self._order: np.ndarray = np.array([], dtype=int)
        self._c_seg_ix = 0
        self._now = ''  # Identifies the annotation session, set when opening a file
        self.c_path: Optional[Path] = None
        self._signature = None  # Of the file as it was last read or saved
        self._has_version = False  # Previous version saved in the history, for this session
        self._unsaved = False

        self.setWindowTitle('INSpECT - Video Annotator Multi-Angles')
        self.setWindowIcon(QtGui.QIcon(str(GUI_DIR / 'icon.svg')))
        self.setAttribute(Qt.WA_DeleteOnClose)
        splitter = QtWidgets.QSplitter(Qt.Horizontal)
        self.setCentralWidget(splitter)
        # Left
        left_wdg = QtWidgets.QWidget()
        left_lyt = QtWidgets.QVBoxLayout(left_wdg)
        top_bar_lyt = QtWidgets.QHBoxLayout()
        self.path_picker = ctrl.PathPicker(self)
        self.path_picker.new_path.connect(self.open_file)
        self.user_le = QtWidgets.QLineEdit(self)
        self.user_le.setPlaceholderText('User name')
        self.user_le.setText(getuser())
        self.user_le.textChanged.connect(self.show_annotations)
        self.label_add = ctrl.LabelCreator(self)
        self.menu_btn = ctrl.MenuButton(self)
        self.create_menu()
        top_bar_lyt.addWidget(self.menu_btn)
        top_bar_lyt.addWidget(self.path_picker, 3)
        top_bar_lyt.addWidget(self.user_le, 1)
        self.video_tabs = ctrl.MultiVid(self)
        self.player = ctrl.Player(self)
        self.stats = ctrl.Status(self)
        left_lyt.addLayout(top_bar_lyt)
        left_lyt.addWidget(self.video_tabs, 1)
        left_lyt.addWidget(self.player)
        left_lyt.addWidget(self.stats)
        # Videos above, messages below
        self.left_splitter = QtWidgets.QSplitter(Qt.Vertical)
        self.left_splitter.setChildrenCollapsible(False)
        self.console = ctrl.Console(log)
        self.left_splitter.addWidget(left_wdg)
        self.left_splitter.addWidget(self.console)
        self.left_splitter.setStretchFactor(0, 1)
        splitter.addWidget(self.left_splitter)
        # Right
        right_wdg = QtWidgets.QWidget(self)
        right_lyt = QtWidgets.QVBoxLayout(right_wdg)
        self.no_labels = ctrl.NoLabels(self)
        self.no_labels.import_clicked.connect(self.import_labels)
        self._panel_area = QtWidgets.QScrollArea()
        self._panel_area.setWidgetResizable(True)
        self._panel_area.setFrameShape(QtWidgets.QFrame.NoFrame)
        nav = ctrl.Navigator(self)
        nav.previous.connect(self.prev_seg)
        nav.next.connect(self.next_seg)
        right_lyt.addWidget(self.no_labels, 1)
        right_lyt.addWidget(self._panel_area, 1)
        right_lyt.addWidget(nav)
        splitter.addWidget(right_wdg)
        splitter.setStretchFactor(0, 1)
        self.set_categories([])
        # Videos
        self.video_reader = VideoReader(self.player.interval)
        self.video_reader.frame_ready.connect(self.video_tabs.set_frame)
        self.video_reader.read_error.connect(self.statusBar().showMessage)
        self.video_tabs.camera_changed.connect(self.change_camera)
        self.player.play.connect(self.video_reader.start)
        self.player.stop.connect(self.video_reader.stop)
        self.player.prev.connect(self.video_reader.prev_frame)
        self.player.next.connect(self.video_reader.next_frame)
        self.player.speed_adjusted.connect(self.video_reader.change_speed)
        # Shortcuts
        QtGui.QShortcut(QtGui.QKeySequence(Qt.Key_Right), self, self.next_seg)
        QtGui.QShortcut(QtGui.QKeySequence(Qt.Key_Left), self, self.prev_seg)
        QtGui.QShortcut(QtGui.QKeySequence(Qt.Key_PageDown), self, self.video_tabs.next_tab)
        QtGui.QShortcut(QtGui.QKeySequence(Qt.Key_PageUp), self, self.video_tabs.prev_tab)
        for n in range(9):
            QtGui.QShortcut(QtGui.QKeySequence(f'Alt+{n + 1}'), self,
                            partial(self.video_tabs.tabs.setCurrentIndex, n))
        # Open main window, making sure that it fits in the screen
        self.resize(QtCore.QSize(1500, 1000).boundedTo(self.screen().availableSize()))
        self.left_splitter.setSizes([self.height() - 120, 120])
        self.show()

    def create_menu(self):
        "Fill the main menu. New functions can be added here"
        def add(text, shortcut, function):
            action = self.menu_btn.menu().addAction(text)
            if shortcut is not None:
                action.setShortcut(QtGui.QKeySequence(shortcut))
            action.triggered.connect(lambda: function())  # Without the "checked" argument
            self.addAction(action)  # The shortcut is also available when the menu is closed
            return action
        menu = self.menu_btn.menu()
        # In the order in which they are used
        self.import_labels_action = add('&Import labels from a document...', 'Ctrl+I',
                                        self.import_labels)
        self.new_action = add('&New annotation file from a snippets folder...', 'Ctrl+N',
                              self.new_file)
        self.open_action = add('&Open an annotation file...', 'Ctrl+O', self.path_picker.get_path)
        menu.addSeparator()
        self.edit_labels_action = add('&Edit labels...', 'Ctrl+E', self.edit_labels)
        self.update_action = add('&Update from a snippets folder...', 'Ctrl+U', self.update_file)
        self.restore_action = add('&Restore a previous version...', 'Ctrl+R', self.restore_file)
        menu.addSeparator()
        self.help_action = add('&Help', 'F1', self.open_help)
        self.quit_action = add('&Quit', 'Ctrl+Q', self.close)

    def update_menu(self):
        "Gray out the functions that can not be used yet"
        has_labels, has_file = len(self.categories) > 0, self._vb is not None
        self.new_action.setEnabled(has_labels)
        self.new_action.setText('&New annotation file from a snippets folder...' if has_labels else
                                '&New annotation file (import labels first)')
        self.edit_labels_action.setEnabled(has_labels)
        self.update_action.setEnabled(has_file)
        self.restore_action.setEnabled(has_file)

    @staticmethod
    def open_help():
        QtGui.QDesktopServices.openUrl(QtCore.QUrl(HELP_URL))

    def closeEvent(self, event: QtGui.QCloseEvent) -> None:
        if not self.save_annotations() and not self.confirm_close():
            event.ignore()
            return
        self.video_reader.close()
        self.console.disconnect_logger()
        super().closeEvent(event)

    def confirm_close(self) -> bool:
        answer = QtWidgets.QMessageBox.question(
            self, 'Annotations not saved',
            'The last annotations could not be saved. Close anyway and lose them?')
        return answer == QtWidgets.QMessageBox.Yes

    def show_error(self, title: str, error) -> None:
        log.error(f'{title}\n{error}')
        QtWidgets.QMessageBox.critical(self, title, str(error))

    # Segments
    @property
    def c_seg(self) -> Optional[Segment]:
        "Segment on display"
        if self._vb is None:
            return None
        return self._vb.segments[self._order[self._c_seg_ix]]

    @property
    def seg_ix(self) -> int:
        "Position of the current segment, in the order in which they are shown"
        return self._c_seg_ix

    @seg_ix.setter
    def seg_ix(self, value: int):
        if self._vb is None or not 0 <= value < len(self._order):
            return
        self.save_annotations()  # Only does something if a previous attempt failed
        self._c_seg_ix = value
        self.stats.c_viewing_lbl.setText(self.c_seg.uid)
        self.show_annotations()
        self.display_segment()

    @Slot()
    def prev_seg(self):
        self.seg_ix -= 1

    @Slot()
    def next_seg(self):
        self.seg_ix += 1

    @Slot(str)
    def open_file(self, new_path: str):
        # Annotations of the previous file
        if not self.save_annotations():
            return
        try:
            if crud.is_version(new_path):
                raise ValueError('This file belongs to the history of an annotation file. To use '
                                 'it, make a copy with a name that does not start with a dot')
            signature = crud.file_signature(new_path)
            vb = crud.load_videobase(new_path)
            if len(vb.segments) == 0:
                raise ValueError('There are no segments in this file')
        except (OSError, ValueError) as e:
            self.show_error('Can not open this file', f'{new_path}\n\n{e}')
            return
        categories = vb.get_categories()
        if not categories and self._vb is None:
            # File from a previous version: use the labels that were just imported, if any. They
            # are added to the file when it is saved
            categories = self.categories
        self._vb = vb
        self._order = crud.create_order(vb)
        self._c_seg_ix = 0
        self.c_path = Path(new_path)
        self._now = datetime.now().strftime(crud.DATE_FORMAT)
        self._signature = signature
        self._has_version = False
        self.update_counts()
        log.info(f'Annotation file opened: {self.c_path} ({len(vb.segments)} snippets)')
        self.set_categories(categories)
        if not categories:
            log.warning('This file has no labels. Import them from a document to annotate it')
        self.warn_undefined_labels()
        self.seg_ix = 0

    def close_file(self) -> bool:
        "Go back to an empty window. Return False if the annotations could not be saved."
        if not self.save_annotations():
            return False
        self._vb = None
        self.c_path = None
        self._order = np.array([], dtype=int)
        self._c_seg_ix = 0
        self.video_reader.close()
        self.video_tabs.set_cameras([])
        self.path_picker.path_le.clear()
        self.stats.clear()
        self.statusBar().clearMessage()
        self.set_categories([])
        return True

    def display_segment(self):
        seg = self.c_seg
        paths: List[Optional[Path]] = []
        errors = []
        for file in seg.files:
            try:
                paths.append(crud.resolve_video_path(file, seg.folder, self.c_path))
            except OSError as e:
                paths.append(None)
                errors.append(str(e))
        self.video_reader.close()
        self.video_tabs.set_cameras(camera_names(seg.files))
        errors += self.video_reader.open(paths)
        self.statusBar().showMessage(' | '.join(errors))
        self.video_reader.start()

    @Slot(int)
    def change_camera(self, camera: int):
        self.video_reader.camera = camera

    def choose_snippets(self) -> Optional[Tuple[Path, Snippets]]:
        """
        Let the user choose a snippets folder, and confirm how the names of the videos are read.
        Return the folder and its content, or None if it is not valid or cancelled.
        """
        folder = QtWidgets.QFileDialog.getExistingDirectory(
            self, 'Choose a snippets folder', self.path_picker.cwd)
        if folder == '':
            return None
        try:
            with wait_cursor():
                guesses = guess_snippets(folder)
        except InconsistentNames as e:
            log.warning(e)
            answer = QtWidgets.QMessageBox.question(
                self, 'Inconsistent names',
                f'{e}\n\nDo all the videos come from a single camera? In this case, each video is '
                'a snippet, and the folder can be used.',
                QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No, QtWidgets.QMessageBox.No)
            if answer == QtWidgets.QMessageBox.Yes:
                return Path(folder), choose_snippets(Path(folder), n_cameras=1)
            return None
        except (OSError, ValueError) as e:
            self.show_error('Can not use this folder', e)
            return None
        choices = [describe(guess) for guess in guesses]
        choice, accepted = QtWidgets.QInputDialog.getItem(
            self, 'Content of the folder',
            'Is this correct? Otherwise, choose another possibility.\n\n'
            f'First snippet: {next(iter(guesses[0]))}', choices, 0, False)
        if not accepted:
            return None
        return Path(folder), guesses[choices.index(choice)]

    def read_folder(self, folder: Path, names: Snippets) -> Optional[List[Segment]]:
        "Read the snippets of a folder. Return None if they are not valid or if the user cancels."
        warnings: List[str] = []
        try:
            with wait_cursor():
                snippets = read_snippets(folder, snippets=names, warnings=warnings)
        except (OSError, ValueError) as e:
            self.show_error('Can not use this folder', e)
            return None
        return snippets if not warnings or self.confirm_warnings(warnings) else None

    def confirm_warnings(self, warnings: List[str]) -> bool:
        Box = QtWidgets.QMessageBox
        message = '\n\n'.join(warnings) + '\n\nUse this folder anyway?'
        return Box.warning(self, 'Different numbers of frames', message,
                           Box.Yes | Box.No, Box.No) == Box.Yes

    @Slot()
    def new_file(self):
        "Create an annotation file from a snippets folder and open it"
        if not self.categories:
            self.show_error('No labels', 'The labels have to be defined first. Import them from a '
                                         'text, Word or Writer document.')
            return
        if not self.save_annotations():
            return
        chosen = self.choose_snippets()
        if chosen is None:
            return
        folder, names = chosen
        snippets = self.read_folder(folder, names)
        if snippets is None:
            return
        target, _ = QtWidgets.QFileDialog.getSaveFileName(
            self, 'Save the annotation file as',
            str(default_annotation_path(folder)), 'JSON files (*.json)')
        if target == '':
            return
        # The dialog asks before replacing a file, but only knows about the name as typed
        has_suffix = target.lower().endswith('.json')
        try:
            path = write_annotation_file(
                snippets, self.categories, target if has_suffix else f'{target}.json', has_suffix)
        except (OSError, ValueError) as e:
            self.show_error('Can not create the annotation file', e)
            return
        self.path_picker.path = str(path)

    @Slot()
    def update_file(self):
        "Add the new snippets of a folder to the current file, and locate the videos again"
        if self._vb is None or not self.save_annotations():
            return
        chosen = self.choose_snippets()
        if chosen is None:
            return
        folder, names = chosen
        n_before = len(self._vb.segments)
        snippets = self.read_folder(folder, names)
        if snippets is None:
            return
        try:
            update = update_from_snippets(self._vb, snippets, self.c_path.parent)
        except ValueError as e:
            self.show_error('Can not use this folder', e)
            return
        if update.added or update.moved:
            self._unsaved = True
            self._has_version = False  # To be able to go back to just before the update
            self.save_annotations()
        # The new snippets are the next ones without annotations
        new = np.random.permutation(np.arange(n_before, len(self._vb.segments)))
        self._order = np.insert(self._order, self._c_seg_ix + 1, new)
        self.update_counts()
        if update.moved:
            self.display_segment()

    @Slot()
    def restore_file(self):
        "Let the user go back to a version of the history of the current file"
        if self._vb is None or not self.save_annotations():
            return
        choices = {}
        for version in reversed(crud.list_versions(self.c_path)):
            try:
                annotated = crud.load_videobase(version).segments_have_annotations()
            except (OSError, ValueError):  # Damaged
                continue
            date = crud.version_date(version).strftime('%Y-%m-%d %H:%M:%S')
            text = f'Before {date}: {sum(annotated)} / {len(annotated)} snippets labeled'
            while text in choices:  # Same second
                text += ' '
            choices[text] = version
        if not choices:
            log.info(f'{self.c_path.name} has no previous version')
            return
        choice, accepted = QtWidgets.QInputDialog.getItem(
            self, 'Restore a previous version',
            f'Version of {self.c_path.name} to restore, from the newest to the oldest.\n'
            'The current version is added to this list, so that you can go back to it.',
            list(choices), 0, False)
        if not accepted:
            return
        try:
            crud.restore_version(self.c_path, choices[choice])
        except (OSError, ValueError) as e:
            self.show_error('Can not restore this version', e)
            return
        log.info(f'Version restored. {choice}')
        uid = self.c_seg.uid
        self.open_file(str(self.c_path))
        # Stay on the same snippet
        shown = [self._vb.segments[ix].uid for ix in self._order]
        if uid in shown:
            self.seg_ix = shown.index(uid)

    # Annotations
    @Slot()
    def show_annotations(self):
        "Tick the labels that the current user gave to the current segment"
        # Annotations need a snippet and a user
        self.panel.setEnabled(self.c_seg is not None and self.user_le.text().strip() != '')
        if self.c_seg is not None:
            full = crud.missing_categories(self.categories)
            labels = self.c_seg.user_labels(self.user_le.text())
            self.panel.set_checked([full.get(label, label) for label in labels])

    @Slot(str, bool)
    def new_annotation(self, label: str, checked: bool):
        if self.c_seg is None:
            return
        crud.add_categories(self._vb, self.categories)
        user = self.user_le.text()
        if checked:
            crud.create_annotation(self.c_seg, user, self._now, label)
        else:
            crud.remove_annotation(self.c_seg, user, label)
        self._unsaved = True
        self.save_annotations()
        self.update_counts()

    def update_counts(self):
        self.stats.set_counts(sum(self._vb.segments_have_annotations()), len(self._vb.segments))

    def save_annotations(self) -> bool:
        "Save the annotations if needed. Return False if it was not possible."
        if not self._unsaved:
            return True
        self._vb.set_categories(self.categories)
        try:
            signature = crud.file_signature(self.c_path)
            if signature is not None and signature != self._signature:
                # Modified by someone else: do not overwrite their annotations
                other = self.c_path
                path = crud.dated_path(other, self._now)
                crud.save_json(self._vb, path)
                self.c_path = path
                self._has_version = True  # This file only contains the current session
                self.path_picker.show_path(str(path))
                self.show_error('Annotations saved in another file',
                                f'{other.name} was modified by another program or user since you '
                                f'opened it. To keep both, your annotations are now saved in '
                                f'{path.name}, in the same folder.')
            else:
                if not self._has_version and signature is not None:
                    version = crud.save_version(self.c_path)
                    log.info(f'Previous version saved in the history: {version.name}')
                    self._has_version = True
                crud.save_json(self._vb, self.c_path)
            self._signature = crud.file_signature(self.c_path)
        except OSError as e:
            self.show_error('Annotations not saved', e)
            return False
        self._unsaved = False
        return True

    # Labels
    def set_categories(self, categories: List[Category]):
        "Display these labels"
        self.categories = categories
        self.panel = ctrl.LabelPanel(categories)
        self.panel.label_toggled.connect(self.new_annotation)
        self._panel_area.setWidget(self.panel)  # Deletes the previous one
        self._panel_area.setMinimumWidth(self.panel.sizeHint().width() + 20)
        self._panel_area.setVisible(len(categories) > 0)
        self.no_labels.setVisible(len(categories) == 0)
        self.update_menu()
        self.show_annotations()

    def warn_undefined_labels(self):
        undefined = crud.undefined_labels(self._vb, self.categories)
        if undefined:
            log.warning('Some annotations are not displayed, because their labels are not defined '
                        f'in this project: {", ".join(undefined)}')

    @Slot()
    def import_labels(self):
        "Let the user choose a document, and use its labels"
        patterns = ' '.join(f'*{suffix}' for suffix in DOCUMENT_SUFFIXES)
        source, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, 'Choose the document with your labels', self.path_picker.cwd,
            f'Documents ({patterns})')
        if source == '':
            return
        try:
            categories = read_labels(source)
        except (OSError, ValueError) as e:
            self.show_error('Can not import the labels', e)
            return
        if self._vb is not None and self.categories:
            replace = self.ask_replace_labels()
            if replace is None or (not replace and not self.close_file()):
                return
        n_labels = sum(len(cat.labels) for cat in categories)
        log.info(f'Labels imported from {source}: {n_labels} labels, {len(categories)} categories')
        self.path_picker.cwd = Path(source).parent.as_posix()
        if self._vb is None:
            self.set_categories(categories)
            log.info('Next step: "New annotation file from a snippets folder", in the menu')
            return
        # Annotations of previous versions, with the labels used until now
        crud.add_categories(self._vb, self.categories)
        self.set_categories(categories)
        self._unsaved = True
        self._has_version = False  # To be able to go back to the previous labels
        self.save_annotations()
        self.warn_undefined_labels()

    def ask_replace_labels(self) -> Optional[bool]:
        "What to do with the open file. True: replace its labels, False: new project, None: cancel"
        box = QtWidgets.QMessageBox(self)
        box.setWindowTitle('Import labels')
        box.setText('What are these labels for?\n\n'
                    f'If you replace the labels of {self.c_path.name}, '
                    'its annotations are kept, but the ones whose label is not in the document '
                    'are not displayed anymore.')
        new = box.addButton('Start a new project', QtWidgets.QMessageBox.AcceptRole)
        replace = box.addButton(f'Replace the labels of {self.c_path.name}',
                                QtWidgets.QMessageBox.DestructiveRole)
        box.addButton(QtWidgets.QMessageBox.Cancel)
        box.setDefaultButton(new)
        box.exec()
        if box.clickedButton() == replace:
            return True
        return False if box.clickedButton() == new else None

    @Slot()
    def edit_labels(self):
        r = self.label_add.edit_label(self.categories)
        if r is None:
            return
        cat, old_label, new_name = r
        # Before the edition, which could make some of them ambiguous
        if self._vb is not None and crud.add_categories(self._vb, self.categories):
            self._unsaved = True
        try:
            if old_label == '':
                crud.create_label(self.categories, cat, new_name)
            else:
                if old_label is None:
                    crud.rename_category(self.categories, self._vb, cat, new_name)
                else:
                    crud.rename_label(self.categories, self._vb, cat, old_label, new_name)
        except ValueError as e:
            self.show_error('Can not make this change', e)
            return
        self.set_categories(self.categories)
        if self._vb is not None:
            self._unsaved = True
            self.save_annotations()

    def get_labels_ticked(self) -> List[str]:
        """Return the full labels ("category - label") that are currently ticked."""
        return [label for group in self.panel.groups.values() for label in group.checked_labels()]


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog='INSpECT',
        description='Interface for Navigating Spates of video Excerpts and Categorizing Them')
    parser.parse_args(argv)
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv[:1])
    w = UI()  # noqa: F841
    return app.exec()


if __name__ == '__main__':
    sys.exit(main())
