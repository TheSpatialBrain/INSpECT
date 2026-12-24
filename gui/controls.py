import logging
from functools import partial
from pathlib import Path
from typing import Iterable, List, NamedTuple, Optional
import numpy as np
from PySide6 import QtWidgets, QtCore, QtGui
from PySide6.QtGui import QImage, QPainter
from PySide6.QtCore import QRectF, Slot, Signal
from core.crud import find_category
from core.models import Category


class VideoTab(QtWidgets.QWidget):

    def __init__(self, parent: Optional[QtWidgets.QWidget] = None) -> None:
        super().__init__(parent)
        main_lyt = QtWidgets.QVBoxLayout(self)
        self.display = Display(self)
        main_lyt.addWidget(self.display)
        self.setMinimumWidth(480)

    def on_new_image(self, image: QImage):
        self.display.on_image_received(image)


class Display(QtWidgets.QGraphicsView):
    def __init__(self, parent: Optional[QtWidgets.QWidget] = None):
        super().__init__(parent)
        self.__scene = CustomGraphicsScene(self)
        self.setScene(self.__scene)

    def on_image_received(self, image: QImage):
        self.__scene.set_image(image)
        self.update()


class CustomGraphicsScene(QtWidgets.QGraphicsScene):
    def __init__(self, parent: Display = None):
        super().__init__(parent)
        self.__parent = parent
        self.__image = QImage()

    def set_image(self, image: QImage):
        self.__image = image
        self.update()

    def drawBackground(self, painter: QPainter, rect: QRectF):
        # Display size
        display_width = self.__parent.width()
        display_height = self.__parent.height()

        # Image size
        image_width = self.__image.width()
        image_height = self.__image.height()

        # Return if we don't have an image yet
        if image_width == 0 or image_height == 0:
            return

        # Calculate aspect ratio of display
        ratio1 = display_width / display_height
        # Calculate aspect ratio of image
        ratio2 = image_width / image_height

        if ratio1 > ratio2:
            # The height with must fit to the display height.So h remains and w must be scaled down
            image_width = display_height * ratio2
            image_height = display_height
        else:
            # The image with must fit to the display width. So w remains and h must be scaled down
            image_width = display_width
            image_height = display_width / ratio2

        image_pos_x = -1.0 * (image_width / 2.0)
        image_pox_y = -1.0 * (image_height / 2.0)

        # Remove digits after point
        image_pos_x = int(image_pos_x)
        image_pox_y = int(image_pox_y)

        rect = QRectF(image_pos_x, image_pox_y, image_width, image_height)

        painter.drawImage(rect, self.__image)


class MultiVid(QtWidgets.QWidget):
    """One tab per camera"""
    camera_changed = Signal(int)

    def __init__(self, parent: Optional[QtWidgets.QWidget] = None) -> None:
        super().__init__(parent)
        lyt = QtWidgets.QHBoxLayout(self)
        self.tabs = QtWidgets.QTabWidget(self)
        self.tabs.currentChanged.connect(self.camera_changed)
        lyt.addWidget(self.tabs)
        self.setMinimumSize(480, 360)

    def set_cameras(self, names: List[str]):
        "Create one tab per camera, and remove the images of the previous snippet"
        while self.tabs.count() > len(names):
            tab = self.tabs.widget(self.tabs.count() - 1)
            self.tabs.removeTab(self.tabs.count() - 1)
            tab.deleteLater()
        while self.tabs.count() < len(names):
            self.tabs.addTab(VideoTab(self), '')
        for ix, name in enumerate(names):
            self.tabs.setTabText(ix, name.replace('&', '&&'))  # Otherwise, defines a shortcut
            self.tabs.widget(ix).on_new_image(QImage())

    def move_tab(self, step: int):
        if self.tabs.count() > 0:
            self.tabs.setCurrentIndex((self.tabs.currentIndex() + step) % self.tabs.count())

    def prev_tab(self):
        self.move_tab(-1)

    def next_tab(self):
        self.move_tab(1)

    @staticmethod
    def np_to_qimage(np_img: np.ndarray) -> QImage:
        height, width, channels = np_img.shape
        image = QImage(np_img.data, width, height, channels * width, QImage.Format_RGB888)
        return image.copy()  # The original one does not own its data

    @Slot(int, object)
    def set_frame(self, camera: int, frame: np.ndarray):
        self.tabs.widget(camera).on_new_image(self.np_to_qimage(frame))


