import logging
from functools import partial
from typing import Callable, Iterable, List, NamedTuple, Optional, Tuple
import numpy as np
from PySide6 import QtWidgets, QtCore, QtGui
from PySide6.QtGui import QImage, QPainter
from PySide6.QtCore import QRectF, Slot, Signal
from core.crud import LabelFilter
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
        self.speed_lbl = QtWidgets.QLabel()
        self.speed_lbl.setMinimumWidth(self.speed_lbl.fontMetrics().horizontalAdvance('000 fps'))
        self.normal_speed_btn = QtWidgets.QPushButton('&Normal speed')
        self.prev_frame_btn = QtWidgets.QPushButton('&Backward')
        self.next_frame_btn = QtWidgets.QPushButton('&Forward')
        # Otherwise the slider moves instead of changing segment with the arrow keys
        self.speed_sl.setFocusPolicy(QtCore.Qt.NoFocus)
        lyt = QtWidgets.QHBoxLayout(self)
        lyt.addWidget(self.play_btn)
        lyt.addWidget(self.stop_btn)
        lyt.addWidget(QtWidgets.QLabel('Playback speed'))
        lyt.addWidget(self.speed_sl)
        lyt.addWidget(self.speed_lbl)
        lyt.addWidget(self.normal_speed_btn)
        lyt.addWidget(self.prev_frame_btn)
        lyt.addWidget(self.next_frame_btn)

        self.play_btn.clicked.connect(self.play_clicked)
        self.stop_btn.clicked.connect(self.stop_clicked)
        self.prev_frame_btn.clicked.connect(self.prev_frame)
        self.next_frame_btn.clicked.connect(self.next_frame)
        self.speed_sl.valueChanged.connect(self.speed_adjustment)
        self.normal_speed_btn.clicked.connect(self.set_normal_speed)
        self.show_speed()
        self._normal_speed = True  # Follow the frame rate of the videos, until the user changes it
        self.set_frame_rate(None)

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
        self._normal_speed = False
        self.speed_adjusted.emit(abs(value))
        self.show_speed()

    def show_speed(self):
        self.speed_lbl.setText(f'{1000 / self.interval:.0f} fps')

    def set_frame_rate(self, frame_rate: Optional[float]):
        "Frame rate at which the videos were recorded. None if it is not known"
        self._frame_rate = frame_rate
        self.normal_speed_btn.setEnabled(frame_rate is not None)
        self.normal_speed_btn.setToolTip('' if frame_rate is None else
                                         f'Speed of the recording: {frame_rate:g} fps')
        if self._normal_speed:
            self.set_normal_speed()

    @Slot()
    def set_normal_speed(self):
        "Use the frame rate of the videos, for the next snippets too"
        if self._frame_rate is None:
            self._normal_speed = True
            return
        interval = max(1, round(1000 / self._frame_rate))
        # The slider may not go that far
        self.speed_sl.setRange(min(self.speed_sl.minimum(), -interval),
                               max(self.speed_sl.maximum(), -interval))
        self.speed_sl.setValue(-interval)
        self._normal_speed = True  # After the slider has moved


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
    open_clicked = Signal()

    def __init__(self, parent: Optional[QtWidgets.QWidget] = None) -> None:
        super().__init__(parent)
        lyt = QtWidgets.QVBoxLayout(self)
        self.import_btn = QtWidgets.QPushButton('Import labels from a document...')
        self.import_btn.clicked.connect(self.import_clicked)
        self.open_btn = QtWidgets.QPushButton('Open an annotation file...')
        self.open_btn.clicked.connect(self.open_clicked)
        lyt.addStretch()
        lyt.addWidget(QtWidgets.QLabel('<h3>No labels yet</h3>'))
        for text, btn in [
                ('<b>To start a project</b>, import your labels from a text, Word or Writer '
                 'document. You can then create an annotation file from your snippets folder, with '
                 'the menu at the top left.', self.import_btn),
                ('<b>To continue a project</b>, open its annotation file. It contains the labels.',
                 self.open_btn)]:
            label = QtWidgets.QLabel(text)
            label.setWordWrap(True)
            lyt.addWidget(label)
            lyt.addWidget(btn)
            lyt.addSpacing(25)
        lyt.addStretch()
        self.setMinimumWidth(350)


