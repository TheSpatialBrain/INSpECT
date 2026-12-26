import html
import logging
import math
from functools import partial
from typing import Callable, Dict, Iterable, List, NamedTuple, Optional, Tuple
import numpy as np
from PySide6 import QtWidgets, QtCore, QtGui
from PySide6.QtGui import QImage, QPainter
from PySide6.QtCore import QRectF, Slot, Signal
from core.crud import LabelFilter
from core.models import Category
from core.name_pattern import CAMERA, STRING, NamePattern, SnippetNames, first_text
from core.snippets import Reading, describe
from core.video_reader import ALL_CAMERAS


class VideoTab(QtWidgets.QWidget):

    def __init__(self, parent: Optional[QtWidgets.QWidget] = None) -> None:
        super().__init__(parent)
        main_lyt = QtWidgets.QVBoxLayout(self)
        main_lyt.setContentsMargins(0, 0, 0, 0)
        self.display = Display(self)
        main_lyt.addWidget(self.display)
        self.setMinimumWidth(480)

    def on_new_image(self, image: QImage):
        self.display.on_image_received(image)


class Display(QtWidgets.QFrame):
    """
    Displays an image as large as possible, with its proportions. The mouse wheel zooms on the
    part which is under the cursor. Then the image can be dragged, and a double-click resets it.
    """
    MAX_ZOOM = 20
    ZOOM_STEP = 1.25  # For each notch of the wheel

    def __init__(self, parent: Optional[QtWidgets.QWidget] = None):
        super().__init__(parent)
        self.setFrameStyle(QtWidgets.QFrame.StyledPanel | QtWidgets.QFrame.Sunken)
        self._image = QImage()
        self.zoom = 1.
        self._center = QtCore.QPointF(.5, .5)  # Part of the image which is in the middle
        self._drag_from: Optional[QtCore.QPointF] = None

    def on_image_received(self, image: QImage):
        self._image = image
        if image.isNull():  # Another snippet
            self.reset_zoom()
        self.update()

    def image_rect(self) -> QRectF:
        "Where the whole image is. It is larger than the widget if it is zoomed"
        area = QRectF(self.contentsRect())
        size = QtCore.QSizeF(self._image.size()).scaled(area.size(), QtCore.Qt.KeepAspectRatio)
        size *= self.zoom

        def start(length: float, available: float, center: float) -> float:
            if length <= available:
                return (available - length) / 2
            # No empty space on the sides
            return min(max(available / 2 - center * length, available - length), 0)
        return QRectF(area.left() + start(size.width(), area.width(), self._center.x()),
                      area.top() + start(size.height(), area.height(), self._center.y()),
                      size.width(), size.height())

    def move_image(self, part: QtCore.QPointF, position: QtCore.QPointF):
        "Move this part of the image (from 0 to 1) to a position of the widget, if possible"
        rect, area = self.image_rect(), QRectF(self.contentsRect())
        for _ in range(2):  # The second time with the position that was really possible
            self._center = QtCore.QPointF(
                part.x() + (area.center().x() - position.x()) / rect.width(),
                part.y() + (area.center().y() - position.y()) / rect.height())
            rect = self.image_rect()
            position = QtCore.QPointF(rect.left() + part.x() * rect.width(),
                                      rect.top() + part.y() * rect.height())
        self.update()

    def part_at(self, position: QtCore.QPointF) -> QtCore.QPointF:
        "Part of the image (from 0 to 1) at a position of the widget"
        rect = self.image_rect()
        return QtCore.QPointF(min(max((position.x() - rect.left()) / rect.width(), 0), 1),
                              min(max((position.y() - rect.top()) / rect.height(), 0), 1))

    def zoom_at(self, position: QtCore.QPointF, factor: float):
        "What is at this position does not move"
        part = self.part_at(position)
        self.zoom = min(max(self.zoom * factor, 1), self.MAX_ZOOM)
        if self.zoom < 1.01:  # Rounding
            self.reset_zoom()
            return
        self.move_image(part, position)
        self.setCursor(QtCore.Qt.OpenHandCursor)

    def reset_zoom(self):
        self.zoom = 1.
        self._center = QtCore.QPointF(.5, .5)
        self._drag_from = None
        self.unsetCursor()
        self.update()

    def wheelEvent(self, event: QtGui.QWheelEvent) -> None:
        notches = event.angleDelta().y() / 120
        if not self._image.isNull() and notches:
            self.zoom_at(event.position(), self.ZOOM_STEP ** notches)
        event.accept()

    def mousePressEvent(self, event: QtGui.QMouseEvent) -> None:
        if event.button() == QtCore.Qt.LeftButton and self.zoom > 1:
            self._drag_from = self.part_at(event.position())
            self.setCursor(QtCore.Qt.ClosedHandCursor)

    def mouseMoveEvent(self, event: QtGui.QMouseEvent) -> None:
        if self._drag_from is not None:
            self.move_image(self._drag_from, event.position())

    def mouseReleaseEvent(self, event: QtGui.QMouseEvent) -> None:
        if self._drag_from is not None:
            self._drag_from = None
            self.setCursor(QtCore.Qt.OpenHandCursor)

    def mouseDoubleClickEvent(self, event: QtGui.QMouseEvent) -> None:
        self.reset_zoom()

    def paintEvent(self, event: QtGui.QPaintEvent) -> None:
        painter = QPainter(self)
        painter.fillRect(self.contentsRect(), self.palette().base())
        if not self._image.isNull():
            painter.setClipRect(self.contentsRect())
            painter.setRenderHint(QPainter.SmoothPixmapTransform)
            painter.drawImage(self.image_rect(), self._image)
            if self.zoom > 1:
                draw_text(painter, QRectF(self.contentsRect()),
                          f'Zoom ×{self.zoom:.1f}  (double-click to reset)')
        painter.end()
        super().paintEvent(event)  # Frame


def draw_text(painter: QPainter, rect: QRectF, text: str):
    "On a dark background, to be visible on any image"
    area = painter.boundingRect(rect.adjusted(6, 4, 0, 0), 0, text)
    painter.fillRect(area.adjusted(-6, -3, 6, 3), QtGui.QColor(0, 0, 0, 160))
    painter.setPen(QtCore.Qt.white)
    painter.drawText(area, QtCore.Qt.AlignCenter, text)


def np_to_qimage(frame: np.ndarray) -> QImage:
    "The image uses the data of the array, which has to be kept as long as the image"
    height, width, channels = frame.shape
    return QImage(frame.data, width, height, channels * width, QImage.Format_RGB888)


def best_grid(n: int, ratio: float, width: float, height: float) -> Tuple[int, int]:
    """
    Number of columns and rows with which n images are as large as possible.

    Parameters
    ----------
    n: int
        Number of images
    ratio: float
        Width of the images, divided by their height
    width, height: float
        Space available
    """
    def image_width(columns: int) -> float:
        rows = math.ceil(n / columns)
        return min(width / columns, height / rows * ratio)
    columns = max(range(1, n + 1), key=image_width)
    return columns, math.ceil(n / columns)