class Player(QtWidgets.QWidget):
    play = Signal()
    stop = Signal()
    prev = Signal()
    next = Signal()
    speed_adjusted = Signal(int)

    def __init__(self, parent: Optional[QtWidgets.QWidget] = None) -> None:
        super().__init__(parent)
        self.play_btn = QtWidgets.QPushButton('&Play')
        self.stop_btn = QtWidgets.QPushButton('&Stop')
        self.speed_sl = QtWidgets.QSlider(QtCore.Qt.Horizontal)
        self.speed_sl.setRange(-500, -5)  # Large value = large interval = slow speed
        self.speed_sl.setSingleStep(1)
        self.speed_sl.setValue(-30)
        self.prev_frame_btn = QtWidgets.QPushButton('&Backward')
        self.next_frame_btn = QtWidgets.QPushButton('&Forward')
        # Otherwise the slider moves instead of changing segment with the arrow keys
        self.speed_sl.setFocusPolicy(QtCore.Qt.NoFocus)
        lyt = QtWidgets.QHBoxLayout(self)
        lyt.addWidget(self.play_btn)
        lyt.addWidget(self.stop_btn)
        lyt.addWidget(QtWidgets.QLabel('Playback speed'))
        lyt.addWidget(self.speed_sl)
        lyt.addWidget(self.prev_frame_btn)
        lyt.addWidget(self.next_frame_btn)

        self.play_btn.clicked.connect(self.play_clicked)
        self.stop_btn.clicked.connect(self.stop_clicked)
        self.prev_frame_btn.clicked.connect(self.prev_frame)
        self.next_frame_btn.clicked.connect(self.next_frame)
        self.speed_sl.valueChanged.connect(self.speed_adjustment)

    @property
    def interval(self) -> int:
        "Time between two frames, in ms"
        return abs(self.speed_sl.value())

    @Slot()
    def play_clicked(self):
        self.play.emit()

    @Slot()
    def stop_clicked(self):
        self.stop.emit()

    @Slot()
    def prev_frame(self):
        self.stop.emit()
        self.prev.emit()

    @Slot()
    def next_frame(self):
        self.stop.emit()
        self.next.emit()

    @Slot(int)
    def speed_adjustment(self, value):
        self.speed_adjusted.emit(abs(value))


class LabelGroup(QtWidgets.QWidget):
    # Full label ("category - label"), and whether it is now checked
    label_toggled = Signal(str, bool)

    def __init__(self, category: Category, parent: Optional[QtWidgets.QWidget] = None) -> None:
        super().__init__(parent)
        lyt = QtWidgets.QHBoxLayout(self)
        cb_grp = QtWidgets.QGroupBox(category.name, self)
        grp_lyt = QtWidgets.QVBoxLayout(cb_grp)
        self.checkboxes = {lbl: QtWidgets.QCheckBox(lbl, self) for lbl in category.labels}
        self._full_label = category.full_label
        for lbl, cb in self.checkboxes.items():
            cb.toggled.connect(partial(self.label_toggled.emit, category.full_label(lbl)))
            grp_lyt.addWidget(cb)
        grp_lyt.addStretch()
        lyt.addWidget(cb_grp)

    def checked_labels(self) -> List[str]:
        "Full labels that are checked"
        return [self._full_label(lbl) for lbl, cb in self.checkboxes.items() if cb.isChecked()]

    def set_checked(self, labels: Iterable[str]):
        "Check these full labels and uncheck the other ones, without emitting any signal"
        for lbl, cb in self.checkboxes.items():
            cb.blockSignals(True)
            cb.setChecked(self._full_label(lbl) in labels)
            cb.blockSignals(False)


