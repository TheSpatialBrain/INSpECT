"""
Main window of INSpECT, and launch of the program.

The UI class makes the link between the parts of the program:

- the widgets, from gui/controls.py and gui/label_editor.py, which emit signals
- the content of the annotation file, from core/models.py, which is only modified by the functions
  of core/crud.py
- the videos, from core/video_reader.py

docs/architecture.md describes how these parts work together, e.g. what happens when clicking on a
label.
"""
import argparse
import platform
import sys
from contextlib import contextmanager, suppress
from datetime import datetime
from functools import partial
from pathlib import Path
from typing import Callable, Dict, List, Optional, Set, Tuple
import numpy as np
from PySide6 import QtWidgets, QtCore, QtGui
from PySide6.QtCore import Slot, Qt
from core import about, crud
from core.log import log
from core.export import export_annotations, export_counts
from core.label_import import DOCUMENT_SUFFIXES, read_labels
from core.snippets import (InconsistentNames, Reading, default_annotation_path, find_videos,
                           guess_snippets, read_snippets, single_camera, update_from_snippets,
                           write_annotation_file)
from core.models import Category, Segment, VideoBase, normalize_user
from core.name_pattern import (CAMERA, NamePattern, apply_pattern, describe_unmatched, first_text,
                               read_fields, read_new_segments, segment_cameras, segment_names)
from core.video_reader import VideoReader
import gui.controls as ctrl
from gui.label_editor import LabelEditor

GUI_DIR = Path(__file__).resolve().parent
HELP_URL = f'{about.REPOSITORY}/blob/main/docs/README.md'


@contextmanager
def wait_cursor():
    """Display the mouse as busy during a long function: `with wait_cursor():`."""
    QtWidgets.QApplication.setOverrideCursor(Qt.WaitCursor)
    try:
        yield
    finally:
        QtWidgets.QApplication.restoreOverrideCursor()


SHOW_PROGRESS = 'view/progress_bar'  # Name in the preferences
RECENT_FILES = 'files/recent'
MAX_RECENT = 10
HIDDEN_QT_MESSAGES = {
    # On Linux with Wayland, when going from a menu to another one. The menus work anyway
    'This plugin supports grabbing the mouse only for popup windows',
}