class Mosaic(QtWidgets.QWidget):
    """Displays the images of all the cameras at once. Double-click on one to only display it"""
    camera_chosen = Signal(int)
    MARGIN = 4

    def __init__(self, parent: Optional[QtWidgets.QWidget] = None) -> None:
        super().__init__(parent)
        self._names: List[str] = []
        self._images: List[QImage] = []
        self._frames: List[Optional[np.ndarray]] = []  # Data of the images
        self.setMinimumWidth(480)
        self.setToolTip('Double-click on a camera to enlarge it')

    def set_cameras(self, names: List[str]):
        self._names = names
        self._images = [QImage() for _ in names]
        self._frames = [None] * len(names)
        self.update()

    def rename_cameras(self, names: List[str]):
        self._names = names
        self.update()

    def set_frame(self, camera: int, frame: np.ndarray):
        # Not copied, which would be the slowest step with several cameras
        self._images[camera] = np_to_qimage(frame)
        self._frames[camera] = frame
        self.update()  # Only painted once, after all the cameras

    def cells(self) -> List[QRectF]:
        "Space for each camera. They are next to each other, in the middle of the widget"
        ratio = next((im.width() / im.height() for im in self._images if not im.isNull()), 4 / 3)
        columns, rows = best_grid(len(self._images), ratio, self.width(), self.height())
        width = min(self.width() / columns, self.height() / rows * ratio)
        height = width / ratio
        left, top = (self.width() - columns * width) / 2, (self.height() - rows * height) / 2
        margin = self.MARGIN / 2
        return [QRectF(left + ix % columns * width, top + ix // columns * height, width, height)
                .adjusted(margin, margin, -margin, -margin) for ix in range(len(self._images))]

    def image_rects(self) -> List[QRectF]:
        "Where the images are painted, with their proportions"
        rects = []
        for cell, image in zip(self.cells(), self._images, strict=True):
            size = cell.size()
            if not image.isNull():
                size = QtCore.QSizeF(image.size()).scaled(size, QtCore.Qt.KeepAspectRatio)
            rect = QRectF(QtCore.QPointF(0, 0), size)
            rect.moveCenter(cell.center())
            rects.append(rect)
        return rects

    def paintEvent(self, event: QtGui.QPaintEvent) -> None:
        painter = QPainter(self)
        painter.fillRect(self.rect(), self.palette().base())
        if not self._images:
            return
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        for rect, image, name in zip(self.image_rects(), self._images, self._names, strict=True):
            if image.isNull():
                painter.setPen(self.palette().mid().color())
                painter.drawRect(rect)
                painter.drawText(rect, QtCore.Qt.AlignCenter, 'Not available')
            else:
                painter.drawImage(rect, image)
            draw_text(painter, rect, name)

    def mouseDoubleClickEvent(self, event: QtGui.QMouseEvent) -> None:
        for camera, cell in enumerate(self.cells() if self._images else []):
            if cell.contains(event.position()):
                self.camera_chosen.emit(camera)


class EdgeWarning(QtWidgets.QWidget):
    """
    Orange strip on one side of the videos: there is no other snippet in this direction.

    It is opaque and next to the edge, so that the colors of the image are not modified, and that
    the image is not drawn again when it appears.
    """
    WIDTH = 24
    MIN_DURATION = 400  # ms. Otherwise, hardly visible when a key is pressed briefly

    def __init__(self, parent: QtWidgets.QWidget) -> None:
        super().__init__(parent)
        self.step = 0  # 1 on the right, after the last snippet. -1 on the left
        self._is_held = False
        self._timer = QtCore.QTimer(self, singleShot=True, interval=self.MIN_DURATION)
        self._timer.timeout.connect(self._hide_if_released)
        self.setAttribute(QtCore.Qt.WA_TransparentForMouseEvents)
        self.setAutoFillBackground(True)
        palette = self.palette()
        palette.setColor(QtGui.QPalette.Window, QtGui.QColor('#ff8c00'))
        self.setPalette(palette)
        self.hide()

    def warn(self, step: int, area: QtCore.QRect):
        "Stays until it is released"
        self.step = step
        self._is_held = True
        self.place(area)
        self.show()
        self.raise_()
        self._timer.start()

    def place(self, area: QtCore.QRect):
        x = area.right() + 1 - self.WIDTH if self.step > 0 else area.left()
        self.setGeometry(x, area.top(), self.WIDTH, area.height())

    def release(self):
        self._is_held = False
        if not self._timer.isActive():
            self.hide()

    def _hide_if_released(self):
        if not self._is_held:
            self.hide()


class MultiVid(QtWidgets.QWidget):
    """One tab per camera, then one with all of them if there are several"""
    camera_changed = Signal(int)  # Index of the camera, or ALL_CAMERAS

    def __init__(self, parent: Optional[QtWidgets.QWidget] = None) -> None:
        super().__init__(parent)
        lyt = QtWidgets.QHBoxLayout(self)
        lyt.setContentsMargins(0, 0, 0, 0)  # Aligned with the other widgets
        self.tabs = QtWidgets.QTabWidget(self)
        self.mosaic = Mosaic(self)
        self.mosaic.hide()
        self.mosaic.camera_chosen.connect(self.tabs.setCurrentIndex)
        self.tabs.currentChanged.connect(self.tab_changed)
        lyt.addWidget(self.tabs)
        self.setMinimumSize(480, 360)
        self.edge = EdgeWarning(self)

    def video_area(self) -> QtCore.QRect:
        "Without the tab bar"
        page = self.tabs.currentWidget()
        if page is None:
            return self.rect()
        return QtCore.QRect(page.mapTo(self, QtCore.QPoint(0, 0)), page.size())

    def warn_edge(self, step: int):
        self.edge.warn(step, self.video_area())

    def resizeEvent(self, event: QtGui.QResizeEvent) -> None:
        super().resizeEvent(event)
        if self.edge.isVisible():
            self.edge.place(self.video_area())

    def shows_all(self) -> bool:
        return self.tabs.count() > 0 and self.tabs.currentWidget() is self.mosaic

    @Slot(int)
    def tab_changed(self, ix: int):
        self.camera_changed.emit(ALL_CAMERAS if self.shows_all() else ix)

    def set_cameras(self, names: List[str]):
        "Create the tabs, and remove the images of the previous snippet"
        current = self.tabs.currentIndex()
        has_mosaic = self.tabs.indexOf(self.mosaic) >= 0
        showed_all = self.shows_all()
        n_cameras = self.tabs.count() - has_mosaic
        for ix in reversed(range(len(names), n_cameras)):
            tab = self.tabs.widget(ix)
            self.tabs.removeTab(ix)
            tab.deleteLater()
        for ix in range(n_cameras, len(names)):
            self.tabs.insertTab(ix, VideoTab(self), '')
        for ix in range(len(names)):
            self.tabs.widget(ix).on_new_image(QImage())
        self.mosaic.set_cameras(names)
        self.rename_cameras(names)
        if len(names) > 1 and not has_mosaic:
            self.tabs.addTab(self.mosaic, 'All cameras')
        elif len(names) <= 1 and has_mosaic:
            self.tabs.removeTab(self.tabs.indexOf(self.mosaic))
        # If the tab of the current camera was removed, Qt selects the one of all the cameras
        if names and not showed_all and self.shows_all():
            self.tabs.setCurrentIndex(min(current, len(names) - 1))

    def rename_cameras(self, names: List[str]):
        "Same cameras, with other names. The images are kept"
        for ix, name in enumerate(names):
            self.tabs.setTabText(ix, name.replace('&', '&&'))  # Otherwise, defines a shortcut
        self.mosaic.rename_cameras(names)

    def move_tab(self, step: int):
        if self.tabs.count() > 0:
            self.tabs.setCurrentIndex((self.tabs.currentIndex() + step) % self.tabs.count())

    def prev_tab(self):
        self.move_tab(-1)

    def next_tab(self):
        self.move_tab(1)

    @Slot(int, object)
    def set_frame(self, camera: int, frame: np.ndarray):
        if self.shows_all():
            self.mosaic.set_frame(camera, frame)
        else:
            # The image does not own its data
            self.tabs.widget(camera).on_new_image(np_to_qimage(frame).copy())


class GripSplitter(QtWidgets.QSplitter):
    """Splitter with a visible grip in the middle of its handle, to show that it can be moved"""

    def __init__(self, orientation: QtCore.Qt.Orientation,
                 parent: Optional[QtWidgets.QWidget] = None) -> None:
        super().__init__(orientation, parent)
        self.setHandleWidth(10)

    def createHandle(self) -> QtWidgets.QSplitterHandle:
        return Grip(self.orientation(), self)


class Grip(QtWidgets.QSplitterHandle):
    def paintEvent(self, event: QtGui.QPaintEvent) -> None:
        length, thickness = 80, 4
        if self.orientation() == QtCore.Qt.Vertical:
            size = QtCore.QSizeF(length, thickness)
        else:
            size = QtCore.QSizeF(thickness, length)
        rect = QRectF(QtCore.QPointF(0, 0), size)
        rect.moveCenter(QRectF(self.rect()).center())
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(QtCore.Qt.NoPen)
        painter.setBrush(self.palette().mid())
        painter.drawRoundedRect(rect, thickness / 2, thickness / 2)


class SymbolButton(QtWidgets.QPushButton):
    """
    Button with a symbol of a video player. It is drawn with triangles pointing to the right (>),
    to the left (<), and vertical bars (|).
    """
    WIDTHS = {'>': .85, '<': .85, '|': .3}  # Relative to the height
    GAP = .2

    def __init__(self, symbol: str, name: str, key: str,
                 parent: Optional[QtWidgets.QWidget] = None) -> None:
        super().__init__(parent)
        self.setFixedWidth(2 * self.sizeHint().height())
        self.set_symbol(symbol, name, key)

    def set_symbol(self, symbol: str, name: str, key: str):
        "The name and the key are displayed when the mouse is over the button"
        self.symbol = symbol
        self.setToolTip(f'{name} ({key})')
        self.setAccessibleName(name)
        self.update()

    def paintEvent(self, event: QtGui.QPaintEvent) -> None:
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(QtCore.Qt.NoPen)
        painter.setBrush(self.palette().buttonText())  # Gray if it is disabled
        size = .5 * self.height()
        widths = [self.WIDTHS[shape] * size for shape in self.symbol]
        gap = self.GAP * size
        center = QRectF(self.rect()).center()
        x = center.x() - (sum(widths) + gap * (len(widths) - 1)) / 2
        for shape, width in zip(self.symbol, widths, strict=True):
            area = QRectF(x, center.y() - size / 2, width, size)
            x += width + gap
            if shape == '|':
                painter.drawRect(area)
                continue
            base, tip = (area.left(), area.right()) if shape == '>' else (area.right(), area.left())
            painter.drawPolygon(QtGui.QPolygonF([
                QtCore.QPointF(base, area.top()), QtCore.QPointF(tip, center.y()),
                QtCore.QPointF(base, area.bottom())]))


class PlayButton(SymbolButton):
    "Triangle to play the video, or two bars to pause it while it is playing"

    def __init__(self, parent: Optional[QtWidgets.QWidget] = None) -> None:
        super().__init__('>', 'Play', 'space bar', parent)
        self.playing = False

    @Slot(bool)
    def set_playing(self, playing: bool):
        self.playing = playing
        self.set_symbol(*(('||', 'Pause') if playing else ('>', 'Play')), 'space bar')


class ProgressBar(QtWidgets.QWidget):
    "Position in the snippet. Click on it, or drag the mouse, to go to another one"
    moved = Signal(int)  # Frame

    COLOR = QtGui.QColor('#a9cdf0')  # Discreet, to not distract from the video
    BACKGROUND = QtGui.QColor(128, 128, 128, 50)
    HEIGHT = 8

    def __init__(self, parent: Optional[QtWidgets.QWidget] = None) -> None:
        super().__init__(parent)
        self.frame, self.n_frames = 0, 0
        self.frame_rate = 1.
        self.setMinimumWidth(80)
        self.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Expanding)
        self.setMouseTracking(True)  # The time under the cursor is displayed
        self.setAccessibleName('Position in the snippet')

    @Slot(int, int)
    def set_position(self, frame: int, n_frames: int):
        self.frame, self.n_frames = frame, n_frames
        self.setCursor(QtCore.Qt.PointingHandCursor if n_frames else QtCore.Qt.ArrowCursor)
        self.update()

    def frame_at(self, x: float) -> int:
        return min(max(int(x / self.width() * self.n_frames), 0), self.n_frames - 1)

    def describe(self, frame: int) -> str:
        "Times are the ones of the recording, and do not depend on the playback speed"
        return (f'{frame / self.frame_rate:.2f} s / {self.n_frames / self.frame_rate:.2f} s '
                f'(frame {frame + 1} / {self.n_frames})')

    def mousePressEvent(self, event: QtGui.QMouseEvent) -> None:
        if event.button() == QtCore.Qt.LeftButton and self.n_frames > 0:
            self.moved.emit(self.frame_at(event.position().x()))

    def mouseMoveEvent(self, event: QtGui.QMouseEvent) -> None:
        if self.n_frames == 0:
            return
        frame = self.frame_at(event.position().x())
        QtWidgets.QToolTip.showText(event.globalPosition().toPoint(), self.describe(frame), self)
        if event.buttons() & QtCore.Qt.LeftButton and frame != self.frame:
            self.moved.emit(frame)

    def paintEvent(self, event: QtGui.QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        # Easier to click than what is visible
        area = QRectF(0, (self.height() - self.HEIGHT) / 2, self.width(), self.HEIGHT)
        shape = QtGui.QPainterPath()
        shape.addRoundedRect(area, self.HEIGHT / 2, self.HEIGHT / 2)
        painter.fillPath(shape, self.BACKGROUND)
        if self.n_frames > 0:
            painter.setClipPath(shape)
            area.setWidth(self.width() * (self.frame + 1) / self.n_frames)
            painter.fillRect(area, self.COLOR)


class Player(QtWidgets.QWidget):
    play = Signal()
    stop = Signal()
    prev = Signal()
    next = Signal()
    speed_adjusted = Signal(int)

    # Positions of the slider, relative to the speed of the recording. The differences between them
    # are perceived as similar, unlike the ones of a linear scale
    SPEEDS = (.1, .2, .3, .5, .75, 1, 1.5, 2, 3, 4)
    DEFAULT_FRAME_RATE = 30  # If the one of the videos is not known

    def __init__(self, parent: Optional[QtWidgets.QWidget] = None) -> None:
        super().__init__(parent)
        self._frame_rate: float = self.DEFAULT_FRAME_RATE
        self.play_btn = PlayButton()
        self.speed_sl = QtWidgets.QSlider(QtCore.Qt.Horizontal)
        self.speed_sl.setRange(0, len(self.SPEEDS) - 1)
        self.speed_sl.setPageStep(1)
        self.speed_sl.setTickPosition(QtWidgets.QSlider.TicksBelow)
        self.speed_sl.setTickInterval(1)
        self.speed_sl.setFixedWidth(180)
        self.speed_sl.setValue(self.SPEEDS.index(1))
        self.speed_lbl = QtWidgets.QLabel()
        width = self.speed_lbl.fontMetrics().horizontalAdvance('×0.75 (000 fps)')
        self.speed_lbl.setMinimumWidth(width)
        self.normal_speed_btn = QtWidgets.QPushButton('&Normal speed')
        keys = [QtGui.QKeySequence(key).toString(QtGui.QKeySequence.NativeText)
                for key in ('Ctrl+Left', 'Ctrl+Right')]
        self.prev_frame_btn = SymbolButton('<|', 'Previous frame', keys[0])
        self.next_frame_btn = SymbolButton('|>', 'Next frame', keys[1])
        self.progress = ProgressBar()
        policy = self.progress.sizePolicy()
        policy.setRetainSizeWhenHidden(True)  # The other controls do not move
        self.progress.setSizePolicy(policy)
        # Otherwise the slider moves instead of changing segment with the arrow keys
        self.speed_sl.setFocusPolicy(QtCore.Qt.NoFocus)
        lyt = QtWidgets.QHBoxLayout(self)
        lyt.setContentsMargins(0, 0, 0, 0)
        lyt.addWidget(self.prev_frame_btn)
        lyt.addWidget(self.play_btn)
        lyt.addWidget(self.next_frame_btn)
        lyt.addSpacing(10)
        lyt.addWidget(self.progress, 1)
        lyt.addSpacing(20)
        lyt.addWidget(QtWidgets.QLabel('Playback speed'))
        lyt.addWidget(self.speed_sl)
        lyt.addWidget(self.speed_lbl)
        lyt.addWidget(self.normal_speed_btn)

        self.play_btn.clicked.connect(self.toggle)
        self.prev_frame_btn.clicked.connect(self.prev_frame)
        self.next_frame_btn.clicked.connect(self.next_frame)
        self.speed_sl.valueChanged.connect(self.update_speed)
        self.normal_speed_btn.clicked.connect(self.set_normal_speed)
        self.update_speed()

    @property
    def speed(self) -> float:
        "Relative to the speed of the recording"
        return self.SPEEDS[self.speed_sl.value()]

    @property
    def interval(self) -> int:
        "Time between two frames, in ms"
        return max(1, round(1000 / (self._frame_rate * self.speed)))

    def set_frame_rate(self, frame_rate: Optional[float]):
        "Frame rate at which the videos were recorded. None if it is not known"
        self._frame_rate = self.progress.frame_rate = frame_rate or self.DEFAULT_FRAME_RATE
        self.update_speed()

    @Slot()
    def set_normal_speed(self):
        self.speed_sl.setValue(self.SPEEDS.index(1))

    @Slot()
    def update_speed(self):
        self.speed_lbl.setText(f'×{self.speed:g} ({self._frame_rate * self.speed:.3g} fps)')
        self.normal_speed_btn.setEnabled(self.speed != 1)
        self.speed_adjusted.emit(self.interval)

    @Slot()
    def toggle(self):
        "Play, or pause if it is playing"
        (self.stop if self.play_btn.playing else self.play).emit()

    @Slot()
    def prev_frame(self):
        self.stop.emit()
        self.prev.emit()

    @Slot()
    def next_frame(self):
        self.stop.emit()
        self.next.emit()


class LabelButton(QtWidgets.QPushButton):
    "Name of a label. The background is blue when it is selected"
    STYLE = '''
        QPushButton { text-align: left; padding: 4px 8px; border: 1px solid transparent;
                      border-radius: 4px; background: transparent; }
        QPushButton:hover { background: rgba(26, 115, 232, 40); }
        QPushButton:focus { border-color: rgba(26, 115, 232, 150); }
        QPushButton:checked { background: #1a73e8; color: white; }
        QPushButton:checked:hover { background: #1765cc; }
        QPushButton:checked:focus { border-color: #0b3d82; }
        QPushButton:disabled { color: gray; }'''

    def __init__(self, text: str, parent: Optional[QtWidgets.QWidget] = None) -> None:
        super().__init__(text, parent)
        self.setCheckable(True)
        self.setStyleSheet(self.STYLE)


class LabelGroup(QtWidgets.QWidget):
    # Full label ("category - label"), and whether it is now checked
    label_toggled = Signal(str, bool)

    def __init__(self, category: Category, parent: Optional[QtWidgets.QWidget] = None) -> None:
        super().__init__(parent)
        lyt = QtWidgets.QHBoxLayout(self)
        group_box = QtWidgets.QGroupBox(category.name, self)
        grp_lyt = QtWidgets.QVBoxLayout(group_box)
        grp_lyt.setSpacing(2)
        self.buttons = {lbl: LabelButton(lbl, self) for lbl in category.labels}
        self.category = category
        self._full_label = category.full_label
        for lbl, btn in self.buttons.items():
            btn.toggled.connect(partial(self.label_toggled.emit, category.full_label(lbl)))
            grp_lyt.addWidget(btn)
        self.show_shortcuts({})
        grp_lyt.addStretch()
        lyt.addWidget(group_box)

    def show_shortcuts(self, shortcuts: Dict[str, str]):
        "Display the key of each full label"
        for lbl, btn in self.buttons.items():
            key = shortcuts.get(self._full_label(lbl), '')
            text = f'{lbl}  [{key}]' if key else lbl
            btn.setText(text.replace('&', '&&'))  # Otherwise, defines a shortcut

    def checked_labels(self) -> List[str]:
        "Full labels that are checked"
        return [self._full_label(lbl) for lbl, btn in self.buttons.items() if btn.isChecked()]

    def set_checked(self, labels: Iterable[str]):
        "Check these full labels and uncheck the other ones, without emitting any signal"
        for lbl, btn in self.buttons.items():
            btn.blockSignals(True)
            btn.setChecked(self._full_label(lbl) in labels)
            btn.blockSignals(False)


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

    def show_shortcuts(self, shortcuts: Dict[str, str]):
        for gp in self.groups.values():
            gp.show_shortcuts(shortcuts)

    def button(self, full_label: str) -> Optional[LabelButton]:
        for gp in self.groups.values():
            for lbl, btn in gp.buttons.items():
                if gp.category.full_label(lbl) == full_label:
                    return btn
        return None


class UserBox(QtWidgets.QComboBox):
    """Name of the current user: one of the list, or a new one"""

    def __init__(self, parent: Optional[QtWidgets.QWidget] = None) -> None:
        super().__init__(parent)
        self.setEditable(True)
        self.setInsertPolicy(QtWidgets.QComboBox.NoInsert)
        self.setCompleter(None)  # It would replace "mari" by "marie" while typing
        self.lineEdit().setPlaceholderText('Enter your name')
        self.editTextChanged.connect(self.show_if_empty)
        self.show_if_empty()

    @Slot()
    def show_if_empty(self):
        "Highlight the field until there is a name"
        empty = self.currentText().strip() == ''
        self.lineEdit().setStyleSheet('background-color: #ffe082; color: black;' if empty else '')

    def set_users(self, users: List[str]):
        "Change the list, but not the current name"
        if users == [self.itemText(ix) for ix in range(self.count())]:
            return
        name = self.currentText()
        self.blockSignals(True)
        self.clear()
        self.addItems(users)
        self.setCurrentIndex(self.findText(name))
        self.setEditText(name)
        self.blockSignals(False)

    def wheelEvent(self, event: QtGui.QWheelEvent) -> None:
        event.ignore()  # The user must not change by accident


class Separator(QtWidgets.QWidget):
    """Vertical line between widgets of the same row"""

    def __init__(self, parent: Optional[QtWidgets.QWidget] = None) -> None:
        super().__init__(parent)
        self.setFixedWidth(21)

    def paintEvent(self, event: QtGui.QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setPen(self.palette().mid().color())
        x = self.width() // 2
        painter.drawLine(x, 2, x, self.height() - 3)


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
        text_format = QtGui.QTextCharFormat()
        text_format.setForeground(self.level_color(record.levelno))
        self.setCurrentCharFormat(text_format)
        # Lines after the first one are aligned with it
        self.appendPlainText(f'{time}  ' + f'\n{" " * 10}'.join(lines))
        self.viewport().repaint()  # Also displayed during a long function

    def level_color(self, level: int) -> QtGui.QColor:
        "Orange for warnings and red for errors, readable with light and dark themes"
        is_dark = self.palette().base().color().lightness() < 128
        if level >= logging.ERROR:
            return QtGui.QColor('#ff6b6b' if is_dark else '#c62828')
        if level >= logging.WARNING:
            return QtGui.QColor('#ffa726' if is_dark else '#d35400')
        return self.palette().text().color()

    def disconnect_logger(self):
        self._logger.removeHandler(self._handler)


class Navigator(QtWidgets.QWidget):
    previous = QtCore.Signal()
    next = QtCore.Signal()
    pressed = QtCore.Signal(int)  # Before the click. -1 for the previous snippet, 1 for the next
    released = QtCore.Signal()

    def __init__(self, parent: Optional[QtWidgets.QWidget] = None) -> None:
        super().__init__(parent)
        lyt = QtWidgets.QHBoxLayout(self)
        self.prev_btn = QtWidgets.QPushButton('Previous snippet')
        self.next_btn = QtWidgets.QPushButton('Next snippet')
        lyt.addWidget(self.prev_btn)
        lyt.addWidget(self.next_btn)
        self.prev_btn.clicked.connect(self._previous_clicked)
        self.next_btn.clicked.connect(self._next_clicked)
        self.prev_btn.pressed.connect(partial(self.pressed.emit, -1))
        self.next_btn.pressed.connect(partial(self.pressed.emit, 1))
        self.prev_btn.released.connect(self.released)
        self.next_btn.released.connect(self.released)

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
                 'document. You can then create an annotation file from your snippets folder: '
                 '<i>File &gt; New annotation file</i>.', self.import_btn),
                ('<b>To continue a project</b>, open its annotation file. It contains the labels.',
                 self.open_btn)]:
            label = QtWidgets.QLabel(text)
            label.setWordWrap(True)
            lyt.addWidget(label)
            lyt.addWidget(btn)
            lyt.addSpacing(25)
        lyt.addStretch()
        self.setMinimumWidth(350)