class LabelPanel(QtWidgets.QWidget):
    label_toggled = Signal(str, bool)

    def __init__(self, categories: List[Category],
                 parent: Optional[QtWidgets.QWidget] = None) -> None:
        super().__init__(parent)
        lyt = QtWidgets.QGridLayout(self)
        self.groups = {cat.name: LabelGroup(cat, self) for cat in categories}
        for ix, gp in enumerate(self.groups.values()):
            lyt.addWidget(gp, ix // 2, ix % 2)
            gp.label_toggled.connect(self.label_toggled)

    def set_checked(self, labels: Iterable[str]):
        for gp in self.groups.values():
            gp.set_checked(labels)


class MenuButton(QtWidgets.QToolButton):
    """Button with three lines, which opens a menu"""

    def __init__(self, parent: Optional[QtWidgets.QWidget] = None) -> None:
        super().__init__(parent)
        self.setToolTip('Menu')
        self.setAccessibleName('Menu')
        self.setIcon(self.create_icon())
        self.setAutoRaise(True)
        self.setPopupMode(QtWidgets.QToolButton.InstantPopup)
        self.setStyleSheet('QToolButton::menu-indicator { image: none; }')
        self.setMenu(QtWidgets.QMenu(self))

    def create_icon(self) -> QtGui.QIcon:
        "Drawn with the color of the text, to be visible with light and dark themes"
        size = 64
        pixmap = QtGui.QPixmap(size, size)
        pixmap.fill(QtCore.Qt.transparent)
        painter = QPainter(pixmap)
        for y in (14, 30, 46):
            painter.fillRect(8, y, size - 16, 5, self.palette().buttonText())
        painter.end()
        return QtGui.QIcon(pixmap)


class Console(QtWidgets.QPlainTextEdit):
    """Displays the messages of a logger. Any function can write to it, see core/log.py"""

    def __init__(self, logger: logging.Logger, parent: Optional[QtWidgets.QWidget] = None) -> None:
        super().__init__(parent)
        self.setReadOnly(True)
        self.setMaximumBlockCount(5000)
        self.setMinimumHeight(50)
        self.setFont(QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.FixedFont))
        self._logger = logger
        self._handler = logging.Handler()
        self._handler.emit = self.write
        logger.addHandler(self._handler)

    def write(self, record: logging.LogRecord):
        level = '' if record.levelno < logging.WARNING else f'{record.levelname}: '
        time = QtCore.QTime.currentTime().toString('HH:mm:ss')
        lines = f'{level}{record.getMessage()}'.splitlines()
        # Lines after the first one are aligned with it
        self.appendPlainText(f'{time}  ' + f'\n{" " * 10}'.join(lines))
        self.viewport().repaint()  # Also displayed during a long function

    def disconnect_logger(self):
        self._logger.removeHandler(self._handler)


class PathPicker(QtWidgets.QWidget):
    new_path = QtCore.Signal(str)

    def __init__(self, parent: Optional[QtWidgets.QWidget] = None) -> None:
        super().__init__(parent)
        self._path = ""
        self.cwd = Path('~').expanduser().as_posix()
        lyt = QtWidgets.QHBoxLayout(self)
        self.path_le = QtWidgets.QLineEdit(parent=parent)
        self.path_le.setText("")
        self.path_le.setPlaceholderText('Choose an annotation file')
        self.btn = QtWidgets.QPushButton('Choose...')
        lyt.addWidget(self.path_le)
        lyt.addWidget(self.btn)
        self.btn.clicked.connect(self.get_path)
        self.path_le.returnPressed.connect(self.path_typed)

    @Slot()
    def path_typed(self):
        path = self.path_le.text().strip()
        if path != '':
            self.path = path

    @property
    def path(self):
        return self._path

    @path.setter
    def path(self, value):
        self.show_path(value)
        self.new_path.emit(value)

    def show_path(self, value: str):
        "Display a path, without opening it"
        self._path = value
        self.path_le.setText(value)
        self.cwd = Path(value).parent.as_posix()

    def get_path(self):
        dpath, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Choose an annotation file",
                                                         self.cwd, "JSON files (*.json)")
        if dpath != '':
            self.path = dpath


class Navigator(QtWidgets.QWidget):
    previous = QtCore.Signal()
    next = QtCore.Signal()

    def __init__(self, parent: Optional[QtWidgets.QWidget] = None) -> None:
        super().__init__(parent)
        lyt = QtWidgets.QHBoxLayout(self)
        self.prev_btn = QtWidgets.QPushButton('Previous')
        self.next_btn = QtWidgets.QPushButton('Next')
        lyt.addWidget(self.prev_btn)
        lyt.addWidget(self.next_btn)
        self.prev_btn.clicked.connect(self._previous_clicked)
        self.next_btn.clicked.connect(self._next_clicked)

    @Slot()
    def _previous_clicked(self):
        self.previous.emit()

    @Slot()
    def _next_clicked(self):
        self.next.emit()


class NoLabels(QtWidgets.QWidget):
    """Displayed instead of the labels until they are defined"""
    import_clicked = Signal()

    def __init__(self, parent: Optional[QtWidgets.QWidget] = None) -> None:
        super().__init__(parent)
        lyt = QtWidgets.QVBoxLayout(self)
        text = QtWidgets.QLabel(
            '<h3>No labels yet</h3>'
            '<p><b>To start a project</b>, import your labels from a text, Word or Writer '
            'document. You can then create an annotation file from your snippets folder, with the '
            'menu at the top left.</p>'
            '<p><b>To continue a project</b>, open its annotation file, which contains the '
            'labels.</p>')
        text.setWordWrap(True)
        self.import_btn = QtWidgets.QPushButton('Import labels from a document...')
        self.import_btn.clicked.connect(self.import_clicked)
        lyt.addStretch()
        lyt.addWidget(text)
        lyt.addWidget(self.import_btn)
        lyt.addStretch()
        self.setMinimumWidth(350)