class UI(QtWidgets.QMainWindow):
    """
    Main window.

    A project starts with the labels, typed or imported from a document. An annotation file, which
    contains these labels, can then be created from a snippets folder. When an existing annotation
    file is opened, its own labels are used.

    Names that are used everywhere:

    - vb: content of the annotation file (VideoBase). None if no file is open
    - c_...: current. c_path is the annotation file, and c_seg the segment (snippet) on display
    - categories: labels of the project. They are copied to vb when the file is saved
    - order: indexes of the segments in vb.segments, in the order in which they are displayed.
      seg_ix is a position in this order, and not an index of vb.segments
    """

    SEEN_DELAY = 1000  # ms

    def __init__(self, parent: Optional[QtWidgets.QWidget] = None):
        super().__init__(parent)
        self.categories: List[Category] = []
        self._label_shortcuts: List[QtGui.QShortcut] = []
        # Annotation file, and display order of its snippets
        self._vb: Optional[VideoBase] = None
        self._order: np.ndarray = np.array([], dtype=int)  # Of the segments that can be displayed
        self._c_seg_ix = 0  # Position in _order
        self._full_order: np.ndarray = self._order  # Without the filter, to go back to it
        # The current snippet is marked as seen after a delay
        self._seen_timer = QtCore.QTimer(self, singleShot=True, interval=self.SEEN_DELAY)
        self._seen_timer.timeout.connect(self.snippet_seen)
        self._was_displayed = False  # Long enough, but not marked as seen yet
        self._is_active = False  # The user has selected a label or changed snippet, in this file
        self._warned_by_press = False  # No more snippets: the click which follows does nothing
        self._held_arrow = 0  # Pressed when there are no more snippets: -1 left, 1 right
        self._order_user = ''  # User for whom the order was made
        self._filter: Optional[crud.LabelFilter] = None  # From _full_order to _order
        self._now = ''  # Identifies the annotation session, set when opening a file
        self.c_path: Optional[Path] = None
        self._cwd = Path.home().as_posix()  # Folder in which the dialogs open
        # Of the file as it was last read or saved, to know if someone else has modified it
        self._signature = None
        self._has_version = False  # Previous version saved in the history, for this session
        self._unsaved = False  # Changes that are not in the file yet
        self._save_failed = False  # The last time, and the user knows it
        self._labels_only_here = False  # Typed or edited, and not in an annotation file yet

        self.setWindowTitle('INSpECT - Multi-view video annotation tool')
        self.setWindowIcon(QtGui.QIcon(str(GUI_DIR / 'icon.svg')))
        self.setAttribute(Qt.WA_DeleteOnClose)
        splitter = QtWidgets.QSplitter(Qt.Horizontal)
        self.setCentralWidget(splitter)
        # Left
        videos_wdg = QtWidgets.QWidget()
        videos_lyt = QtWidgets.QVBoxLayout(videos_wdg)
        controls_wdg = QtWidgets.QWidget()
        controls_lyt = QtWidgets.QVBoxLayout(controls_wdg)
        top_bar_lyt = QtWidgets.QHBoxLayout()
        self.path_le = QtWidgets.QLineEdit(self)
        self.path_le.setReadOnly(True)  # The text can still be selected and copied
        self.path_le.setPlaceholderText('No annotation file is open')
        self.user_cb = ctrl.UserBox(self)
        self.user_cb.editTextChanged.connect(self.change_user)
        self._last_user = self.user
        self._automatic_user = False  # Chosen by INSpECT, when opening a file
        self.user_cb.lineEdit().editingFinished.connect(self.user_entered)
        self.user_cb.lineEdit().returnPressed.connect(self.user_confirmed)
        self.user_cb.activated.connect(self.confirm_user)
        self.label_editor = LabelEditor(self)
        self.connect_label_editor()
        self.menu_bar = self.create_menu()
        top_bar_lyt.addWidget(self.menu_bar)
        top_bar_lyt.addWidget(ctrl.Separator())
        top_bar_lyt.addWidget(QtWidgets.QLabel('Working on:'))
        top_bar_lyt.addWidget(self.path_le, 3)
        top_bar_lyt.addWidget(ctrl.Separator())
        top_bar_lyt.addWidget(QtWidgets.QLabel('Current user:'))
        top_bar_lyt.addWidget(self.user_cb, 1)
        self.video_tabs = ctrl.MultiVid(self)
        self.player = ctrl.Player(self)
        self.stats = ctrl.Status(self)
        self.stats.remove_filter.connect(self.remove_filter)
        videos_lyt.addLayout(top_bar_lyt)
        videos_lyt.addWidget(self.video_tabs, 1)
        self.console = ctrl.Console(log)
        controls_lyt.addWidget(self.player)
        controls_lyt.addWidget(self.stats)
        controls_lyt.addWidget(self.console, 1)
        # Videos above, controls and messages below. The limit can be moved
        self.left_splitter = ctrl.GripSplitter(Qt.Vertical)
        self.left_splitter.setChildrenCollapsible(False)
        self.left_splitter.addWidget(videos_wdg)
        self.left_splitter.addWidget(controls_wdg)
        self.left_splitter.setStretchFactor(0, 1)
        self.left_splitter.handle(1).setToolTip('Drag to change the size of the videos')
        splitter.addWidget(self.left_splitter)
        # Right
        right_wdg = QtWidgets.QWidget(self)
        right_lyt = QtWidgets.QVBoxLayout(right_wdg)
        self.no_labels = ctrl.NoLabels(self)
        self.no_labels.import_clicked.connect(self.import_labels)
        self.no_labels.open_clicked.connect(self.choose_file)
        self.no_labels.typed.connect(self.use_typed_labels)
        self._panel_area = QtWidgets.QScrollArea()
        self._panel_area.setWidgetResizable(True)
        self._panel_area.setFrameShape(QtWidgets.QFrame.NoFrame)
        self.nav = ctrl.Navigator(self)
        self.nav.previous.connect(partial(self.nav_clicked, -1))
        self.nav.next.connect(partial(self.nav_clicked, 1))
        self.nav.pressed.connect(self.nav_pressed)
        self.nav.released.connect(self.video_tabs.edge.release)
        right_lyt.addWidget(self.no_labels, 1)
        right_lyt.addWidget(self._panel_area, 1)
        right_lyt.addWidget(self.label_editor, 1)
        right_lyt.addWidget(self.nav)
        splitter.addWidget(right_wdg)
        splitter.setStretchFactor(0, 1)
        self.set_categories([])
        self.unsaved_lbl = QtWidgets.QLabel('The last annotations are not saved')
        self.unsaved_lbl.setStyleSheet('background: #c62828; color: white; padding: 2px 8px;')
        self.unsaved_lbl.hide()
        self.statusBar().addPermanentWidget(self.unsaved_lbl)
        # Videos
        self.player.progress.setVisible(self.progress_action.isChecked())
        self.video_reader = VideoReader(self.player.interval)
        self.video_reader.frame_ready.connect(self.video_tabs.set_frame)
        self.video_reader.read_error.connect(log.warning)
        self.video_tabs.camera_changed.connect(self.change_camera)
        self.player.play.connect(self.video_reader.start)
        self.player.stop.connect(self.video_reader.stop)
        self.video_reader.playing_changed.connect(self.player.play_btn.set_playing)
        self.video_reader.position_changed.connect(self.player.progress.set_position)
        self.player.progress.moved.connect(self.video_reader.go_to)
        self.player.prev.connect(self.video_reader.prev_frame)
        self.player.next.connect(self.video_reader.next_frame)
        self.player.speed_adjusted.connect(self.video_reader.change_speed)
        # Shortcuts
        QtGui.QShortcut(QtGui.QKeySequence(Qt.Key_Right), self, partial(self.arrow_pressed, 1))
        QtGui.QShortcut(QtGui.QKeySequence(Qt.Key_Left), self, partial(self.arrow_pressed, -1))
        play_shortcut = QtGui.QShortcut(QtGui.QKeySequence(Qt.Key_Space), self, self.player.toggle)
        play_shortcut.setAutoRepeat(False)  # If the key is held down
        # Cmd on macOS
        QtGui.QShortcut(QtGui.QKeySequence('Ctrl+Right'), self, self.player.next_frame)
        QtGui.QShortcut(QtGui.QKeySequence('Ctrl+Left'), self, self.player.prev_frame)
        QtGui.QShortcut(QtGui.QKeySequence(Qt.Key_PageDown), self, self.video_tabs.next_tab)
        QtGui.QShortcut(QtGui.QKeySequence(Qt.Key_PageUp), self, self.video_tabs.prev_tab)
        # Qt only changes tab with these keys when the tabs have the focus. On macOS, "Meta" is Ctrl
        ctrl_key = 'Meta' if sys.platform == 'darwin' else 'Ctrl'
        QtGui.QShortcut(QtGui.QKeySequence(f'{ctrl_key}+Tab'), self, self.video_tabs.next_tab)
        QtGui.QShortcut(QtGui.QKeySequence(f'{ctrl_key}+Shift+Tab'), self, self.video_tabs.prev_tab)
        for n in range(9):
            QtGui.QShortcut(QtGui.QKeySequence(f'Alt+{n + 1}'), self,
                            partial(self.video_tabs.tabs.setCurrentIndex, n))
        # Open main window, making sure that it fits in the screen
        self.resize(QtCore.QSize(1500, 1000).boundedTo(self.screen().availableSize()))
        self.left_splitter.setSizes([self.height() - 200, 200])
        self.show()

    def create_menu(self) -> QtWidgets.QMenuBar:
        """New functions can be added here"""
        menu_bar = QtWidgets.QMenuBar()
        menu_bar.setNativeMenuBar(False)  # In the window on macOS too
        menu_bar.setSizePolicy(QtWidgets.QSizePolicy.Fixed, QtWidgets.QSizePolicy.Preferred)

        def add(menu, text, shortcut, function):
            """Add a function to a menu. shortcut and function can be None."""
            action = menu.addAction(text)
            if shortcut is not None:
                action.setShortcut(QtGui.QKeySequence(shortcut))
            if function is not None:
                action.triggered.connect(lambda: function())  # Without the "checked" argument
            self.addAction(action)  # The shortcut is also available when the menu is closed
            return action
        menu = menu_bar.addMenu('&File')
        self.import_labels_action = add(menu, '&Import labels from a document...', 'Ctrl+I',
                                        self.import_labels)
        self.new_action = add(menu, '&New annotation file...', 'Ctrl+N', self.new_file)
        self.open_action = add(menu, '&Open an annotation file...', 'Ctrl+O', self.choose_file)
        self.recent_menu = menu.addMenu('&Recent annotation files...')
        menu.aboutToShow.connect(self.fill_recent_menu)  # Also changed by other windows
        menu.addSeparator()
        self.export_action = add(menu, 'Export &annotations...', 'Ctrl+A', self.export_annotations)
        self.export_counts_action = add(menu, 'Export &counts...', 'Ctrl+C', self.export_counts)
        menu.addSeparator()
        self.quit_action = add(menu, '&Quit', 'Ctrl+Q', self.close)
        menu = menu_bar.addMenu('&Edit')
        self.edit_labels_action = add(menu, '&Edit labels', 'Ctrl+E', None)
        self.edit_labels_action.setCheckable(True)
        self.edit_labels_action.toggled.connect(self.edit_labels)
        self.shortcuts_action = add(menu, '&Keyboard shortcuts...', 'Ctrl+Shift+K',
                                    self.choose_shortcuts)
        menu = menu_bar.addMenu('&View')
        self.progress_action = add(menu, '&Progress bar', 'Ctrl+K', None)
        self.progress_action.setCheckable(True)
        self.progress_action.setChecked(settings().value(SHOW_PROGRESS, True, type=bool))
        self.progress_action.toggled.connect(self.show_progress)
        menu = menu_bar.addMenu('&Tools')
        self.filter_action = add(menu, '&Filter snippets by labels...', 'Ctrl+F',
                                 self.choose_filter)
        self.update_action = add(menu, '&Update from a snippets folder...', 'Ctrl+U',
                                 self.update_file)
        self.names_action = add(menu, 'Read &information from the names...', 'Ctrl+J',
                                self.read_names)
        self.restore_action = add(menu, '&Restore a previous version...', 'Ctrl+R',
                                  self.restore_file)
        menu = menu_bar.addMenu('&Help')
        self.help_action = add(menu, 'INSpECT &help', 'F1', self.open_help)
        self.about_action = add(menu, '&About INSpECT', None, self.show_about)
        return menu_bar

    @Slot(bool)
    def show_progress(self, visible: bool):
        """Kept for the next time INSpECT is opened"""
        self.player.progress.setVisible(visible)
        settings().setValue(SHOW_PROGRESS, visible)

    @Slot()
    def fill_recent_menu(self):
        """
        Most recent first, without the file which is open.

        Whether the files still exist is only checked when one is chosen: this could be long for
        the ones on a network drive.
        """
        self.recent_menu.clear()
        paths = [path for path in recent_files() if Path(path) != self.c_path]
        self.recent_menu.setEnabled(len(paths) > 0)
        metrics = self.recent_menu.fontMetrics()
        for ix, path in enumerate(paths):
            text = metrics.elidedText(path, Qt.ElideMiddle, 700).replace('&', '&&')
            action = self.recent_menu.addAction(f'&{ix + 1}  {text}' if ix < 9 else text)
            action.setData(path)
            action.triggered.connect(partial(self.open_recent, path))
        self.recent_menu.addSeparator()
        self.recent_menu.addAction('&Clear this list').triggered.connect(
            lambda: settings().remove(RECENT_FILES))

    def open_recent(self, path: str, *_):
        """Open a file of the list, or propose to remove it from the list if it does not exist."""
        with wait_cursor():
            exists = Path(path).is_file()
        if exists:
            self.stop_editing()
            if self.confirm_losing_labels():
                self.open_file(path)
            return
        Box = QtWidgets.QMessageBox
        text = (f'{path}\n\nThis file was not found. It may have been moved or deleted, or its '
                'drive may not be connected.\n\nRemove it from the recent files?')
        if Box.question(self, 'File not found', text, Box.Yes | Box.No, Box.No) == Box.Yes:
            set_recent_files([other for other in recent_files() if other != path])

    # Menu, and closing the window
    def update_controls(self):
        """Gray out the functions that can not be used yet"""
        has_labels, has_file = len(self.categories) > 0, self._vb is not None
        self.new_action.setEnabled(has_labels)
        self.new_action.setText('&New annotation file...' if has_labels else
                                '&New annotation file (define the labels first)')
        self.edit_labels_action.setEnabled(has_labels or self.is_editing)
        self.filter_action.setEnabled(has_labels and has_file)
        self.shortcuts_action.setEnabled(has_labels and has_file)
        self.export_action.setEnabled(has_labels and has_file)
        self.export_counts_action.setEnabled(has_labels and has_file)
        self.update_action.setEnabled(has_file)
        self.names_action.setEnabled(has_file)
        self.restore_action.setEnabled(has_file)
        self.player.setEnabled(has_file)
        self.nav.setEnabled(has_file)

    @staticmethod
    def open_help():
        """Open the user guide in the browser."""
        QtGui.QDesktopServices.openUrl(QtCore.QUrl(HELP_URL))

    def show_about(self):
        """Version, authors and article to cite."""
        version = about.get_version()
        if not about.is_released(version):
            version += ' (development version, not released yet)'
        QtWidgets.QMessageBox.about(self, 'About INSpECT', (
            '<h3>INSpECT</h3>'
            '<p>Interface for Navigating Spates of video Excerpts and Categorizing Them</p>'
            f'<p><b>Version:</b> {version}<br>'
            f'<b>Authors:</b> {about.get_authors()}<br>'
            '<b>License:</b> MIT<br>'
            f'<b>Website:</b> <a href="{about.REPOSITORY}">{about.REPOSITORY}</a></p>'
            # On a single line, which also makes the window wider
            '<p style="white-space: nowrap">If you use INSpECT in a scientific publication, '
            'please cite '
            f'Fayat et al., 2025, DOI: <a href="https://doi.org/{about.ARTICLE_DOI}">'
            f'{about.ARTICLE_DOI}</a>.</p>'
            f'<p><small>Python {platform.python_version()}, Qt {QtCore.qVersion()}, '
            f'{platform.system()}</small></p>'))

    def closeEvent(self, event: QtGui.QCloseEvent) -> None:
        self.stop_editing()
        if not self.confirm_losing_labels():
            event.ignore()
            return
        if not self.can_leave_file():
            event.ignore()
            return
        self.release_arrow()
        self.video_reader.close()
        self.console.disconnect_logger()
        super().closeEvent(event)

    def can_leave_file(self) -> bool:
        """Save the annotations. If this is not possible, ask whether to continue without them"""
        return self.save_annotations(in_background=True) or self.confirm_losing_annotations()

    def confirm_losing_annotations(self) -> bool:
        """Return True if the user prefers to lose the annotations that could not be saved."""
        Box = QtWidgets.QMessageBox
        return Box.question(
            self, 'Annotations not saved', f'The last annotations could not be saved in '
            f'{self.c_path}.\n\nContinue and lose them?', Box.Yes | Box.No, Box.No) == Box.Yes

    def show_error(self, title: str, error) -> None:
        """Display an error in a window, and in the console where it can be copied."""
        log.error(f'{title}\n{error}')
        QtWidgets.QMessageBox.critical(self, title, str(error))

    # Snippet on display, and navigation
    @property
    def c_seg(self) -> Optional[Segment]:
        """Segment on display"""
        if self._vb is None:
            return None
        return self._vb.segments[self._order[self._c_seg_ix]]

    @property
    def seg_ix(self) -> int:
        """Position of the current segment, in the order in which they are shown"""
        return self._c_seg_ix

    @seg_ix.setter
    def seg_ix(self, value: int):
        if self._vb is None or not 0 <= value < len(self._order):
            return
        self.save_annotations(in_background=True)  # If a previous attempt failed
        self._c_seg_ix = value
        self.stats.c_viewing_lbl.setText(self.c_seg.uid)
        self.show_annotations()
        self.show_filter()
        self.display_segment()

    @Slot()
    def prev_seg(self):
        """Go to the previous snippet."""
        self.move_seg(-1)
        self.video_tabs.edge.release()

    @Slot()
    def next_seg(self):
        """Go to the next snippet."""
        self.move_seg(1)
        self.video_tabs.edge.release()

    def can_move(self, step: int) -> bool:
        """
        Is there another snippet in this direction? step: 1 for the next one, -1 for the previous
        one.
        """
        return 0 <= self.seg_ix + step < len(self._order)

    @Slot(int)
    def nav_pressed(self, step: int):
        """
        Buttons act when they are released, but the warning is displayed as long as they are held
        """
        self._warned_by_press = (self._vb is not None and self.user == self._order_user
                                 and not self.can_move(step))
        if self._warned_by_press:
            self.move_seg(step)

    def nav_clicked(self, step: int):
        """
        A button of the Navigator was released. See nav_pressed for the case without other snippets.
        """
        if not self._warned_by_press:
            self.move_seg(step)
            self.video_tabs.edge.release()
        self._warned_by_press = False

    def arrow_pressed(self, step: int):
        """Also called repeatedly while the key is held down: there is a single warning"""
        if self._held_arrow == step:
            return
        self.release_arrow()
        if self.move_seg(step):
            return
        self._held_arrow = step
        # Only during this time, as all the events of the application go through the filter
        QtWidgets.QApplication.instance().installEventFilter(self)

    def release_arrow(self):
        """The arrow key is not held down anymore: the warning can disappear."""
        if self._held_arrow != 0:
            self._held_arrow = 0
            QtWidgets.QApplication.instance().removeEventFilter(self)
            self.video_tabs.edge.release()

    def eventFilter(self, watched: QtCore.QObject, event: QtCore.QEvent) -> bool:
        if event.type() == QtCore.QEvent.KeyRelease:
            key = Qt.Key_Right if self._held_arrow > 0 else Qt.Key_Left
            if event.key() == key and not event.isAutoRepeat():
                self.release_arrow()
        elif event.type() == QtCore.QEvent.WindowDeactivate:
            self.release_arrow()  # The key will be released in another window
        return False

    def move_seg(self, step: int) -> bool:
        """Return False, with a warning, if there are no more snippets in this direction"""
        if self._vb is None:
            return True
        self._is_active = True
        if self._was_displayed and self.user:
            self.mark_seen()
        if self.order_for_user():
            return True
        if self.can_move(step):
            self.seg_ix += step
            self.video_tabs.edge.hide()
            return True
        which, other = ('last', 'next') if step > 0 else ('first', 'previous')
        filtered = ' that matches the filter' if self._filter is not None else ''
        log.warning(f'This is the {which} snippet{filtered}: there is no {other} one')
        self.video_tabs.warn_edge(step)
        return False

    # Annotation files, and display of the snippets
    @Slot()
    def choose_file(self):
        """Let the user choose an annotation file, and open it."""
        self.stop_editing()
        path, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, 'Choose an annotation file', self._cwd, 'JSON files (*.json)')
        if path != '' and self.confirm_losing_labels():
            self.open_file(path)

    @Slot(str)
    def open_file(self, new_path: str):
        """
        Open an annotation file, instead of the current one. Nothing changes if it is not valid.

        This is also how a file is displayed after creating it or restoring a version.
        """
        # Annotations of the previous file
        self.stop_editing()
        if not self.can_leave_file():
            return
        try:
            if crud.is_version(new_path):
                raise ValueError('This file belongs to the history of an annotation file. To use '
                                 'it, copy it to the folder of the annotation file, with another '
                                 'name')
            signature = crud.file_signature(new_path)
            vb = crud.load_videobase(new_path)
            if len(vb.segments) == 0:
                raise ValueError('There are no segments in this file')
        except (OSError, ValueError) as e:
            self.show_error('Can not open this file', f'{new_path}\n\n{e}')
            return
        categories = vb.get_categories()
        if not categories and self._vb is None:
            # File from the first versions: use the labels that were just typed or imported, if
            # any. They are added to the file when it is saved
            categories = self.categories
        same_file = self.c_path == Path(new_path)
        self._vb = vb
        self.set_unsaved(False)
        self._labels_only_here = False
        self.no_labels.text_edit.clear()
        self._order = self._full_order = np.arange(len(vb.segments))  # Until the user is known
        self._filter = None
        self._c_seg_ix = 0
        self.c_path = Path(new_path)
        self._cwd = self.c_path.parent.as_posix()
        remember_file(self.c_path)
        self.path_le.setText(str(self.c_path))
        self._now = datetime.now().strftime(crud.DATE_FORMAT)
        self._signature = signature
        self._has_version = False
        self._is_active = False
        log.info(f'Annotation file opened: {self.c_path} ({len(vb.segments)} snippets)')
        self.move_old_versions()
        self.set_categories(categories)
        if not same_file:  # Otherwise, a previous version was restored
            self.forget_automatic_user()
        self.choose_single_user()
        self._order = self._full_order = crud.create_order(vb, self.user)
        self._order_user = self.user
        self.update_counts()
        if not categories:
            log.warning('This file has no labels. Type them on the right, or import them from '
                        'a document, to annotate it')
        self.warn_undefined_labels()
        self.seg_ix = 0
        self.player.set_normal_speed()
        # Start with the first camera, ready to be changed with the keyboard
        if not self.video_tabs.shows_all():
            self.video_tabs.tabs.setCurrentIndex(0)
        self.focus_cameras()
        if not self.user:
            log.warning('Choose or enter your user name, at the top of the window, to annotate')
        self.warn_missing_videos()

    def move_old_versions(self):
        """Files of the history that were saved next to the annotation file by a previous version"""
        try:
            n_moved = crud.move_old_versions(self.c_path)
        except OSError as e:  # The file can still be used
            log.warning(f'The history could not be moved to {crud.HISTORY_FOLDER}: {e}')
            return
        if n_moved > 0:
            log.info(f'{n_moved} previous version{"s" * (n_moved > 1)} moved to the folder '
                     f'{crud.HISTORY_FOLDER}')

    @Slot()
    def focus_cameras(self):
        """The keyboard shortcuts can then be used"""
        self.video_tabs.tabs.tabBar().setFocus()

    def warn_missing_videos(self):
        """List the videos that are not found. The file can be used without them."""
        with wait_cursor():
            missing = crud.missing_videos(self._vb, self.c_path)
        if not missing:
            return
        n_total = sum(len(seg.files) for seg in self._vb.segments)
        shown = [f'- {file}' for file in missing[:5]]
        if len(missing) > 5:
            shown.append(f'... and {len(missing) - 5} more')
        message = (f'{len(missing)} of the {n_total} videos of this annotation file were not '
                   'found:\n' + '\n'.join(shown) +
                   '\n\nIf they were moved, use "Tools > Update from a snippets folder" to '
                   'locate them again. The annotations are not affected.')
        log.warning(message)
        QtWidgets.QMessageBox.warning(self, 'Videos not found', message)

    def close_file(self) -> bool:
        """Go back to an empty window. Return False if the annotations could not be saved."""
        self.stop_editing()
        if not self.can_leave_file():
            return False
        self._vb = None
        self.set_unsaved(False)
        self._seen_timer.stop()
        self._was_displayed = False
        self.c_path = None
        self.forget_automatic_user()
        self._order = self._full_order = np.array([], dtype=int)
        self._filter = None
        self._c_seg_ix = 0
        self.video_reader.close()
        self.video_tabs.set_cameras([])
        self.player.set_frame_rate(None)
        self.path_le.clear()
        self.stats.clear()
        self.user_cb.set_users([])
        self.statusBar().clearMessage()
        self.set_categories([])
        return True

    def display_segment(self):
        """Open and play the videos of the current snippet."""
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
        self.video_tabs.set_cameras(self.cameras())
        for error in self.video_reader.open(paths):
            log.warning(f'Can not read {error}')
        self.player.set_frame_rate(self.video_reader.frame_rate)
        self.statusBar().showMessage(' | '.join(errors))
        self.video_reader.start()
        self.wait_before_seen()

    def wait_before_seen(self):
        """
        Snippets that are only displayed for an instant, e.g. to go to another one, are not seen
        """
        self._was_displayed = False
        self._seen_timer.start()

    @Slot()
    def snippet_seen(self):
        """
        The current snippet was displayed for long enough. It is only marked as seen once the user
        has selected a label or changed snippet: opening a file to look at it does not modify it,
        which would be a problem if someone else is using it. The name can also still be the one
        of someone else, or being typed.
        """
        if self._vb is None or self.video_reader.n_frames == 0:  # No video was found
            return
        self._was_displayed = True
        if self.user and self.user == self._order_user and self._is_active:
            self.mark_seen()

    def mark_seen(self):
        """The current user has seen the current snippet. Only saved if this was not known yet."""
        self._was_displayed = False
        if self.categories and crud.mark_seen(self.c_seg, self.user, self._now):
            self.annotations_changed()

    @Slot(int)
    def change_camera(self, camera: int):
        """Another tab was chosen."""
        self.video_reader.camera = camera

    def choose_snippets(self, table: Optional[Dict[str, str]] = None
                        ) -> Optional[Tuple[Path, Reading, Optional[NamePattern]]]:
        """
        Let the user choose a snippets folder, and confirm how the names of the videos are read.
        Return None if it is not valid or cancelled. There is a pattern if the user described the
        names. table: the one of the current file, to read the new snippets like the other ones.
        """
        folder = QtWidgets.QFileDialog.getExistingDirectory(
            self, 'Choose a snippets folder', self._cwd)
        if folder == '':
            return None
        try:
            with wait_cursor():
                names = list(find_videos(Path(folder).resolve()))
                readings = [Reading(guess) for guess in guess_snippets(folder)]
        except InconsistentNames as e:
            log.warning(e)
            single = Reading(single_camera(names))
            # Nothing is chosen for the user if there is no good guess
            readings = [e.closest, single] if e.closest else [single]
            text = '' if e.closest else first_text(min(names), with_camera=True)
        except (OSError, ValueError) as e:
            self.show_error('Can not use this folder', e)
            return None
        else:
            text = ''
        if table and CAMERA in table:
            with suppress(ValueError):
                text = NamePattern(table).to_text()
        dialog = ctrl.SnippetsDialog(names, readings, text, self)
        accepted = dialog.exec()
        reading, pattern = dialog.reading, dialog.pattern
        dialog.deleteLater()
        return (Path(folder), reading, pattern) if accepted else None

    def read_folder(self, folder: Path, reading: Reading) -> Optional[List[Segment]]:
        """
        Read the snippets of a folder. Return None if they are not valid or if the user cancels.
        """
        warnings: List[str] = []
        try:
            with wait_cursor():
                snippets = read_snippets(folder, snippets=reading.snippets, warnings=warnings)
        except (OSError, ValueError) as e:
            self.show_error('Can not use this folder', e)
            return None
        return snippets if not warnings or self.confirm_warnings(warnings) else None

    def confirm_warnings(self, warnings: List[str]) -> bool:
        """Ask whether to use a folder that has problems, but that is not refused."""
        Box = QtWidgets.QMessageBox
        message = '\n\n'.join(warnings) + '\n\nUse this folder anyway?'
        return Box.warning(self, 'Different numbers of frames', message,
                           Box.Yes | Box.No, Box.No) == Box.Yes

    @Slot()
    def new_file(self):
        """Create an annotation file from a snippets folder and open it"""
        self.stop_editing()
        if not self.categories:
            self.show_error('No labels', 'The labels have to be defined first. Type them on the '
                                         'right, or import them from a document.')
            return
        if not self.has_user('It is saved with each annotation.'):
            return
        self._automatic_user = False
        chosen = self.choose_snippets()
        if chosen is None:
            return
        folder, reading, pattern = chosen
        snippets = self.read_folder(folder, reading)
        if snippets is None:
            return
        target, _ = QtWidgets.QFileDialog.getSaveFileName(
            self, 'Save the annotation file as',
            str(default_annotation_path(folder)), 'JSON files (*.json)')
        if target == '':
            return
        unmatched = read_fields(snippets, pattern) if pattern is not None else []
        # The dialog asks before replacing a file, but only knows about the name as typed
        has_suffix = target.lower().endswith('.json')
        try:
            path = write_annotation_file(
                snippets, self.categories, target if has_suffix else f'{target}.json', has_suffix,
                pattern.table() if pattern is not None else None)
        except (OSError, ValueError) as e:
            self.show_error('Can not create the annotation file', e)
            return
        self.open_file(str(path))
        if unmatched:
            log.warning(describe_unmatched(pattern, unmatched, len(snippets)))
        if self.c_path == Path(path) and (pattern is None or not pattern.fields):
            log.info('Optional: to save the date, the subject... of each snippet, use "Tools > '
                     'Read information from the names"')

    @Slot()
    def update_file(self):
        """Add the new snippets of a folder to the current file, and locate the videos again"""
        if self._vb is None or not self.save_annotations():
            return
        chosen = self.choose_snippets(self._vb.name_pattern)
        if chosen is None:
            return
        folder, reading, pattern = chosen
        n_before = len(self._vb.segments)
        snippets = self.read_folder(folder, reading)
        if snippets is None:
            return
        self.remove_filter()  # It would hide the new snippets
        try:
            update = update_from_snippets(self._vb, snippets, self.c_path.parent)
        except ValueError as e:
            self.show_error('Can not use this folder', e)
            return
        # The new snippets are the next ones without annotations. This comes before the functions
        # that can display a window: the order can then change, if a user name was being typed
        new = np.random.permutation(np.arange(n_before, len(self._vb.segments)))
        self._order = self._full_order = np.insert(self._order, self._c_seg_ix + 1, new)
        new_table = pattern is not None and pattern.table() != self._vb.name_pattern
        if new_table:  # Also for the other snippets
            self.report_names(pattern, apply_pattern(self._vb, pattern))
        elif update.added:
            self.read_new_names(self._vb.segments[n_before:])
        if new_table or update.added or update.moved:
            self._unsaved = True
            self._has_version = False  # To be able to go back to just before the update
            self.save_annotations()
        self.update_counts()
        if update.moved:
            self.display_segment()
        elif new_table:
            self.video_tabs.rename_cameras(self.cameras())

    # Exports
    @Slot()
    def export_annotations(self):
        """Function of the menu."""
        self.export('annotations', export_annotations)

    @Slot()
    def export_counts(self):
        """Function of the menu."""
        self.export('counts', export_counts)

    def export(self, name: str, function: Callable[[VideoBase, str, Path], None]):
        """
        Let the user choose a spreadsheet, and save the labels of the current user with a function
        """
        if self._vb is None or not self.has_user('Only the labels of this user are exported.'):
            return
        # Users can have any name
        user = ''.join(c if c.isalnum() or c in ' -_.' else '_' for c in self.user)
        proposed = self.c_path.with_name(f'{self.c_path.stem}_{user}_{name}.xlsx')
        path, _ = QtWidgets.QFileDialog.getSaveFileName(
            self, f'Export the {name}', str(proposed), 'Spreadsheet (*.xlsx)')
        if path == '':
            return
        # The dialog asks before replacing a file, but only knows about the name as typed
        target = path if path.lower().endswith('.xlsx') else f'{path}.xlsx'
        if target != path and Path(target).exists():
            self.show_error(f'Can not export the {name}', f'{target} already exists')
            return
        try:
            with wait_cursor():
                function(self._vb, self.user, Path(target))
        except (OSError, ValueError) as e:  # E.g. it is open in Excel
            self.show_error(f'Can not export the {name}', e)
            return
        n_seen = sum(self._vb.segments_seen_by(self.user))
        log.info(f'Exported the {name} of {self.user} ({n_seen} / {len(self._vb.segments)} '
                 f'snippets seen): {target}')

    # Information in the names of the videos
    @Slot()
    def read_names(self):
        """
        Let the user describe the names of the videos, and save the information that they contain
        """
        if self._vb is None or not self.save_annotations():
            return
        names = [segment_names(seg) for seg in self._vb.segments]
        dialog = ctrl.NamePatternDialog(names, self.names_text(), self)
        if dialog.exec():
            self.apply_names(dialog.pattern)
        dialog.deleteLater()

    @Slot(object)
    def apply_names(self, pattern: NamePattern):
        """Save the information found in the names of the videos"""
        if self._vb is None or not self.save_annotations():
            return
        unmatched = apply_pattern(self._vb, pattern)
        self._unsaved = True
        self._has_version = False  # To be able to cancel
        self.save_annotations()
        self.report_names(pattern, unmatched)
        self.video_tabs.rename_cameras(self.cameras())
        self.focus_cameras()  # The shortcuts of the labels can be used again

    def report_names(self, pattern: NamePattern, unmatched: List[str]):
        """Write in the console what was found in the names."""
        n_total = len(self._vb.segments)
        if pattern.fields:
            log.info(f'Information read from {n_total - len(unmatched)} of the {n_total} names: '
                     f'{", ".join(pattern.fields)}')
        if unmatched:
            log.warning(describe_unmatched(pattern, unmatched, n_total))

    def cameras(self) -> List[str]:
        """Names of the tabs"""
        return segment_cameras(self.c_seg, self._vb.name_pattern)

    def names_text(self) -> str:
        """Table of the annotation file, or one to fill with the name of the current snippet"""
        if self._vb.name_pattern:
            try:
                return NamePattern(self._vb.name_pattern).to_text()
            except ValueError as e:  # The file was edited by hand
                log.warning(f'The description of the names in this file is not valid. {e}')
        return first_text(segment_names(self.c_seg).snippet)

    def read_new_names(self, segments: List[Segment]):
        """
        Read the information in the names of new snippets, if the names were already described.
        """
        try:
            unmatched = read_new_segments(self._vb, segments)
        except ValueError as e:
            log.warning(f'The description of the names in this file is not valid. {e}')
            return
        if unmatched:
            pattern = NamePattern(self._vb.name_pattern)
            log.warning(describe_unmatched(pattern, unmatched, len(segments)))

    # History
    @Slot()
    def restore_file(self):
        """Let the user go back to a version of the history of the current file"""
        if self._vb is None or not self.save_annotations():
            return
        choices = {}
        for version in reversed(crud.list_versions(self.c_path)):
            try:
                seen = crud.load_videobase(version).segments_have_annotations()
            except (OSError, ValueError):  # Damaged
                continue
            date = crud.version_date(version).strftime('%Y-%m-%d %H:%M:%S')
            text = f'{date}: {sum(seen)} / {len(seen)} snippets seen'
            while text in choices:  # Same second
                text += ' '
            choices[text] = version
        if not choices:
            log.info(f'{self.c_path.name} has no previous version')
            return
        # Saving something else now could delete the oldest versions of the list
        waits = self._seen_timer.isActive()
        self._seen_timer.stop()
        choice, accepted = QtWidgets.QInputDialog.getItem(
            self, 'Restore a previous version',
            f'Version of {self.c_path.name} to restore, from the newest to the oldest.\n'
            'The current version is added to this list, so that you can go back to it.',
            list(choices), 0, False)
        if waits:
            self._seen_timer.start()
        if not accepted:
            return
        try:
            crud.restore_version(self.c_path, choices[choice])
        except (OSError, ValueError) as e:
            self.show_error('Can not restore this version', e)
            return
        log.info(f'Version restored: {choice}')
        uid = self.c_seg.uid
        self.open_file(str(self.c_path))
        # Stay on the same snippet
        shown = [self._vb.segments[ix].uid for ix in self._order]
        if uid in shown:
            self.seg_ix = shown.index(uid)

    # Filter
    @Slot()
    def choose_filter(self):
        """Let the user choose which snippets to show, from their labels"""
        if self._vb is None or not self.categories:
            return
        if not self.has_user('The filter uses the labels of the current user.'):
            return
        self.order_for_user(stay=True)
        dialog = ctrl.FilterDialog(self.categories, lambda f: len(self.matching_segments(f)),
                                   self._filter, self)
        if dialog.exec():
            self.apply_filter(dialog.filter())
        dialog.deleteLater()

    def matching_segments(self, label_filter: crud.LabelFilter) -> List[int]:
        """Indexes of the segments that match a filter, for the current user."""
        return crud.filter_segments(self._vb, self.categories, self.user, label_filter)

    def apply_filter(self, label_filter: crud.LabelFilter):
        """Only show the snippets that match the filter. Nothing changes if there are none"""
        matching = self.matching_segments(label_filter)
        if not matching:
            log.warning(f'No snippet matches: {label_filter.describe()}')
            return
        self._filter = label_filter
        log.info(f'Filter: {len(matching)} snippets match: {label_filter.describe()}')
        self.change_order(self._full_order[np.isin(self._full_order, matching)])

    @Slot()
    def remove_filter(self):
        """Show all the snippets again. The one on display stays."""
        if self._filter is not None:
            self._filter = None
            log.info('Filter removed: all the snippets are shown')
            self.change_order(self._full_order)

    def change_order(self, order: np.ndarray):
        """Stay on the same snippet if possible"""
        current = self._order[self._c_seg_ix]
        self._order = order
        position = np.flatnonzero(order == current)
        if len(position) == 0:
            self.seg_ix = 0
        else:  # Without restarting the videos
            self._c_seg_ix = int(position[0])
            self.show_filter()

    def show_filter(self):
        """Update the text of the filter, which includes the position of the snippet."""
        if self._filter is None:
            self.stats.set_filter('')
        else:
            self.stats.set_filter(f'Filter: {self._c_seg_ix + 1} / {len(self._order)}, '
                                  f'{self._filter.describe()}')

    # Users
    @property
    def user(self) -> str:
        """Name of the current user, as it is saved in the annotations"""
        return normalize_user(self.user_cb.currentText())

    def choose_single_user(self):
        """
        When opening a file with a single user, choose this user if there is no name yet.

        A name that was not chosen by the user of the application is not kept for other files.
        """
        users = self._vb.get_users()
        if len(users) == 1 and (not self.user or self._automatic_user):
            self.user_cb.setEditText(users[0])
            self._automatic_user = True
            log.warning(f'Current user: {users[0]}, the only one in this file. Change it, at the '
                        'top of the window, if you are someone else')

    def forget_automatic_user(self):
        """The name that INSpECT chose for a file is not used for another one"""
        if self._automatic_user:
            self.user_cb.setEditText('')

    def has_user(self, reason: str) -> bool:
        """Ask for a user name if there is none"""
        if self.user:
            return True
        self.show_error('No user name', 'Enter your user name first, at the top of the window '
                                        f'("Current user"). {reason}')
        self.user_cb.setFocus()
        return False

    @Slot()
    def confirm_user(self):
        """
        A name was chosen in the list, even if it is the same. Qt also calls this function when the
        field loses the focus, if the name that was typed is in the list: see user_entered.
        """
        self._automatic_user = False
        if self.user_cb.lineEdit().hasFocus():
            self.order_for_user()
            self.focus_cameras()
        else:
            self.order_for_user(stay=True)

    @Slot()
    def user_entered(self):
        """
        The field of the user name has lost the focus. This can be because of a click on a label:
        it is for the snippet which is on display, that must not change now.
        """
        self.user_cb.setEditText(self.user)  # As it is saved
        self.order_for_user(stay=True)

    @Slot()
    def user_confirmed(self):
        """Enter was pressed after typing a name"""
        self.order_for_user()
        # Otherwise, the shortcuts of the labels would be typed in the name
        self.focus_cameras()

    def order_for_user(self, stay: bool = False) -> bool:
        """
        Show the snippets that the current user has not seen first, if the user has changed.

        The current snippet stays on display if it is one of them, or if `stay` is True. Return
        True if it has changed.
        Not done for each letter of the name, as another snippet could be displayed each time.
        """
        if self._vb is None or self.user == self._order_user:
            return False
        self._order_user = self.user
        current = self._order[self._c_seg_ix]
        seen = self._vb.segments_seen_by(self.user)
        self._order = self._full_order = crud.create_order(self._vb, self.user)
        if seen[current] and not all(seen) and not stay:
            self.seg_ix = 0
            return True
        others = self._order[self._order != current]
        self._order = self._full_order = np.insert(others, 0, current)
        self._c_seg_ix = 0
        if not self._was_displayed:  # Otherwise, the user has already had time to see it
            self.wait_before_seen()
        return False

    @Slot()
    def change_user(self):
        """
        The user name has changed, maybe because of a single letter while it is being typed.

        The labels and the counts are immediately the ones of this user, but the order of the
        snippets only changes when the name is complete, see order_for_user.
        """
        if self.user == self._last_user:  # Only the case has changed
            return
        self._last_user = self.user
        self._automatic_user = False
        self._is_active = False  # E.g. only to look at the labels of someone else
        self.remove_filter()  # It depends on the annotations of the user
        self.show_annotations()
        self.set_shortcuts()
        if self._vb is not None:
            self.update_counts()

    # Annotations of the snippet on display, and saving the file
    @Slot()
    def show_annotations(self):
        """Tick the labels that the current user gave to the current segment"""
        # Annotations need a snippet and a user
        self.panel.setEnabled(self.c_seg is not None and self.user != '')
        if self.c_seg is not None:
            full = crud.missing_categories(self.categories)
            labels = self.c_seg.user_labels(self.user)
            self.panel.set_checked([full.get(label, label) for label in labels])

    @Slot(str, bool)
    def new_annotation(self, label: str, checked: bool):
        """A label was selected or unselected by the current user, for the snippet on display."""
        if self.c_seg is None:
            return
        self._is_active = True
        crud.add_categories(self._vb, self.categories)
        if checked:
            crud.create_annotation(self.c_seg, self.user, self._now, label)
        else:
            crud.remove_annotation(self.c_seg, self.user, label)
        self.annotations_changed()

    def annotations_changed(self):
        """Save the file, and update what is displayed below the videos."""
        self._unsaved = True
        self.save_annotations(in_background=True)
        self.update_counts()

    def update_counts(self):
        """Number of snippets seen and labeled by the current user, and list of the users"""
        n_total = len(self._vb.segments)
        if self.user:
            self.stats.set_counts(n_total, sum(self._vb.segments_seen_by(self.user)),
                                  sum(self._vb.segments_labeled_by(self.user)))
        else:
            self.stats.set_counts(n_total)
        self.user_cb.set_users(self._vb.get_users())

    def save_annotations(self, in_background: bool = False) -> bool:
        """
        Save the annotations if needed. Return False if it was not possible.

        in_background: the user did not ask for something that needs the file to be saved. If it
        fails several times in a row, there is only one window with the error. There will be other
        attempts, and a message stays at the bottom of the window until one of them works.
        """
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
                remember_file(path)
                self._has_version = True  # This file only contains the current session
                self.path_le.setText(str(path))
                self.show_error('Annotations saved in another file',
                                f'{other.name} was modified by another program or user since you '
                                f'opened it. To keep both, your annotations are now saved in '
                                f'{path.name}, in the same folder.')
            else:
                if not self._has_version and signature is not None:
                    version = crud.save_version(self.c_path)
                    log.info('Previous version saved in the history: '
                             f'{crud.HISTORY_FOLDER}/{version.name}')
                    self._has_version = True
                crud.save_json(self._vb, self.c_path)
            self._signature = crud.file_signature(self.c_path)
        except OSError as e:
            if not in_background or not self._save_failed:
                self.show_error('Annotations not saved', (
                    f'{e}\n\nCheck that the folder still exists, that you can write in it and that '
                    'the disk is not full. You can continue: INSpECT tries again at each change.'))
            self._save_failed = True
            self.unsaved_lbl.show()
            return False
        if self._save_failed:
            log.info('The annotations are saved again')
        self.set_unsaved(False)
        return True

    def set_unsaved(self, unsaved: bool):
        """Are there changes that are not in the file? Hides the red message if there are none."""
        self._unsaved = unsaved
        if not unsaved:
            self._save_failed = False
            self.unsaved_lbl.hide()

    # Labels
    def set_categories(self, categories: List[Category]):
        """Display these labels"""
        self.categories = categories
        self.panel = ctrl.LabelPanel(categories)
        self.panel.label_toggled.connect(self.new_annotation)
        self._panel_area.setWidget(self.panel)  # Deletes the previous one
        self._panel_area.setMinimumWidth(self.panel.sizeHint().width() + 20)
        self.show_label_widgets()
        self.update_controls()
        self.show_annotations()
        self.set_shortcuts()

    @property
    def is_editing(self) -> bool:
        """The labels are being edited, instead of being used to annotate"""
        return self.edit_labels_action.isChecked()

    def show_label_widgets(self):
        """
        Choose what is displayed on the right: the labels to annotate, their editor, or the field to
        type them if there are none.
        """
        has_labels = len(self.categories) > 0
        self._panel_area.setVisible(has_labels and not self.is_editing)
        self.no_labels.setVisible(not has_labels and not self.is_editing)
        self.label_editor.setVisible(self.is_editing)

    # Keyboard shortcuts of the labels
    def set_shortcuts(self):
        """Activate the shortcuts of the current user, in the current file"""
        for shortcut in self._label_shortcuts:
            shortcut.setEnabled(False)
            shortcut.deleteLater()
        self._label_shortcuts = []
        active = {}
        reserved = self.reserved_keys()
        shortcuts = {} if self._vb is None else self._vb.user_shortcuts(self.user)
        for full_label, key in shortcuts.items():
            button = self.panel.button(full_label)
            key = ctrl.simplify_key(key)
            # With the same key twice, none of them would work
            if button is None or key in active.values() or key in reserved:
                continue
            shortcut = QtGui.QShortcut(QtGui.QKeySequence(key), self)
            shortcut.setAutoRepeat(False)  # If the key is held down
            shortcut.setEnabled(not self.is_editing)
            shortcut.activated.connect(button.click)  # Does nothing if it is disabled
            self._label_shortcuts.append(shortcut)
            active[full_label] = key
        self.panel.show_shortcuts(active)

    def reserved_keys(self) -> Set[str]:
        """Keys that are used by the other functions"""
        others = [shortcut.key() for shortcut in self.findChildren(QtGui.QShortcut)
                  if shortcut not in self._label_shortcuts and shortcut.isEnabled()]
        others += [action.shortcut() for action in self.actions()]
        return {key.toString() for key in others if not key.isEmpty()}

    @Slot()
    def choose_shortcuts(self):
        """Let the current user choose the keys of the labels."""
        if self._vb is None or not self.categories:
            return
        if not self.has_user('Each user has their own shortcuts.'):
            return
        current = self._vb.user_shortcuts(self.user)
        dialog = ctrl.ShortcutDialog(self.categories, current, self.reserved_keys(), self)
        dialog.setWindowTitle(f'Keyboard shortcuts of {self.user}')
        if dialog.exec() and dialog.shortcuts != current:
            self._vb.set_user_shortcuts(self.user, dialog.shortcuts)
            self.set_shortcuts()
            self.update_counts()
            self._unsaved = True
            self.save_annotations()
            log.info(f'Keyboard shortcuts of {self.user} saved: {len(dialog.shortcuts)} labels')
        dialog.deleteLater()

    def warn_undefined_labels(self):
        """Tell that some annotations use labels that are not in the project. They are kept."""
        undefined = crud.undefined_labels(self._vb, self.categories)
        if undefined:
            log.warning('Some annotations are not displayed, because their labels are not defined '
                        f'in this project: {", ".join(undefined)}')

    @Slot()
    def import_labels(self):
        """Let the user choose a document, and use its labels"""
        self.stop_editing()
        patterns = ' '.join(f'*{suffix}' for suffix in DOCUMENT_SUFFIXES)
        source, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, 'Choose the document with your labels', self._cwd,
            f'Documents ({patterns})')
        if source == '':
            return
        try:
            categories = read_labels(source)
        except (OSError, ValueError) as e:
            self.show_error('Can not import the labels', e)
            return
        if self._vb is not None and self.categories:
            # The labels of a project are only changed with the label editor
            if not self.confirm_new_project() or not self.close_file():
                return
        elif not self.confirm_losing_labels():
            return
        self._cwd = Path(source).parent.as_posix()
        self.use_labels(categories, f'imported from {source}')

    @Slot(list)
    def use_typed_labels(self, categories: List[Category]):
        """
        The labels were typed on the right. They are not saved anywhere yet, unless a file is open.
        """
        self.use_labels(categories, 'defined')
        self._labels_only_here = self._vb is None

    def use_labels(self, categories: List[Category], origin: str):
        """For a new project, or for the current file if it has none"""
        n_labels = sum(len(cat.labels) for cat in categories)
        log.info(f'Labels {origin}: {n_labels} labels, {len(categories)} categories')
        self.no_labels.text_edit.clear()
        self._labels_only_here = False
        if self._vb is None:
            self.set_categories(categories)
            log.info('Next step: "File > New annotation file"')
            return
        # The file is open but has no labels, as the ones of the first versions
        self.set_categories(categories)
        self._unsaved = True
        self.save_annotations()
        self.warn_undefined_labels()

    def confirm_losing_labels(self) -> bool:
        """Labels that were typed are only saved with an annotation file"""
        if not self._labels_only_here and not self.no_labels.has_text():
            return True
        Box = QtWidgets.QMessageBox
        return Box.question(
            self, 'Labels not saved', 'The labels that you have typed or edited are not saved: '
            'this is done when you create an annotation file, with "File > New annotation '
            'file".\n\nContinue and lose these labels?', Box.Yes | Box.No, Box.No) == Box.Yes

    def confirm_new_project(self) -> bool:
        """Ask whether to close the current file, to start a project with other labels."""
        box = QtWidgets.QMessageBox(self)
        box.setWindowTitle('Start a new project?')
        box.setText(f'{self.c_path.name} is open, and already has its own labels.\n\n'
                    'Do you want to close it and start a new project with the labels of this '
                    'document? The annotations are already saved.\n\n'
                    'To change the labels of the current project, use "Edit > Edit labels" '
                    'instead.')
        new = box.addButton('Start a new project', QtWidgets.QMessageBox.AcceptRole)
        box.setDefaultButton(box.addButton(QtWidgets.QMessageBox.Cancel))
        box.exec()
        return box.clickedButton() == new

    # Editing the labels
    @Slot(bool)
    def edit_labels(self, start: bool):
        """Replace the labels by their editor, or go back to the annotation"""
        if start:
            self.show_label_widgets()
            first = self.categories[0].name if self.categories else ''
            self.label_editor.show_categories(self.categories, (first, ''))
        else:
            self.label_editor.finish_field()  # Name being typed
            self.show_label_widgets()
            self.focus_cameras()
        self.set_shortcuts()
        self.update_controls()

    def stop_editing(self):
        """Before using other labels"""
        self.edit_labels_action.setChecked(False)

    def connect_label_editor(self):
        """
        Connect the changes that the user asks for to the functions of core/crud.py.

        All of them go through change_labels, which also saves the file and updates the interface.
        The ones that need a confirmation have their own function.
        """
        editor = self.label_editor
        editor.add_category.connect(lambda name: self.change_labels(
            lambda: crud.create_category(self.categories, name), (name, '')))
        editor.add_label.connect(lambda category, label: self.change_labels(
            lambda: crud.create_label(self.categories, category, label), (category, label)))
        editor.rename_category.connect(lambda old, new: self.change_labels(
            lambda: crud.rename_category(self.categories, self._vb, old, new), (new, '')))
        editor.rename_label.connect(lambda category, old, new: self.change_labels(
            lambda: crud.rename_label(self.categories, self._vb, category, old, new),
            (category, new)))
        editor.move_category.connect(lambda name, position: self.change_labels(
            lambda: crud.move_category(self.categories, name, position), (name, '')))
        editor.move_label.connect(lambda category, label, position: self.change_labels(
            lambda: crud.move_label(self.categories, category, label, position),
            (category, label)))
        editor.change_category.connect(self.change_category)
        editor.done.connect(self.stop_editing)
        editor.delete_category.connect(self.delete_category)
        editor.delete_label.connect(self.delete_label)

    def change_labels(self, change: Callable, select: Tuple[str, str], delete: bool = False):
        """
        Make a change to the labels and to the annotations, and save them.

        Parameters
        ----------
        change: function
            Function without arguments which makes the change. Raises a ValueError if not possible
        select: tuple of str
            Category and label to select in the label editor afterwards
        delete: bool
            Save the current version in the history, to be able to go back to it
        """
        if self._vb is not None:
            # In the files of the first versions, annotations have no category. Add it before a
            # change that could make them ambiguous, e.g. the same label in another category
            crud.add_categories(self._vb, self.categories)
        try:
            change()
        except ValueError as e:
            self.show_error('Can not make this change', e)
            return
        if self._filter is not None:
            existing = {full for cat in self.categories for full in cat.full_labels()}
            if not existing.issuperset(self._filter.labels):
                self.remove_filter()
        self.set_categories(self.categories)
        self.label_editor.show_categories(self.categories, select)
        self._labels_only_here = self._vb is None and len(self.categories) > 0
        if self._vb is not None:
            self._unsaved = True
            if delete:
                self._has_version = False
            self.save_annotations()
            self.update_counts()

    def change_category(self, category: str, label: str, new_category: str, position: int):
        """Move a label to another category, after a confirmation if it is already used."""
        full_label, new_full_label = f'{category} - {label}', f'{new_category} - {label}'
        exists = label in crud.find_category(self.categories, new_category)[1].labels
        n_snippets = self.count_snippets([full_label])
        if n_snippets > 0 and not exists:  # Otherwise, only an error is displayed
            Box = QtWidgets.QMessageBox
            text = (f'Move "{label}" from "{category}" to "{new_category}"?\n\nThe category is a '
                    f'part of the name: "{full_label}" becomes "{new_full_label}" in the '
                    f'annotations of {n_snippets} snippet{"s" * (n_snippets > 1)}, for all the '
                    'users.')
            if Box.question(self, 'Move to another category', text, Box.Yes | Box.No,
                            Box.No) != Box.Yes:
                return
        self.change_labels(lambda: crud.change_category(
            self.categories, self._vb, category, label, new_category, position),
            (new_category, label))

    def count_snippets(self, full_labels: List[str]) -> int:
        """Snippets with at least one of these labels, for all the users"""
        if self._vb is not None:
            crud.add_categories(self._vb, self.categories)
        return crud.count_snippets(self._vb, full_labels)

    def delete_label(self, category: str, label: str):
        """Delete a label and its annotations, after a confirmation."""
        full_label = f'{category} - {label}'
        if self.confirm_delete(f'the label "{full_label}"', [full_label]):
            self.change_labels(
                lambda: crud.delete_label(self.categories, self._vb, category, label),
                (category, ''), delete=True)

    def delete_category(self, category: str):
        """Delete a category, its labels and their annotations, after a confirmation."""
        cat = crud.find_category(self.categories, category)[1]
        if self.confirm_delete(f'the category "{category}" and its {len(cat.labels)} labels',
                               cat.full_labels()):
            self.change_labels(
                lambda: crud.delete_category(self.categories, self._vb, category), ('', ''),
                delete=True)

    def confirm_delete(self, what: str, full_labels: List[str]) -> bool:
        """Ask for a confirmation. what: text that describes what is deleted."""
        n_snippets = self.count_snippets(full_labels)
        text = f'Delete {what}?'
        if n_snippets > 0:
            text += (f'\n\nThis also removes the annotations of {n_snippets} snippet'
                     f'{"s" * (n_snippets > 1)}, for all the users. To cancel afterwards, use '
                     '"Tools > Restore a previous version".')
        Box = QtWidgets.QMessageBox
        return Box.question(self, 'Delete', text, Box.Yes | Box.No,
                            Box.No) == Box.Yes

    def get_labels_ticked(self) -> List[str]:
        """Return the full labels ("category - label") that are currently ticked."""
        return [label for group in self.panel.groups.values() for label in group.checked_labels()]


