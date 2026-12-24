import argparse
import sys
from datetime import datetime
from getpass import getuser
from pathlib import Path
from typing import List, Optional
import numpy as np
from PySide6 import QtWidgets, QtCore, QtGui
from PySide6.QtCore import Slot, Qt
from core import crud
from core.label_import import DOCUMENT_SUFFIXES, generate_labels_from_file, read_labels
from core.models import AllGroups, Segment, VideoBase
from core.video_reader import VideoReader
import gui.controls as ctrl

GUI_DIR = Path(__file__).resolve().parent
DEFAULT_LABELS = GUI_DIR.parent / 'labels.json'
HELP_URL = 'https://github.com/TheSpatialBrain/INSpECT#gui-use'


class UI(QtWidgets.QMainWindow):
    """
    Main window.

    Parameters
    ----------
    json_path: path
        File with the available labels
    use_frame_range: bool
        If True, only play each segment from its `begin` frame until its `end` frame,
        excluded. By default, play the videos until their end
    """

    def __init__(self, parent: Optional[QtWidgets.QWidget] = None, json_path=DEFAULT_LABELS,
                 use_frame_range: bool = False):
        super().__init__(parent)
        self.json_path = Path(json_path).resolve()
        self.use_frame_range = use_frame_range
        self.categories = crud.load_labels(self.json_path)
        # Annotations
        self._vb: Optional[VideoBase] = None
        self._order: np.ndarray = np.array([], dtype=int)
        self._c_seg_ix = 0
        self._now = ''  # Identifies the annotation session, set when opening a file
        self.c_path: Optional[Path] = None
        self.save_path: Optional[Path] = None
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
        splitter.addWidget(left_wdg)
        # Right
        right_wdg = QtWidgets.QWidget(self)
        right_lyt = QtWidgets.QVBoxLayout(right_wdg)
        self.labels_file_lbl = QtWidgets.QLabel()
        self._panel_area = QtWidgets.QScrollArea()
        self._panel_area.setWidgetResizable(True)
        self._panel_area.setFrameShape(QtWidgets.QFrame.NoFrame)
        nav = ctrl.Navigator(self)
        nav.previous.connect(self.prev_seg)
        nav.next.connect(self.next_seg)
        right_lyt.addWidget(self.labels_file_lbl)
        right_lyt.addWidget(self._panel_area)
        right_lyt.addWidget(nav)
        splitter.addWidget(right_wdg)
        splitter.setStretchFactor(0, 1)
        self.reset_panel()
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
        # Open main window, making sure that it fits in the screen
        self.resize(QtCore.QSize(1500, 1000).boundedTo(self.screen().availableSize()))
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
        self.open_action = add('&Open a video base file...', 'Ctrl+O', self.path_picker.get_path)
        menu.addSeparator()
        self.load_labels_action = add('&Load labels...', 'Ctrl+L', self.choose_labels)
        self.import_labels_action = add('&Import labels from a document...', 'Ctrl+I',
                                        self.choose_document)
        self.edit_labels_action = add('&Edit labels...', 'Ctrl+E', self.edit_labels)
        menu.addSeparator()
        self.help_action = add('&Help', 'F1', self.open_help)
        self.quit_action = add('&Quit', 'Ctrl+Q', self.close)

    @staticmethod
    def open_help():
        QtGui.QDesktopServices.openUrl(QtCore.QUrl(HELP_URL))

    def closeEvent(self, event: QtGui.QCloseEvent) -> None:
        if not self.save_annotations() and not self.confirm_close():
            event.ignore()
            return
        self.video_reader.close()
        super().closeEvent(event)

    def confirm_close(self) -> bool:
        answer = QtWidgets.QMessageBox.question(
            self, 'Annotations not saved',
            'The last annotations could not be saved. Close anyway and lose them?')
        return answer == QtWidgets.QMessageBox.Yes

    def show_error(self, title: str, error) -> None:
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
            vb = crud.load_videobase(new_path)
            if len(vb.segments) == 0:
                raise ValueError('There are no segments in this file')
        except (OSError, ValueError) as e:
            self.show_error('Can not open this file', f'{new_path}\n\n{e}')
            return
        # The labels which are ticked when opening a file are the ones to show first
        labels_ticked = self.get_labels_ticked()
        self._vb = vb
        # Annotations of previous versions have no category. They are only completed when the
        # user edits the annotations, as the right label file may not be loaded yet
        vb_full = vb.model_copy(deep=True)
        crud.add_categories(vb_full, self.categories)
        self._order, n_first = crud.create_order(vb_full, labels_ticked)
        self.c_path = Path(new_path)
        self._now = datetime.now().strftime('%Y_%m_%d-%H_%M_%S')
        # Always a new file, so that opening the same one twice does not overwrite annotations
        self.save_path = crud.annotated_path(self.c_path, self._now)
        self.stats.set_filter(labels_ticked, n_first)
        self.update_counts()
        self.seg_ix = 0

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
        self.video_tabs.set_cameras(len(paths))
        end = seg.frames.end if self.use_frame_range else None
        errors += self.video_reader.open(paths, seg.frames.begin, end)
        self.statusBar().showMessage(' | '.join(errors))
        self.video_reader.start()

    @Slot(int)
    def change_camera(self, camera: int):
        self.video_reader.camera = camera

    # Annotations
    @Slot()
    def show_annotations(self):
        "Tick the labels that the current user gave to the current segment"
        # Annotations need a user
        self.panel.setEnabled(self.user_le.text().strip() != '')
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
        try:
            crud.save_json(self._vb, self.save_path)
        except OSError as e:
            self.show_error('Annotations not saved', e)
            return False
        self._unsaved = False
        return True

    # Labels
    def reset_panel(self):
        self.labels_file_lbl.setText(f'Label file: {self.json_path.name}')
        self.labels_file_lbl.setToolTip(str(self.json_path))
        self.panel = ctrl.LabelPanel(self.categories)
        self.panel.label_toggled.connect(self.new_annotation)
        self._panel_area.setWidget(self.panel)  # Deletes the previous one
        self._panel_area.setMinimumWidth(self.panel.sizeHint().width() + 20)

    @Slot()
    def choose_labels(self):
        "Let the user choose another label file"
        path, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, 'Choose a label file', str(self.json_path.parent), 'JSON files (*.json)')
        if path != '':
            self.load_labels(path)

    @Slot()
    def choose_document(self):
        "Let the user choose a document, generate a label file from it and use it"
        patterns = ' '.join(f'*{suffix}' for suffix in DOCUMENT_SUFFIXES)
        source, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, 'Choose a document', str(self.json_path.parent), f'Documents ({patterns})')
        if source == '':
            return
        path = self.import_labels(source)
        if path is not None:
            self.load_labels(path)

    def import_labels(self, source: str) -> Optional[Path]:
        "Generate a label file from a document. Return None if it was not possible or cancelled."
        try:
            read_labels(source)  # Before asking where to save the labels
            target, _ = QtWidgets.QFileDialog.getSaveFileName(
                self, 'Save the labels as', str(Path(source).with_name('labels.json')),
                'JSON files (*.json)')
            if target == '':
                return None
            # The dialog asks before replacing a file, but only knows about the name as typed
            has_suffix = target.lower().endswith('.json')
            return generate_labels_from_file(source, target if has_suffix else f'{target}.json',
                                             overwrite=has_suffix)
        except (OSError, ValueError) as e:
            self.show_error('Can not generate the labels', e)
            return None

    def load_labels(self, path):
        "Use another label file. Annotations are not modified."
        try:
            categories = crud.load_labels(path)
        except (OSError, ValueError) as e:
            self.show_error('Can not use this label file', f'{path}\n\n{e}')
            return
        self.categories = categories
        self.json_path = Path(path).resolve()
        self.reset_panel()
        self.show_annotations()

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
                self._unsaved = self._vb is not None
        except ValueError as e:
            self.show_error('Can not make this change', e)
            return
        try:
            crud.save_json(AllGroups(groups=self.categories), self.json_path)
        except OSError as e:
            self.show_error('Labels not saved', e)
        self.save_annotations()
        self.reset_panel()
        self.show_annotations()

    def get_labels_ticked(self) -> List[str]:
        """Return the full labels ("category - label") that are currently ticked."""
        return [label for group in self.panel.groups.values() for label in group.checked_labels()]


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog='INSpECT',
        description='Interface for Navigating Spates of video Excerpts and Categorizing Them')
    parser.add_argument('labels', nargs='?', default=DEFAULT_LABELS,
                        help='json file with the available labels (default: %(default)s)')
    parser.add_argument('--use-frame-range', action='store_true',
                        help='only play each segment from its "begin" frame until its "end" frame '
                             '(excluded), instead of playing the videos until their end')
    args = parser.parse_args(argv)
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv[:1])
    try:
        w = UI(json_path=args.labels, use_frame_range=args.use_frame_range)  # noqa: F841
    except (OSError, ValueError) as e:
        parser.error(f'can not load the labels from {args.labels}: {e}')
    return app.exec()


if __name__ == '__main__':
    sys.exit(main())