class LabelEdit(NamedTuple):
    category: str
    label: Optional[str]  # Label to rename, empty to add a new one, None to rename the category
    new_name: str


class LabelCreator(QtWidgets.QDialog):
    def __init__(self, parent: Optional[QtWidgets.QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle('Edit labels')
        self._categories: List[Category] = []
        main_lyt = QtWidgets.QVBoxLayout(self)
        self.tabs = QtWidgets.QTabWidget(self)
        self.tabs.setUsesScrollButtons(False)  # Wide enough to display all the tabs
        # Add or rename a label
        label_wdg = QtWidgets.QWidget()
        label_lyt = QtWidgets.QFormLayout(label_wdg)
        self.cat_cb = QtWidgets.QComboBox(self)
        self.labels_cb = QtWidgets.QComboBox(self)
        self.label_le = QtWidgets.QLineEdit(self)
        self.cat_cb.currentTextChanged.connect(self.category_changed)
        self.cat_cb.setEditable(True)
        label_lyt.addRow('Category', self.cat_cb)
        label_lyt.addRow('Old label', self.labels_cb)
        label_lyt.addRow('Label', self.label_le)
        self.tabs.addTab(label_wdg, 'Add or rename a label')
        # Rename a category
        category_wdg = QtWidgets.QWidget()
        category_lyt = QtWidgets.QFormLayout(category_wdg)
        self.old_cat_cb = QtWidgets.QComboBox(self)
        self.new_cat_le = QtWidgets.QLineEdit(self)
        category_lyt.addRow('Category', self.old_cat_cb)
        category_lyt.addRow('New name', self.new_cat_le)
        self.tabs.addTab(category_wdg, 'Rename a category')
        btn_lyt = QtWidgets.QHBoxLayout()
        self.cancel_btn = QtWidgets.QPushButton('&Cancel')
        self.ok_btn = QtWidgets.QPushButton('&Apply')
        self.ok_btn.setDefault(True)
        self.cancel_btn.clicked.connect(self.reject)
        self.ok_btn.clicked.connect(self.accept)
        btn_lyt.addWidget(self.cancel_btn)
        btn_lyt.addWidget(self.ok_btn)
        main_lyt.addWidget(self.tabs)
        main_lyt.addLayout(btn_lyt)

    def category_changed(self, cat_name):
        self.labels_cb.clear()
        self.labels_cb.addItem('')
        r = find_category(self._categories, cat_name)
        if r is None:
            return
        _, cat = r
        self.labels_cb.addItems(cat.labels)

    def edit_label(self, categories: List[Category]) -> Optional[LabelEdit]:
        "Return the edition to make, or None if the user cancels"
        self._categories = categories
        self.tabs.setCurrentIndex(0)
        for cb in (self.cat_cb, self.old_cat_cb):
            cb.clear()
            cb.addItems([cat.name for cat in categories])
        self.label_le.clear()
        self.new_cat_le.clear()
        if not self.exec():
            return None
        if self.tabs.currentIndex() == 1:
            return LabelEdit(self.old_cat_cb.currentText(), None, self.new_cat_le.text().strip())
        return LabelEdit(self.cat_cb.currentText().strip(), self.labels_cb.currentText(),
                         self.label_le.text().strip())


class Status(QtWidgets.QWidget):
    def __init__(self, parent: Optional[QtWidgets.QWidget] = None) -> None:
        super().__init__(parent)
        h_lyt = QtWidgets.QHBoxLayout(self)
        h_lyt.addWidget(QtWidgets.QLabel('Viewing:'))
        self.c_viewing_lbl = QtWidgets.QLabel(self)
        h_lyt.addWidget(self.c_viewing_lbl)
        h_lyt.addSpacing(50)
        h_lyt.addWidget(QtWidgets.QLabel('Labeled / Total:'))
        self.c_count_lbl = QtWidgets.QLabel(self)
        h_lyt.addWidget(self.c_count_lbl)
        h_lyt.addStretch()

    def set_counts(self, n_labeled: int, n_total: int):
        self.c_count_lbl.setText(f'{n_labeled} / {n_total}')

    def clear(self):
        self.c_viewing_lbl.clear()
        self.c_count_lbl.clear()