class LabelEditor(QtWidgets.QDialog):
    """
    List of the categories and labels, with buttons to change them.

    This dialog only asks for changes: `show_categories` has to be called once they are done.
    """
    add_category = Signal(str)
    add_label = Signal(str, str)  # Category, label
    rename_category = Signal(str, str)  # Old name, new name
    rename_label = Signal(str, str, str)  # Category, old name, new name
    delete_category = Signal(str)
    delete_label = Signal(str, str)  # Category, label

    def __init__(self, parent: Optional[QtWidgets.QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle('Edit labels')
        self.tree = QtWidgets.QTreeWidget(self)
        self.tree.setHeaderHidden(True)
        self.tree.setExpandsOnDoubleClick(False)
        self.tree.currentItemChanged.connect(self.update_buttons)
        self.tree.itemDoubleClicked.connect(self.rename_clicked)
        info = QtWidgets.QLabel('Changes are applied immediately, to the labels and to the '
                                'existing annotations.')
        info.setWordWrap(True)
        self.add_category_btn = QtWidgets.QPushButton('Add a &category...')
        self.add_label_btn = QtWidgets.QPushButton('Add a &label...')
        self.rename_btn = QtWidgets.QPushButton('&Rename...')
        self.delete_btn = QtWidgets.QPushButton('&Delete...')
        self.close_btn = QtWidgets.QPushButton('Close')
        self.add_category_btn.clicked.connect(self.add_category_clicked)
        self.add_label_btn.clicked.connect(self.add_label_clicked)
        self.rename_btn.clicked.connect(self.rename_clicked)
        self.delete_btn.clicked.connect(self.delete_clicked)
        self.close_btn.clicked.connect(self.accept)
        btn_lyt = QtWidgets.QVBoxLayout()
        for btn in (self.add_category_btn, self.add_label_btn, self.rename_btn, self.delete_btn):
            btn.setAutoDefault(False)
            btn_lyt.addWidget(btn)
        btn_lyt.addStretch()
        btn_lyt.addWidget(self.close_btn)
        lyt = QtWidgets.QGridLayout(self)
        lyt.addWidget(info, 0, 0, 1, 2)
        lyt.addWidget(self.tree, 1, 0)
        lyt.addLayout(btn_lyt, 1, 1)
        self.resize(520, 600)

    def show_categories(self, categories: List[Category], select: Tuple[str, str] = ('', '')):
        "Display these categories, and select a (category, label), or a (category, empty label)"
        self.tree.clear()
        for cat in categories:
            item = QtWidgets.QTreeWidgetItem(self.tree, [cat.name])
            font = item.font(0)
            font.setBold(True)
            item.setFont(0, font)
            items = {'': item}
            items.update({lb: QtWidgets.QTreeWidgetItem(item, [lb]) for lb in cat.labels})
            if cat.name == select[0]:
                self.tree.setCurrentItem(items.get(select[1], item))
        self.tree.expandAll()
        self.tree.scrollToItem(self.tree.currentItem())
        self.update_buttons()

    def selected(self) -> Tuple[str, str]:
        "Selected (category, label). The label is empty for a category, and both if there is none"
        item = self.tree.currentItem()
        if item is None:
            return '', ''
        if item.parent() is None:
            return item.text(0), ''
        return item.parent().text(0), item.text(0)

    @Slot()
    def update_buttons(self):
        category, _ = self.selected()
        for btn in (self.add_label_btn, self.rename_btn, self.delete_btn):
            btn.setEnabled(category != '')

    def ask_name(self, title: str, text: str, name: str = '') -> str:
        "Return an empty name if the user cancels, or does not change anything"
        new_name, accepted = QtWidgets.QInputDialog.getText(
            self, title, text, QtWidgets.QLineEdit.Normal, name)
        new_name = new_name.strip()
        return new_name if accepted and new_name != name else ''

    @Slot()
    def add_category_clicked(self):
        name = self.ask_name('Add a category', 'Name of the new category:')
        if name:
            self.add_category.emit(name)

    @Slot()
    def add_label_clicked(self):
        category, _ = self.selected()
        name = self.ask_name('Add a label', f'Name of the new label, in {category}:')
        if name:
            self.add_label.emit(category, name)

    @Slot()
    def rename_clicked(self):
        category, label = self.selected()
        if not category:
            return
        name = self.ask_name('Rename', f'New name of {label or category}:', label or category)
        if name and label:
            self.rename_label.emit(category, label, name)
        elif name:
            self.rename_category.emit(category, name)

    @Slot()
    def delete_clicked(self):
        category, label = self.selected()
        if label:
            self.delete_label.emit(category, label)
        else:
            self.delete_category.emit(category)


class Condition(NamedTuple):
    """Condition of a filter. The symbol is displayed too, not to only rely on colors"""
    text: str
    symbol: str
    background: str
    border: str

    def style(self) -> str:
        return (f'background-color: {self.background}; border: 1px solid {self.border}; '
                'color: black;')


# In the same order as in LabelFilter
MUST_HAVE = Condition('Must have this label', '✓', '#a5d6a7', '#2e7d32')
AT_LEAST_ONE = Condition('Must have at least one of these labels', '◆', '#90caf9', '#1565c0')
MUST_NOT_HAVE = Condition('Must not have this label', '✕', '#ef9a9a', '#c62828')
CONDITIONS = (MUST_HAVE, AT_LEAST_ONE, MUST_NOT_HAVE)


class FilterLabel(QtWidgets.QPushButton):
    """Label of the filter dialog, with a condition or None"""

    def __init__(self, label: str, parent: Optional[QtWidgets.QWidget] = None) -> None:
        super().__init__(parent)
        self.label = label
        self.setAutoDefault(False)
        self.set_condition(None)

    def set_condition(self, condition: Optional[Condition]):
        self.condition = condition
        text = self.label if condition is None else f'{condition.symbol}  {self.label}'
        self.setText(text.replace('&', '&&'))
        style = 'border: 1px solid transparent;' if condition is None else condition.style()
        self.setStyleSheet('QPushButton { text-align: left; padding: 3px 6px; border-radius: 3px; '
                           f'{style} }} QPushButton:hover {{ border: 1px solid gray; }}')


class FilterDialog(QtWidgets.QDialog):
    """
    Choice of the snippets to display, from their labels.

    Clicking on a label gives it the condition of the button which is selected at the top.

    Parameters
    ----------
    categories: list of Category
    count: function
        Returns the number of snippets that match a LabelFilter
    current: LabelFilter, optional
        Filter to display when the dialog opens
    """

    def __init__(self, categories: List[Category], count: Callable[[LabelFilter], int],
                 current: Optional[LabelFilter] = None,
                 parent: Optional[QtWidgets.QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle('Filter the snippets')
        self._count = count
        # Conditions
        help_lbl = QtWidgets.QLabel('Select a condition, then click on the labels. Click again on '
                                    'a label to remove it from the filter.')
        self.condition_btns = {}
        condition_lyt = QtWidgets.QHBoxLayout()
        group = QtWidgets.QButtonGroup(self)
        for condition in CONDITIONS:
            btn = QtWidgets.QPushButton(f'{condition.symbol}  {condition.text}')
            btn.setCheckable(True)
            btn.setAutoDefault(False)
            btn.setStyleSheet('QPushButton { padding: 5px 10px; } '
                              f'QPushButton:checked {{ {condition.style()} }}')
            group.addButton(btn)
            condition_lyt.addWidget(btn)
            self.condition_btns[condition] = btn
        self.condition_btns[MUST_HAVE].setChecked(True)
        condition_lyt.addStretch()
        # Labels
        self.labels = {}
        labels_wdg = QtWidgets.QWidget()
        labels_lyt = QtWidgets.QGridLayout(labels_wdg)
        for ix, cat in enumerate(categories):
            box = QtWidgets.QGroupBox(cat.name)
            box_lyt = QtWidgets.QVBoxLayout(box)
            box_lyt.setSpacing(2)
            for label in cat.labels:
                btn = FilterLabel(label)
                btn.clicked.connect(partial(self.label_clicked, btn))
                box_lyt.addWidget(btn)
                self.labels[cat.full_label(label)] = btn
            box_lyt.addStretch()
            labels_lyt.addWidget(box, ix // 3, ix % 3)
        self.area = QtWidgets.QScrollArea()
        self.area.setWidget(labels_wdg)
        self.area.setWidgetResizable(True)
        self.not_annotated_cb = QtWidgets.QCheckBox('Only the snippets that are not annotated &yet')
        # Result
        self.description_lbl = QtWidgets.QLabel()
        self.description_lbl.setWordWrap(True)
        self.result_lbl = QtWidgets.QLabel()
        self.clear_btn = QtWidgets.QPushButton('C&lear')
        self.cancel_btn = QtWidgets.QPushButton('&Cancel')
        self.apply_btn = QtWidgets.QPushButton('Apply &filter')
        self.apply_btn.setDefault(True)
        self.clear_btn.clicked.connect(partial(self.show_filter, LabelFilter()))
        self.cancel_btn.clicked.connect(self.reject)
        self.apply_btn.clicked.connect(self.accept)
        btn_lyt = QtWidgets.QHBoxLayout()
        btn_lyt.addWidget(self.result_lbl)
        btn_lyt.addStretch()
        for btn in (self.clear_btn, self.cancel_btn, self.apply_btn):
            btn_lyt.addWidget(btn)
        lyt = QtWidgets.QVBoxLayout(self)
        lyt.addWidget(help_lbl)
        lyt.addLayout(condition_lyt)
        lyt.addWidget(self.area, 1)
        lyt.addWidget(self.not_annotated_cb)
        lyt.addWidget(self.description_lbl)
        lyt.addLayout(btn_lyt)
        self.resize(780, 760)
        self.not_annotated_cb.toggled.connect(self.update_result)
        self.show_filter(current or LabelFilter())

    def show_filter(self, label_filter: LabelFilter, *_):
        for full_label, btn in self.labels.items():
            btn.set_condition(MUST_HAVE if full_label in label_filter.all_of else
                              AT_LEAST_ONE if full_label in label_filter.any_of else
                              MUST_NOT_HAVE if full_label in label_filter.none_of else None)
        self.not_annotated_cb.setChecked(label_filter.not_annotated)
        self.update_result()

    def filter(self) -> LabelFilter:
        if self.not_annotated_cb.isChecked():
            return LabelFilter(not_annotated=True)
        return LabelFilter(*(tuple(label for label, btn in self.labels.items()
                                   if btn.condition == condition) for condition in CONDITIONS))

    def label_clicked(self, btn: FilterLabel, *_):
        condition = next(c for c, b in self.condition_btns.items() if b.isChecked())
        btn.set_condition(None if btn.condition == condition else condition)
        self.update_result()

    @Slot()
    def update_result(self):
        "Display the number of matching snippets. There must be some to apply the filter"
        self.area.setEnabled(not self.not_annotated_cb.isChecked())
        chosen = self.filter()
        n_matching = 0 if chosen.is_empty() else self._count(chosen)
        self.apply_btn.setEnabled(n_matching > 0)
        self.description_lbl.setText(chosen.describe())
        if chosen.is_empty():
            text = 'Choose at least one label'
        elif n_matching == 0:
            text = '<b>No snippet matches</b>'
        else:
            text = f'{n_matching} snippet{"s" * (n_matching > 1)} match{"es" * (n_matching == 1)}'
        self.result_lbl.setText(text)


class Status(QtWidgets.QWidget):
    remove_filter = Signal()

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
        h_lyt.addSpacing(50)
        self.filter_lbl = QtWidgets.QLabel(self)
        # Does not make the window wider if the text is long
        self.filter_lbl.setSizePolicy(QtWidgets.QSizePolicy.Ignored,
                                      QtWidgets.QSizePolicy.Preferred)
        self.filter_btn = QtWidgets.QPushButton('Remove filter')
        self.filter_btn.clicked.connect(self.remove_filter)
        self.filter_btn.hide()
        h_lyt.addWidget(self.filter_lbl, 1)
        h_lyt.addWidget(self.filter_btn)

    def set_filter(self, text: str):
        "Describe the current filter. Empty if there is none"
        self.filter_lbl.setText(text)
        self.filter_lbl.setToolTip(text)
        self.filter_btn.setVisible(text != '')

    def set_counts(self, n_labeled: int, n_total: int):
        self.c_count_lbl.setText(f'{n_labeled} / {n_total}')

    def clear(self):
        self.c_viewing_lbl.clear()
        self.c_count_lbl.clear()