def settings() -> QtCore.QSettings:
    """Preferences for the display, on this computer and for this account"""
    return QtCore.QSettings(QtCore.QSettings.IniFormat, QtCore.QSettings.UserScope,
                            'TheSpatialBrain', 'INSpECT')


def recent_files() -> List[str]:
    """Annotation files, starting with the last one that was opened"""
    paths = settings().value(RECENT_FILES)
    # Qt does not return a list if there are less than two of them
    return [paths] if isinstance(paths, str) else list(paths or [])


def set_recent_files(paths: List[str]):
    """Replace the list. Only the first ones are kept."""
    settings().setValue(RECENT_FILES, paths[:MAX_RECENT])


def remember_file(path: Path):
    """Put a file at the beginning of the list."""
    new = str(path.absolute())
    set_recent_files([new] + [other for other in recent_files() if Path(other) != Path(new)])


def show_qt_message(message_type: QtCore.QtMsgType, context, message: str):
    """Messages of Qt are written in the terminal, as usual, except the ones that are useless"""
    if message.strip() not in HIDDEN_QT_MESSAGES and sys.stderr is not None:
        print(QtCore.qFormatLogMessage(message_type, context, message), file=sys.stderr)


def show_exception(exception_type, exception, traceback):
    """Without this, unexpected errors would only be visible in the terminal"""
    sys.__excepthook__(exception_type, exception, traceback)
    log.error(f'Unexpected problem: {exception_type.__name__}: {exception}\n'
              f'The details are in the terminal. Please report it: {about.REPOSITORY}/issues')


def main(argv: Optional[List[str]] = None) -> int:
    """Open the window, and wait until it is closed. Return the exit code of the program."""
    parser = argparse.ArgumentParser(
        prog='INSpECT',
        description='Interface for Navigating Spates of video Excerpts and Categorizing Them')
    parser.parse_args(argv)
    QtCore.qInstallMessageHandler(show_qt_message)
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv[:1])
    w = UI()  # noqa: F841
    sys.excepthook = show_exception
    try:
        return app.exec()
    finally:
        QtCore.qInstallMessageHandler(None)  # Not while Python is closing


if __name__ == '__main__':
    sys.exit(main())