class NamePatternDialog(QtWidgets.QDialog):
    """
    Lets the user describe how to read information in the names of the videos, with a table. What
    is found in the names is displayed while typing. If accepted, the result is in `pattern`.
    """
    MAX_ROWS = 100
    HELP = (
        'Describe the names of your videos, to save the date, the subject... of each snippet in '
        'the annotation file. In the <b>string</b> line, replace each piece of information by '
        'letters. Then give the letters of each field, separated by a tab. Fields can have any '
        'name, and other lines can be added.<br><br>'
        'Only the useful part of the name is needed. Each letter stands for one letter or digit. '
        'Add <b>+</b> if there can be more, e.g. AA+, and use <b>*</b> for anything.')
    EXAMPLE = ('string\tDDDDDDDD_SS_TT_AAAA\ndate\tDDDDDDDD\nsession\tSS\ntrial\tTT\n'
               'subject\tAAAA')

    def __init__(self, names: List[SnippetNames], text: str,
                 parent: Optional[QtWidgets.QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle('Information from the names of the videos')
        self.names = names
        self.pattern: Optional[NamePattern] = None
        help_lbl = QtWidgets.QLabel(self.HELP)
        help_lbl.setWordWrap(True)
        font = QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.FixedFont)
        self.text_edit = QtWidgets.QPlainTextEdit()
        self.example_edit = QtWidgets.QPlainTextEdit(self.EXAMPLE)
        self.example_edit.setReadOnly(True)
        self.example_edit.setEnabled(False)
        for edit in (self.text_edit, self.example_edit):
            edit.setFont(font)
            edit.setTabStopDistance(10 * QtGui.QFontMetricsF(font).horizontalAdvance('0'))
            edit.setLineWrapMode(QtWidgets.QPlainTextEdit.NoWrap)
            edit.setMinimumHeight(8 * QtGui.QFontMetrics(font).lineSpacing())
        self.message_lbl = QtWidgets.QLabel()
        self.message_lbl.setTextFormat(QtCore.Qt.PlainText)
        self.message_lbl.setWordWrap(True)
        self.table = QtWidgets.QTableWidget()
        self.table.setEditTriggers(QtWidgets.QTableWidget.NoEditTriggers)
        self.table.verticalHeader().hide()
        self.buttons = QtWidgets.QDialogButtonBox()
        self.apply_btn = self.buttons.addButton('&Apply', QtWidgets.QDialogButtonBox.AcceptRole)
        self.buttons.addButton('&Cancel', QtWidgets.QDialogButtonBox.RejectRole)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        lyt = QtWidgets.QGridLayout(self)
        lyt.addWidget(help_lbl, 0, 0, 1, 2)
        lyt.addWidget(QtWidgets.QLabel('Your names:'), 1, 0)
        lyt.addWidget(QtWidgets.QLabel('Example, for 20211213_02_07_RF12:'), 1, 1)
        lyt.addWidget(self.text_edit, 2, 0)
        lyt.addWidget(self.example_edit, 2, 1)
        lyt.addWidget(self.message_lbl, 3, 0, 1, 2)
        lyt.addWidget(self.table, 4, 0, 1, 2)
        lyt.addWidget(self.buttons, 5, 0, 1, 2)
        lyt.setColumnStretch(0, 3)
        lyt.setColumnStretch(1, 2)
        lyt.setRowStretch(4, 1)
        self.resize(900, 700)
        self.text_edit.textChanged.connect(self.update_preview)
        self.text_edit.setPlainText(text)

    @Slot()
    def update_preview(self):
        "Read the names with the current text. The ones that do not match come first"
        fields: List[str] = []
        try:
            self.pattern = NamePattern.from_text(self.text_edit.toPlainText())
        except ValueError as e:
            self.pattern = None
            rows = [(names.snippet, None) for names in self.names]
            message = str(e)
        else:
            fields = self.pattern.fields
            rows = [(names.snippet, self.pattern.read_snippet(names)) for names in self.names]
            rows.sort(key=lambda row: row[1] is not None)
            n_found = sum(values is not None for _, values in rows)
            message = self.pattern.describe_matches(n_found, len(rows))
            if 0 < n_found < len(rows):
                message += '. Otherwise, the fields of the other names will be empty'
            if n_found == 0:
                self.pattern = None
        if len(rows) > self.MAX_ROWS:
            message += f' (the first {self.MAX_ROWS} are displayed)'
        self.message_lbl.setText(message)
        self.apply_btn.setEnabled(self.pattern is not None)
        rows = rows[:self.MAX_ROWS]
        self.table.clear()
        self.table.setRowCount(len(rows))
        self.table.setColumnCount(1 + len(fields))
        self.table.setHorizontalHeaderLabels(['Name', *fields])
        for ix, (name, values) in enumerate(rows):
            texts = [name, *(values[field] if values else '-' for field in fields)]
            for column, text in enumerate(texts):
                self.table.setItem(ix, column, QtWidgets.QTableWidgetItem(text))
        self.table.resizeColumnsToContents()


class NameTable(QtWidgets.QTableWidget):
    """
    Small table with the fields, their letters, and their value in the current snippet. There is
    always an empty line at the end, to add a field.
    """
    edited = Signal()

    def __init__(self, parent: Optional[QtWidgets.QWidget] = None) -> None:
        super().__init__(0, 3, parent)
        self.setHorizontalHeaderLabels(['Field', 'Letters', 'This snippet'])
        self.setWordWrap(False)  # Otherwise, long names are cut at the first separator
        self.verticalHeader().hide()
        self.verticalHeader().setDefaultSectionSize(self.fontMetrics().height() + 8)
        self.verticalHeader().setMinimumSectionSize(self.fontMetrics().height() + 8)
        header = self.horizontalHeader()
        header.setSectionResizeMode(QtWidgets.QHeaderView.ResizeToContents)
        header.setSectionResizeMode(1, QtWidgets.QHeaderView.Stretch)
        self.setMinimumWidth(100)
        self.cellChanged.connect(self.cell_edited)

    def text(self) -> str:
        "One line per row, with a tab between the field and its letters"
        rows = [[self.item(row, column).text().strip() for column in range(2)]
                for row in range(self.rowCount())]
        return '\n'.join('\t'.join(row) for row in rows if any(row))

    def set_text(self, text: str):
        self.blockSignals(True)
        self.setRowCount(0)
        for line in text.splitlines():
            if line.strip():
                name, *letters = line.split('\t' if '\t' in line else None, 1)
                self.add_row(name.strip(), letters[0].strip() if letters else '')
        self.add_row()
        self.blockSignals(False)
        self.edited.emit()

    def add_row(self, name: str = '', letters: str = ''):
        row = self.rowCount()
        self.insertRow(row)
        for column, text in enumerate((name, letters, '')):
            self.setItem(row, column, QtWidgets.QTableWidgetItem(text))
        value = self.item(row, 2)
        value.setFlags(value.flags() & ~QtCore.Qt.ItemIsEditable)

    def show_values(self, values: Dict[str, str]):
        "Display the value of each field for the current snippet"
        self.blockSignals(True)
        for row in range(self.rowCount()):
            name = self.item(row, 0).text().strip()
            self.item(row, 2).setText(values.get(name, values.get(name.lower(), '')))
            for column in range(3):
                self.item(row, column).setToolTip(self.item(row, column).text())
        self.blockSignals(False)
        self.viewport().update()
        self.resizeColumnToContents(2)

    @Slot(int, int)
    def cell_edited(self, row: int, column: int):
        if row == self.rowCount() - 1 and self.item(row, column).text().strip():
            self.blockSignals(True)
            self.add_row()
            self.blockSignals(False)
        self.edited.emit()

    def event(self, event: QtCore.QEvent) -> bool:
        # Letters are typed in the table, and are not the keyboard shortcuts of the labels. Same
        # thing for the arrows, which change the snippet otherwise
        if event.type() == QtCore.QEvent.ShortcutOverride:
            modifiers = event.modifiers() & ~(QtCore.Qt.ShiftModifier | QtCore.Qt.KeypadModifier)
            if (modifiers == QtCore.Qt.NoModifier and event.key() != QtCore.Qt.Key_F1
                    or event.matches(QtGui.QKeySequence.Paste)):
                event.accept()
                return True
        return super().event(event)

    def keyPressEvent(self, event: QtGui.QKeyEvent) -> None:
        if event.matches(QtGui.QKeySequence.Paste):
            self.paste(QtWidgets.QApplication.clipboard().text())
        elif event.key() in (QtCore.Qt.Key_Delete, QtCore.Qt.Key_Backspace):
            for item in self.selectedItems():
                if item.column() < 2:
                    item.setText('')
        else:
            super().keyPressEvent(event)

    def paste(self, text: str):
        "A whole table replaces this one. Otherwise, only the current cell changes"
        if len(text.split('\n')) > 1 and STRING in text.lower():
            self.set_text(text)
        elif self.currentItem() is not None and self.currentColumn() < 2 and text.strip():
            self.currentItem().setText(text.strip().splitlines()[0])


class NamePanel(QtWidgets.QWidget):
    """
    Section that can be folded, to describe the names of the videos and see what is found in the
    one of the current snippet.
    """
    applied = Signal(object)  # NamePattern
    show_all = Signal()  # Ask for the window with all the names

    def __init__(self, parent: Optional[QtWidgets.QWidget] = None) -> None:
        super().__init__(parent)
        self.names: List[SnippetNames] = []
        self.name = SnippetNames('', '')
        self.pattern: Optional[NamePattern] = None
        self._saved = ''  # Text of the pattern of the annotation file
        self.fold_btn = QtWidgets.QToolButton()
        self.fold_btn.setText('Information from the names')
        self.fold_btn.setToolTip('Describe the names of your videos, to save the date, the '
                                 'subject... of each snippet in the annotation file')
        self.fold_btn.setCheckable(True)
        self.fold_btn.setAutoRaise(True)
        self.fold_btn.setToolButtonStyle(QtCore.Qt.ToolButtonTextBesideIcon)
        self.fold_btn.toggled.connect(self.unfold)
        self.content = QtWidgets.QWidget()
        self.table = NameTable()
        self.table.edited.connect(self.update_values)
        self.table.setToolTip('In the first line, replace each piece of information of the name '
                              'by letters. Then give the letters of each field')
        self.table.setFixedHeight(7 * self.table.verticalHeader().defaultSectionSize()
                                  + self.table.horizontalHeader().sizeHint().height())
        self.message_lbl = QtWidgets.QLabel()
        self.message_lbl.setTextFormat(QtCore.Qt.PlainText)
        self.message_lbl.setWordWrap(True)
        self.message_lbl.setMinimumHeight(2 * self.message_lbl.fontMetrics().lineSpacing())
        self.apply_btn = QtWidgets.QPushButton('Apply to all snippets')
        self.apply_btn.clicked.connect(self.apply_clicked)
        self.all_btn = QtWidgets.QPushButton('Help and preview...')
        self.all_btn.clicked.connect(self.show_all_clicked)
        content_lyt = QtWidgets.QGridLayout(self.content)
        content_lyt.setContentsMargins(0, 0, 0, 0)
        content_lyt.addWidget(self.table, 0, 0, 1, 2)
        content_lyt.addWidget(self.message_lbl, 1, 0, 1, 2)
        content_lyt.addWidget(self.apply_btn, 2, 0)
        content_lyt.addWidget(self.all_btn, 2, 1)
        lyt = QtWidgets.QVBoxLayout(self)
        lyt.addWidget(self.fold_btn)
        lyt.addWidget(self.content)
        self.unfold(False)

    @Slot(bool)
    def unfold(self, unfolded: bool):
        self.fold_btn.setChecked(unfolded)
        self.fold_btn.setArrowType(QtCore.Qt.DownArrow if unfolded else QtCore.Qt.RightArrow)
        self.content.setVisible(unfolded)

    def set_names(self, names: List[SnippetNames], text: str, saved: bool):
        "Names of all the snippets, and table. saved: it is the one of the annotation file"
        self.names = names
        self.name = names[0]
        self._saved = text if saved else ''
        self.table.set_text(text)

    def show_name(self, name: SnippetNames):
        "Name of the current snippet. It is also the text to fill, until the user changes it"
        is_unchanged = self.text() == first_text(self.name.snippet)
        self.name = name
        if is_unchanged:
            self.table.set_text(first_text(name.snippet))
        else:
            self.update_values()

    def text(self) -> str:
        return self.table.text()

    @Slot()
    def update_values(self):
        self.pattern = None
        values: Dict[str, str] = {}
        if not self.names:
            message = ''
        else:
            try:
                pattern = NamePattern.from_text(self.text())
            except ValueError as e:
                message = str(e)
            else:
                values = pattern.read_snippet(self.name) or dict.fromkeys(pattern.codes, '-')
                n_found = sum(pattern.read_snippet(name) is not None for name in self.names)
                message = pattern.describe_matches(n_found, len(self.names))
                if pattern.to_text() == self._saved:
                    message += ', saved'
                elif n_found > 0:
                    self.pattern = pattern
        self.table.show_values(values)
        self.message_lbl.setText(message)
        self.apply_btn.setEnabled(self.pattern is not None)

    @Slot()
    def apply_clicked(self):
        self.apply_btn.setFocus()  # Ends the edition of a cell
        if self.pattern is not None:
            self.applied.emit(self.pattern)

    @Slot()
    def show_all_clicked(self):
        self.all_btn.setFocus()
        self.show_all.emit()


class SnippetsDialog(QtWidgets.QDialog):
    """
    Shows how the names of the videos of a folder are read, before using it. The user can choose
    another possibility, or describe the names with a table.

    If accepted, the result is in `reading`, and in `pattern` if the table was used.
    """
    MAX_ROWS = 100
    HELP = ('In the <b>string</b> line, replace each piece of information of the name by letters, '
            'then give the letters of each field. The videos whose names only differ by the '
            '<b>camera</b> are a snippet. Each letter stands for one letter or digit. Add '
            '<b>+</b> if there can be more, e.g. C+, and use <b>*</b> for anything.')

    def __init__(self, names: List[str], readings: List[Reading], text: str = '',
                 parent: Optional[QtWidgets.QWidget] = None) -> None:
        "text: table to use first, instead of the first reading"
        super().__init__(parent)
        self.setWindowTitle('Content of the folder')
        self.names = sorted(names)
        self.readings = readings
        self.reading: Optional[Reading] = None
        self.pattern: Optional[NamePattern] = None
        self.choice_cb = QtWidgets.QComboBox()
        for reading in readings:
            problem = '' if reading.is_valid() else ' (with problems)'
            self.choice_cb.addItem(describe(reading.snippets) + problem)
        self.choice_cb.addItem('Something else: describe the names with a table')
        # The names of the cameras can be long
        self.choice_cb.setSizeAdjustPolicy(QtWidgets.QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.choice_cb.setMinimumContentsLength(40)
        self.help_lbl = QtWidgets.QLabel(self.HELP)
        self.help_lbl.setWordWrap(True)
        self.name_table = NameTable()
        self.name_table.setHorizontalHeaderLabels(['Field', 'Letters', 'First video'])
        self.name_table.setMinimumHeight(8 * self.name_table.verticalHeader().defaultSectionSize())
        self.name_table.set_text(text or first_text(self.names[0], with_camera=True))
        self.message_lbl = QtWidgets.QLabel()
        self.message_lbl.setTextFormat(QtCore.Qt.PlainText)
        self.message_lbl.setWordWrap(True)
        self.preview = QtWidgets.QTableWidget()
        self.preview.setEditTriggers(QtWidgets.QTableWidget.NoEditTriggers)
        self.preview.verticalHeader().hide()
        self.buttons = QtWidgets.QDialogButtonBox()
        self.ok_btn = self.buttons.addButton('&Use this', QtWidgets.QDialogButtonBox.AcceptRole)
        self.buttons.addButton('&Cancel', QtWidgets.QDialogButtonBox.RejectRole)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        lyt = QtWidgets.QVBoxLayout(self)
        lyt.addWidget(QtWidgets.QLabel('INSpECT separates the snippets and the cameras from the '
                                       'names of the videos. Is this correct?'))
        for widget in (self.choice_cb, self.help_lbl, self.name_table, self.message_lbl):
            lyt.addWidget(widget)
        lyt.addWidget(self.preview, 1)
        lyt.addWidget(self.buttons)
        self.resize(900, 650)
        self.choice_cb.setCurrentIndex(len(readings) if text or not readings else 0)
        self.choice_cb.currentIndexChanged.connect(self.update_preview)
        self.name_table.edited.connect(self.update_preview)
        self.update_preview()

    def uses_table(self) -> bool:
        return self.choice_cb.currentIndex() == len(self.readings)

    @Slot()
    def update_preview(self):
        "Read the names in the way that was chosen. Problems come first"
        self.reading = self.pattern = None
        self.help_lbl.setVisible(self.uses_table())
        self.name_table.setVisible(self.uses_table())
        error = ''
        if self.uses_table():
            try:
                self.pattern = NamePattern.from_text(self.name_table.text())
                self.reading = self.pattern.group(self.names)
            except ValueError as e:
                self.pattern, error = None, str(e)
            values = self.pattern.read(self.names[0]) if self.pattern else None
            self.name_table.show_values(values or {})
        else:
            self.reading = self.readings[self.choice_cb.currentIndex()]
        self.message_lbl.setText(error or self.describe_reading())
        self.ok_btn.setEnabled(self.reading is not None and self.reading.is_valid()
                               and self.is_useful())
        self.show_reading()

    def is_useful(self) -> bool:
        "Without a camera, the names do not have to match, but some of them should"
        return self.pattern is None or any(self.pattern.read(name) for name in self.names)

    def describe_reading(self) -> str:
        n_missing = sum(len(cameras) for cameras in self.reading.missing().values())
        problems = []
        if self.reading.unmatched:
            problems.append(f'{len(self.reading.unmatched)} of the {len(self.names)} videos have '
                            'a name that is not like this')
        if n_missing:
            problems.append(f'{n_missing} missing video{"s" * (n_missing > 1)}')
        if problems:
            return (f'This folder can not be used in this way: {", ".join(problems)}. Correct the '
                    'folder, or choose something else above.')
        text = describe(self.reading.snippets)
        if not self.is_useful():
            return self.pattern.describe_matches(0, len(self.names))
        if self.pattern is not None:
            if CAMERA not in self.pattern.codes:
                text += '. Add a "camera" line if there are several cameras'
            n_unread = sum(self.pattern.read(name) is None for name in self.names)
            if n_unread:
                text += f'. {n_unread} names are not like this, their fields will be empty'
        return text

    def show_reading(self):
        "One row per snippet, with its cameras and its fields"
        self.preview.clear()
        self.preview.setRowCount(0)
        self.preview.setColumnCount(0)
        if self.reading is None:
            return
        cameras, missing = self.reading.cameras(), self.reading.missing()
        fields = self.pattern.fields if self.pattern else []
        rows = [[name, *['not like this'] * len(cameras)] for name in self.reading.unmatched]
        uids = sorted(self.reading.snippets, key=lambda uid: (uid not in missing, uid))
        for uid in uids[:self.MAX_ROWS]:
            videos = self.reading.snippets[uid]
            values = self.pattern.read(next(iter(videos.values()))) if self.pattern else None
            rows.append([uid, *('found' if camera in videos else 'MISSING' for camera in cameras),
                         *(values[field] if values else '-' for field in fields)])
        n_rows = len(self.reading.unmatched) + len(uids)
        rows = rows[:self.MAX_ROWS]
        if n_rows > len(rows):
            rows.append([f'... and {n_rows - len(rows)} more'])
        titles = [f'Camera {camera}' if camera else 'Camera' for camera in cameras]
        self.preview.setColumnCount(1 + len(cameras) + len(fields))
        self.preview.setHorizontalHeaderLabels(['Snippet', *titles, *fields])
        self.preview.setRowCount(len(rows))
        problem = QtGui.QColor('#c62828' if self.palette().base().color().lightness() > 128
                               else '#ff6b6b')
        for row, texts in enumerate(rows):
            for column, text in enumerate(texts):
                item = QtWidgets.QTableWidgetItem(text)
                if text in ('MISSING', 'not like this') and 0 < column <= len(cameras):
                    item.setForeground(problem)
                self.preview.setItem(row, column, item)
        self.preview.resizeColumnsToContents()


class LabelTree(QtWidgets.QTreeWidget):
    """
    Categories and their labels, that can be dragged to another position.

    Labels stay in their category: the category is a part of their name in the annotations. The
    tree does not change by itself, it only asks for it.
    """
    moved = Signal(str, str, int)  # Category, label (empty to move the category), new position

    def __init__(self, parent: Optional[QtWidgets.QWidget] = None) -> None:
        super().__init__(parent)
        self.setHeaderHidden(True)
        self.setExpandsOnDoubleClick(False)
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDropIndicatorShown(False)  # Replaced by a line, where the item can be dropped
        self._line: Optional[int] = None
        self._position: Optional[int] = None

    @staticmethod
    def names(item: Optional[QtWidgets.QTreeWidgetItem]) -> Tuple[str, str]:
        "Category and label. The label is empty for a category, and both if there is no item"
        if item is None:
            return '', ''
        if item.parent() is None:
            return item.text(0), ''
        return item.parent().text(0), item.text(0)

    def siblings(self, item: QtWidgets.QTreeWidgetItem) -> List[QtWidgets.QTreeWidgetItem]:
        "Items between which this one can be moved, including itself"
        parent = item.parent() or self.invisibleRootItem()
        return [parent.child(ix) for ix in range(parent.childCount())]

    def position(self, item: QtWidgets.QTreeWidgetItem) -> int:
        return self.siblings(item).index(item)

    def move_by(self, item: QtWidgets.QTreeWidgetItem, step: int):
        self.move_to(item, self.position(item) + step)

    def move_to(self, item: QtWidgets.QTreeWidgetItem, position: int):
        if position != self.position(item) and 0 <= position < len(self.siblings(item)):
            self.moved.emit(*self.names(item), position)

    def full_rect(self, item: QtWidgets.QTreeWidgetItem) -> QtCore.QRect:
        "Including the labels of a category"
        rect = self.visualItemRect(item)
        if item.isExpanded() and item.childCount() > 0:
            rect = rect.united(self.visualItemRect(item.child(item.childCount() - 1)))
        return rect

    def drop_target(self, item: QtWidgets.QTreeWidgetItem,
                    pos: QtCore.QPoint) -> Tuple[Optional[int], Optional[int]]:
        "New position of the item if it is dropped here, and height of the line. None if it can't"
        parent = item.parent()
        if parent is not None:
            below = self.itemAt(pos)
            if below is None:  # Under the last category
                below = self.topLevelItem(self.topLevelItemCount() - 1)
            if parent not in (below, below.parent()):
                return None, None
        siblings = self.siblings(item)
        rects = [self.full_rect(sibling) for sibling in siblings]
        n_before = sum(rect.center().y() < pos.y() for rect in rects)
        line = rects[n_before].top() if n_before < len(rects) else rects[-1].bottom()
        # The item leaves its place
        return n_before - (n_before > siblings.index(item)), line

    def startDrag(self, actions: QtCore.Qt.DropActions) -> None:
        item = self.currentItem()
        if item is None:
            return
        drag = QtGui.QDrag(self)
        drag.setMimeData(self.mimeData([item]))
        drag.setPixmap(self.viewport().grab(self.visualItemRect(item)))
        self._position = None
        drag.exec(QtCore.Qt.MoveAction)
        self.show_line(None)
        # After the end of the drag, as all the items are replaced
        if self._position is not None:
            self.move_to(item, self._position)

    def dragEnterEvent(self, event: QtGui.QDragEnterEvent) -> None:
        event.setAccepted(event.source() is self)

    def dragMoveEvent(self, event: QtGui.QDragMoveEvent) -> None:
        super().dragMoveEvent(event)  # Scrolls near the edges
        position, line = None, None
        if event.source() is self:
            position, line = self.drop_target(self.currentItem(), event.position().toPoint())
        self.show_line(line)
        event.setAccepted(position is not None)

    def dragLeaveEvent(self, event: QtGui.QDragLeaveEvent) -> None:
        super().dragLeaveEvent(event)
        self.show_line(None)

    def dropEvent(self, event: QtGui.QDropEvent) -> None:
        self.stopAutoScroll()
        self.setState(self.State.NoState)
        if event.source() is self:
            self._position, _ = self.drop_target(self.currentItem(), event.position().toPoint())
        event.setAccepted(self._position is not None)

    def show_line(self, line: Optional[int]):
        self._line = line
        self.viewport().update()

    def paintEvent(self, event: QtGui.QPaintEvent) -> None:
        super().paintEvent(event)
        if self._line is not None:
            painter = QPainter(self.viewport())
            painter.setPen(QtGui.QPen(self.palette().highlight().color(), 2))
            y = max(self._line, 1)
            painter.drawLine(0, y, self.viewport().width(), y)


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
    move_category = Signal(str, int)  # Category, new position
    move_label = Signal(str, str, int)  # Category, label, new position in the category

    def __init__(self, parent: Optional[QtWidgets.QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle('Edit labels')
        self.tree = LabelTree(self)
        self.tree.moved.connect(self.item_moved)
        self.tree.currentItemChanged.connect(self.update_buttons)
        self.tree.itemDoubleClicked.connect(self.rename_clicked)
        info = QtWidgets.QLabel('Changes are applied immediately, to the labels and to the '
                                'existing annotations. Drag a category or a label to move it.')
        info.setWordWrap(True)
        self.add_category_btn = QtWidgets.QPushButton('Add a &category...')
        self.add_label_btn = QtWidgets.QPushButton('Add a &label...')
        self.rename_btn = QtWidgets.QPushButton('&Rename...')
        self.up_btn = QtWidgets.QPushButton('Move &up')
        self.down_btn = QtWidgets.QPushButton('Move do&wn')
        self.delete_btn = QtWidgets.QPushButton('&Delete...')
        self.close_btn = QtWidgets.QPushButton('Close')
        self.add_category_btn.clicked.connect(self.add_category_clicked)
        self.add_label_btn.clicked.connect(self.add_label_clicked)
        self.rename_btn.clicked.connect(self.rename_clicked)
        self.up_btn.clicked.connect(lambda: self.tree.move_by(self.tree.currentItem(), -1))
        self.down_btn.clicked.connect(lambda: self.tree.move_by(self.tree.currentItem(), 1))
        self.delete_btn.clicked.connect(self.delete_clicked)
        self.close_btn.clicked.connect(self.accept)
        btn_lyt = QtWidgets.QVBoxLayout()
        for btn in (self.add_category_btn, self.add_label_btn, self.rename_btn, self.up_btn,
                    self.down_btn, self.delete_btn):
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
        return self.tree.names(self.tree.currentItem())

    @Slot()
    def update_buttons(self):
        category, _ = self.selected()
        for btn in (self.add_label_btn, self.rename_btn, self.delete_btn):
            btn.setEnabled(category != '')
        item = self.tree.currentItem()
        self.up_btn.setEnabled(item is not None and self.tree.position(item) > 0)
        self.down_btn.setEnabled(
            item is not None and self.tree.position(item) < len(self.tree.siblings(item)) - 1)

    @Slot(str, str, int)
    def item_moved(self, category: str, label: str, position: int):
        if label:
            self.move_label.emit(category, label, position)
        else:
            self.move_category.emit(category, position)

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


class DialogLabel(QtWidgets.QPushButton):
    """Label that can be clicked in a dialog, with a color and a text before its name"""

    def __init__(self, label: str, parent: Optional[QtWidgets.QWidget] = None) -> None:
        super().__init__(parent)
        self.label = label
        self.condition: Optional[Condition] = None
        self.setAutoDefault(False)
        self.show_state()

    def show_state(self, prefix: str = '', style: str = 'border: 1px solid transparent;'):
        text = f'{prefix}  {self.label}' if prefix else self.label
        self.setText(text.replace('&', '&&'))
        self.setStyleSheet('QPushButton { text-align: left; padding: 3px 6px; border-radius: 3px; '
                           f'{style} }} QPushButton:hover {{ border: 1px solid gray; }}')

    def set_condition(self, condition: Optional[Condition]):
        self.condition = condition
        if condition is None:
            self.show_state()
        else:
            self.show_state(condition.symbol, condition.style())


class LabelGrid(QtWidgets.QScrollArea):
    """Labels of all the categories, to choose them in a dialog"""
    label_clicked = Signal(str)  # Full label

    def __init__(self, categories: List[Category],
                 parent: Optional[QtWidgets.QWidget] = None) -> None:
        super().__init__(parent)
        self.labels: Dict[str, DialogLabel] = {}  # By full label
        labels_wdg = QtWidgets.QWidget()
        labels_lyt = QtWidgets.QGridLayout(labels_wdg)
        for ix, cat in enumerate(categories):
            box = QtWidgets.QGroupBox(cat.name)
            box_lyt = QtWidgets.QVBoxLayout(box)
            box_lyt.setSpacing(2)
            for label in cat.labels:
                btn = DialogLabel(label)
                full_label = cat.full_label(label)
                btn.clicked.connect(partial(self.label_clicked.emit, full_label))
                box_lyt.addWidget(btn)
                self.labels[full_label] = btn
            box_lyt.addStretch()
            labels_lyt.addWidget(box, ix // 3, ix % 3)
        self.setWidget(labels_wdg)
        self.setWidgetResizable(True)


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
        self.area = LabelGrid(categories)
        self.area.label_clicked.connect(self.label_clicked)
        self.labels = self.area.labels
        self.not_seen_cb = QtWidgets.QCheckBox('Only the snippets that you have not seen &yet')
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
        lyt.addWidget(self.not_seen_cb)
        self.no_label_cb = QtWidgets.QCheckBox(
            'Only the snippets that you have seen, without any &label')
        lyt.addWidget(self.no_label_cb)
        self.no_label_cb.toggled.connect(self.update_result)
        # Not both of them
        self.no_label_cb.clicked.connect(lambda: self.not_seen_cb.setChecked(False))
        self.not_seen_cb.clicked.connect(lambda: self.no_label_cb.setChecked(False))
        lyt.addWidget(self.description_lbl)
        lyt.addLayout(btn_lyt)
        self.resize(780, 760)
        self.not_seen_cb.toggled.connect(self.update_result)
        self.show_filter(current or LabelFilter())

    def show_filter(self, label_filter: LabelFilter, *_):
        for full_label, btn in self.labels.items():
            btn.set_condition(MUST_HAVE if full_label in label_filter.all_of else
                              AT_LEAST_ONE if full_label in label_filter.any_of else
                              MUST_NOT_HAVE if full_label in label_filter.none_of else None)
        self.not_seen_cb.setChecked(label_filter.not_seen)
        self.no_label_cb.setChecked(label_filter.no_label)
        self.update_result()

    def filter(self) -> LabelFilter:
        if self.not_seen_cb.isChecked():
            return LabelFilter(not_seen=True)
        if self.no_label_cb.isChecked():
            return LabelFilter(no_label=True)
        return LabelFilter(*(tuple(label for label, btn in self.labels.items()
                                   if btn.condition == condition) for condition in CONDITIONS))

    @Slot(str)
    def label_clicked(self, full_label: str):
        btn = self.labels[full_label]
        condition = next(c for c, b in self.condition_btns.items() if b.isChecked())
        btn.set_condition(None if btn.condition == condition else condition)
        self.update_result()

    @Slot()
    def update_result(self):
        "Display the number of matching snippets. There must be some to apply the filter"
        self.area.setEnabled(not self.not_seen_cb.isChecked()
                             and not self.no_label_cb.isChecked())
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


def simplify_key(key: str) -> str:
    """
    Name of a key, without Shift if it is only used to type a digit or a symbol: which ones need it
    depends on the keyboard. "Shift+1" is "1" on a French keyboard, and "Shift+W" is not modified.
    """
    symbol = key.removeprefix('Shift+')
    return symbol if len(symbol) == 1 and not symbol.isalpha() else key


class ShortcutDialog(QtWidgets.QDialog):
    """
    Choice of a keyboard key for each label: click on a label, then press a key.

    Parameters
    ----------
    categories: list of Category
    shortcuts: dict
        Current key of the full labels that have one
    reserved: collection of str
        Keys that are already used by the application
    """
    # They are needed to use the interface with the keyboard
    NAVIGATION_KEYS = (QtCore.Qt.Key_Space, QtCore.Qt.Key_Tab, QtCore.Qt.Key_Backtab,
                       QtCore.Qt.Key_Return, QtCore.Qt.Key_Enter, QtCore.Qt.Key_Up,
                       QtCore.Qt.Key_Down, QtCore.Qt.Key_Left, QtCore.Qt.Key_Right,
                       QtCore.Qt.Key_Escape)
    MODIFIER_KEYS = (QtCore.Qt.Key_Shift, QtCore.Qt.Key_Control, QtCore.Qt.Key_Alt,
                     QtCore.Qt.Key_AltGr, QtCore.Qt.Key_Meta, QtCore.Qt.Key_CapsLock,
                     QtCore.Qt.Key_NumLock, QtCore.Qt.Key_unknown, 0)

    def __init__(self, categories: List[Category], shortcuts: Dict[str, str],
                 reserved: Iterable[str] = (),
                 parent: Optional[QtWidgets.QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle('Keyboard shortcuts of the labels')
        self._reserved = set(reserved)
        self.selected = ''  # Full label
        self.area = LabelGrid(categories)
        self.area.label_clicked.connect(self.select)
        self.labels = self.area.labels
        self.shortcuts = {lb: simplify_key(key) for lb, key in shortcuts.items()
                          if lb in self.labels}
        self.message_lbl = QtWidgets.QLabel()
        self.message_lbl.setWordWrap(True)
        self.remove_btn = QtWidgets.QPushButton('&Remove the shortcut')
        self.remove_all_btn = QtWidgets.QPushButton('Remove &all')
        self.cancel_btn = QtWidgets.QPushButton('&Cancel')
        self.save_btn = QtWidgets.QPushButton('&Save')
        self.remove_btn.clicked.connect(self.remove)
        self.remove_all_btn.clicked.connect(self.remove_all)
        self.cancel_btn.clicked.connect(self.reject)
        self.save_btn.clicked.connect(self.accept)
        btn_lyt = QtWidgets.QHBoxLayout()
        btn_lyt.addWidget(self.remove_btn)
        btn_lyt.addWidget(self.remove_all_btn)
        btn_lyt.addStretch()
        btn_lyt.addWidget(self.cancel_btn)
        btn_lyt.addWidget(self.save_btn)
        lyt = QtWidgets.QVBoxLayout(self)
        lyt.addWidget(QtWidgets.QLabel('Click on a label, then press the key that will check or '
                                       'uncheck it, alone or with Shift.'))
        lyt.addWidget(self.area, 1)
        lyt.addWidget(self.message_lbl)
        lyt.addLayout(btn_lyt)
        # The dialog itself receives the keys
        self.setFocusPolicy(QtCore.Qt.StrongFocus)
        for widget in self.findChildren(QtWidgets.QWidget):
            widget.setFocusPolicy(QtCore.Qt.NoFocus)
        self.resize(780, 720)
        self.select('')

    @Slot(str)
    def select(self, full_label: str):
        self.selected = full_label
        if not full_label:
            text = 'No label is selected'
        elif full_label in self.shortcuts:
            text = f'<b>{html.escape(full_label)}</b>: press a new key'
        else:
            text = f'<b>{html.escape(full_label)}</b>: press a key'
        self.show_shortcuts(text)
        self.setFocus()

    def show_shortcuts(self, message: str):
        for full_label, btn in self.labels.items():
            key = self.shortcuts.get(full_label, '')
            style = {'style': AT_LEAST_ONE.style()} if full_label == self.selected else {}
            btn.show_state(f'[{key}]' if key else '', **style)
        self.message_lbl.setText(message)
        self.remove_btn.setEnabled(self.selected in self.shortcuts)
        self.remove_all_btn.setEnabled(len(self.shortcuts) > 0)

    def event(self, event: QtCore.QEvent) -> bool:
        if event.type() == QtCore.QEvent.ShortcutOverride and self.selected:
            event.accept()  # The key is for this dialog, even if it is a shortcut elsewhere
            return True
        return super().event(event)

    def keyPressEvent(self, event: QtGui.QKeyEvent) -> None:
        if event.key() == QtCore.Qt.Key_Escape or not self.selected:
            super().keyPressEvent(event)
        elif event.key() in (QtCore.Qt.Key_Delete, QtCore.Qt.Key_Backspace):
            self.remove()
        elif event.key() not in self.MODIFIER_KEYS and not event.isAutoRepeat():
            self.set_key(event)

    def set_key(self, event: QtGui.QKeyEvent):
        "Use a key for the selected label, if it is possible"
        shift = event.modifiers() & QtCore.Qt.ShiftModifier
        others = event.modifiers() & (QtCore.Qt.ControlModifier | QtCore.Qt.AltModifier
                                      | QtCore.Qt.MetaModifier)
        name = QtGui.QKeySequence(event.key()).toString()
        key = simplify_key(f'Shift+{name}' if shift else name)
        if others:
            self.show_shortcuts('Ctrl, Alt and Cmd are used by other functions. Press a key alone, '
                                'or with Shift')
            return
        if event.key() in self.NAVIGATION_KEYS or key in self._reserved or not name:
            self.show_shortcuts(f'<b>{html.escape(key)}</b> is already used by INSpECT. Press '
                                'another key')
            return
        owner = next((lb for lb, k in self.shortcuts.items()
                      if k == key and lb != self.selected), None)
        if owner is not None:
            if not self.confirm_overwrite(key, owner):
                self.select(self.selected)
                return
            del self.shortcuts[owner]
        self.shortcuts[self.selected] = key
        self.show_shortcuts(f'<b>{html.escape(self.selected)}</b>: {html.escape(key)}')

    def confirm_overwrite(self, key: str, owner: str) -> bool:
        Box = QtWidgets.QMessageBox
        return Box.warning(self, 'Shortcut already used',
                           f'"{key}" is already the shortcut of "{owner}".\n\n'
                           f'Use it for "{self.selected}" instead? "{owner}" will not have a '
                           'shortcut anymore.', Box.Yes | Box.No, Box.No) == Box.Yes

    @Slot()
    def remove(self):
        if self.shortcuts.pop(self.selected, None) is not None:
            self.select(self.selected)

    @Slot()
    def remove_all(self):
        self.shortcuts.clear()
        self.select(self.selected)


class ElidedLabel(QtWidgets.QLabel):
    """Text which is shortened in the middle, instead of making the window wider"""
    MIN_WIDTH = 100

    def setText(self, text: str) -> None:
        super().setText(text)
        self.setToolTip(text)

    def minimumSizeHint(self) -> QtCore.QSize:
        hint = super().sizeHint()
        return QtCore.QSize(min(hint.width(), self.MIN_WIDTH), hint.height())

    def shown_text(self) -> str:
        return self.fontMetrics().elidedText(
            self.text(), QtCore.Qt.ElideMiddle, self.contentsRect().width())

    def paintEvent(self, event: QtGui.QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setPen(self.palette().windowText().color())
        painter.drawText(self.contentsRect(), QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter,
                         self.shown_text())


class Status(QtWidgets.QWidget):
    remove_filter = Signal()

    def __init__(self, parent: Optional[QtWidgets.QWidget] = None) -> None:
        super().__init__(parent)
        h_lyt = QtWidgets.QHBoxLayout(self)
        h_lyt.setContentsMargins(0, 0, 0, 0)
        h_lyt.addWidget(QtWidgets.QLabel('Viewing snippet:'))
        self.c_viewing_lbl = ElidedLabel(self)
        h_lyt.addWidget(self.c_viewing_lbl)
        h_lyt.addSpacing(30)
        h_lyt.addWidget(QtWidgets.QLabel('Seen / Total:'))
        self.c_count_lbl = QtWidgets.QLabel(self)
        h_lyt.addWidget(self.c_count_lbl)
        h_lyt.addSpacing(30)
        h_lyt.addWidget(QtWidgets.QLabel('Labeled / Total:'))
        self.labeled_lbl = QtWidgets.QLabel(self)
        h_lyt.addWidget(self.labeled_lbl)
        h_lyt.addSpacing(30)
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

    def set_counts(self, n_total: int, n_seen: Optional[int] = None,
                   n_labeled: Optional[int] = None):
        "Snippets that were seen and labeled by the user. None if there is no user"
        if n_seen is None:
            self.c_count_lbl.setText(f'- / {n_total}')
            self.labeled_lbl.setText(f'- / {n_total}')
            return
        self.c_count_lbl.setText(f'{n_seen} / {n_total} ({n_total - n_seen} more to go)')
        self.labeled_lbl.setText(
            f'{n_labeled} / {n_total} ({n_total - n_labeled} more to go)')

    def clear(self):
        self.c_viewing_lbl.clear()
        self.c_count_lbl.clear()
        self.labeled_lbl.clear()
