"""Edition of the categories and labels, in the same place as the labels used to annotate"""
from functools import partial
from typing import Callable, List, NamedTuple, Optional, Tuple
from PySide6 import QtWidgets, QtCore, QtGui
from PySide6.QtCore import Qt, Signal, Slot
from core.models import Category
from gui.controls import MAX_LABEL_WIDTH, elide


class NameField(QtWidgets.QLineEdit):
    """Name typed in place. Accepted with Enter or by clicking elsewhere, cancelled with Escape"""
    finished = Signal(str)  # Emitted once. Empty if it is cancelled

    def __init__(self, text: str, parent: Optional[QtWidgets.QWidget] = None) -> None:
        super().__init__(text, parent)
        self._is_finished = False
        self.selectAll()

    def finish(self, accept: bool = True):
        """Emit the name, only the first time. An empty one means that it is cancelled."""
        if not self._is_finished:
            self._is_finished = True
            self.finished.emit(self.text().strip() if accept else '')

    def event(self, event: QtCore.QEvent) -> bool:
        # Otherwise, Escape would leave the edit mode
        if event.type() == QtCore.QEvent.ShortcutOverride and event.key() == Qt.Key_Escape:
            event.accept()
            return True
        return super().event(event)

    def keyPressEvent(self, event: QtGui.QKeyEvent) -> None:
        if event.key() in (Qt.Key_Return, Qt.Key_Enter):
            self.finish()
        elif event.key() == Qt.Key_Escape:
            self.finish(accept=False)
        elif event.key() not in (Qt.Key_Up, Qt.Key_Down):  # Not for the items
            super().keyPressEvent(event)

    def focusOutEvent(self, event: QtGui.QFocusEvent) -> None:
        super().focusOutEvent(event)
        # Not when using another window, or the menu of this field
        if event.reason() not in (Qt.ActiveWindowFocusReason, Qt.PopupFocusReason):
            # Afterwards, as an error message can be displayed
            QtCore.QTimer.singleShot(0, self.finish)


class Handle(QtWidgets.QWidget):
    """Dots which show that an item can be dragged"""

    def __init__(self, parent: Optional[QtWidgets.QWidget] = None) -> None:
        super().__init__(parent)
        self.setFixedSize(8, 14)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)

    def paintEvent(self, event: QtGui.QPaintEvent) -> None:
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        painter.setBrush(self.palette().mid())
        for x in (0, 5):
            for y in (0, 5, 10):
                painter.drawEllipse(x, y, 3, 3)


class Item(QtWidgets.QFrame):
    """A category (then the label is empty) or a label, that can be renamed, moved or deleted"""

    def __init__(self, editor: 'LabelEditor', category: str, label: str = '') -> None:
        super().__init__()
        self.editor, self.category, self.label = editor, category, label
        self._press: Optional[QtCore.QPoint] = None
        self.setObjectName('item')
        self.setStyleSheet('#item { border: 1px solid transparent; border-radius: 4px; } '
                           '#item:hover { background: rgba(26, 115, 232, 40); } '
                           '#item:focus { border-color: #1a73e8; }')
        self.setFocusPolicy(Qt.StrongFocus)
        self.setCursor(Qt.OpenHandCursor)
        self.text_lbl = QtWidgets.QLabel()
        self.text_lbl.setTextFormat(Qt.PlainText)
        self.text_lbl.setAttribute(Qt.WA_TransparentForMouseEvents)
        if not label:
            font = self.text_lbl.font()
            font.setBold(True)
            self.text_lbl.setFont(font)
        text = elide(self.text_lbl, label or category, MAX_LABEL_WIDTH)
        self.text_lbl.setText(text)
        if text != (label or category):
            self.setToolTip(label or category)
        self.delete_btn = QtWidgets.QToolButton(text='✕', autoRaise=True)
        self.delete_btn.setCursor(Qt.ArrowCursor)
        self.delete_btn.setFocusPolicy(Qt.NoFocus)
        self.delete_btn.setToolTip(f'Delete {label or category}')
        self.delete_btn.clicked.connect(self.delete)
        self.lyt = QtWidgets.QHBoxLayout(self)
        self.lyt.setContentsMargins(4, 1, 1, 1)
        self.lyt.setSpacing(4)
        self.lyt.addWidget(Handle(self))
        self.lyt.addWidget(self.text_lbl, 1)
        self.lyt.addWidget(self.delete_btn)

    # Actions
    @Slot()
    def rename(self):
        """Replace the name by a field. See `renamed` for what happens afterwards."""
        self.editor.open_field(self.lyt, self.text_lbl, self.label or self.category, self.renamed)

    def renamed(self, name: str):
        """The user has accepted a name."""
        if name == (self.label or self.category):
            return
        if self.label:
            self.editor.rename_label.emit(self.category, self.label, name)
        else:
            self.editor.rename_category.emit(self.category, name)

    @Slot()
    def delete(self):
        """Ask to delete it. The main window displays a confirmation."""
        if self.label:
            self.editor.delete_label.emit(self.category, self.label)
        else:
            self.editor.delete_category.emit(self.category)

    # Mouse
    def mousePressEvent(self, event: QtGui.QMouseEvent) -> None:
        self.setFocus()
        if event.button() == Qt.LeftButton:
            self._press = event.globalPosition().toPoint()

    def mouseMoveEvent(self, event: QtGui.QMouseEvent) -> None:
        if self._press is None:
            return
        distance = (event.globalPosition().toPoint() - self._press).manhattanLength()
        if self.editor.dragged is None and distance >= QtWidgets.QApplication.startDragDistance():
            self.editor.start_drag(self)
        self.editor.drag_to(event.globalPosition().toPoint())

    def mouseReleaseEvent(self, event: QtGui.QMouseEvent) -> None:
        self._press = None
        self.editor.end_drag()

    def mouseDoubleClickEvent(self, event: QtGui.QMouseEvent) -> None:
        if event.button() == Qt.LeftButton:
            self.rename()

    def contextMenuEvent(self, event: QtGui.QContextMenuEvent) -> None:
        self.editor.item_menu(self).exec(event.globalPos())

    def keyPressEvent(self, event: QtGui.QKeyEvent) -> None:
        key, step = event.key(), {Qt.Key_Up: -1, Qt.Key_Down: 1}.get(event.key())
        if step is not None and event.modifiers() & Qt.AltModifier:
            self.editor.move_by(self, step)
        elif step is not None:
            self.editor.focus_next(self, step)
        elif key in (Qt.Key_F2, Qt.Key_Return, Qt.Key_Enter):
            self.rename()
        elif key in (Qt.Key_Delete, Qt.Key_Backspace):  # The only one on some Mac keyboards
            self.delete()
        else:
            super().keyPressEvent(event)


class CategoryBox(QtWidgets.QFrame):
    """A category and its labels. It can be dragged from anywhere, as its title"""

    def __init__(self, editor: 'LabelEditor', category: Category) -> None:
        super().__init__()
        self.name = category.name
        self.setObjectName('box')
        self.setStyleSheet('#box { border: 1px dashed #1a73e8; border-radius: 4px; }')
        self.title = Item(editor, category.name)
        self.items = [Item(editor, category.name, label) for label in category.labels]
        self.lyt = QtWidgets.QVBoxLayout(self)
        self.lyt.setContentsMargins(4, 4, 4, 4)
        self.lyt.setSpacing(2)
        for item in (self.title, *self.items):
            self.lyt.addWidget(item)
        self.add_btn = add_button('+ Add a label')
        self.add_btn.clicked.connect(lambda: editor.open_field(
            self.lyt, self.add_btn, '', partial(editor.add_label.emit, self.name)))
        self.lyt.addWidget(self.add_btn)
        self.lyt.addStretch()
        self.setCursor(Qt.OpenHandCursor)

    def mousePressEvent(self, event: QtGui.QMouseEvent) -> None:
        self.title.mousePressEvent(event)

    def mouseMoveEvent(self, event: QtGui.QMouseEvent) -> None:
        self.title.mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QtGui.QMouseEvent) -> None:
        self.title.mouseReleaseEvent(event)

    def contextMenuEvent(self, event: QtGui.QContextMenuEvent) -> None:
        self.title.contextMenuEvent(event)


class Target(NamedTuple):
    """Where the dragged item would go"""
    category: str  # Category of the label. For a category, its own name
    position: int  # Once the item has left its place
    rect: QtCore.QRect  # Line between two labels, or box of a category


class LabelEditor(QtWidgets.QWidget):
    """
    Categories and labels, that can be added, renamed, moved and deleted in place.

    This widget only asks for changes: `show_categories` has to be called once they are done.
    """
    add_category = Signal(str)
    add_label = Signal(str, str)  # Category, label
    rename_category = Signal(str, str)  # Old name, new name
    rename_label = Signal(str, str, str)  # Category, old name, new name
    delete_category = Signal(str)
    delete_label = Signal(str, str)  # Category, label
    move_category = Signal(str, int)  # Category, new position
    move_label = Signal(str, str, int)  # Category, label, new position in the category
    change_category = Signal(str, str, str, int)  # Category, label, new category, position in it
    done = Signal()
    N_COLUMNS = 2  # As the labels used to annotate
    SCROLL_MARGIN = 30  # Scroll if the mouse is nearer from the edge, in pixels

    def __init__(self, parent: Optional[QtWidgets.QWidget] = None) -> None:
        super().__init__(parent)
        self.boxes: List[CategoryBox] = []
        self.dragged: Optional[Item] = None
        self.target: Optional[Target] = None
        self._field: Optional[NameField] = None
        info = QtWidgets.QLabel(
            '<b>Editing labels.</b> Drag labels and categories to move them, double-click to '
            'rename. Changes are saved immediately, for all the users and in the existing '
            'annotations.')
        info.setWordWrap(True)
        self.done_btn = QtWidgets.QPushButton('Done')
        self.done_btn.setToolTip('Go back to the annotation (Escape)')
        self.done_btn.clicked.connect(self.done)
        self.area = QtWidgets.QScrollArea()
        self.area.setWidgetResizable(True)
        self.area.setFrameShape(QtWidgets.QFrame.NoFrame)
        top_lyt = QtWidgets.QHBoxLayout()
        top_lyt.addWidget(info, 1)
        top_lyt.addWidget(self.done_btn, 0, Qt.AlignTop)
        lyt = QtWidgets.QVBoxLayout(self)
        lyt.setContentsMargins(0, 0, 0, 0)
        lyt.addLayout(top_lyt)
        lyt.addWidget(self.area, 1)
        self._escape = QtGui.QShortcut(QtGui.QKeySequence(Qt.Key_Escape), self, self.escape)
        self._scroll_timer = QtCore.QTimer(self, interval=30)
        self._scroll_timer.timeout.connect(self.scroll_while_dragging)
        self.show_categories([])

    def show_categories(self, categories: List[Category], select: Tuple[str, str] = ('', '')):
        """Display them, and give the focus to a (category, label), or a (category, empty label)"""
        self.cancel_drag()
        if self._field is not None:
            self._field.finish(accept=False)
        bar = self.area.verticalScrollBar()
        scrolled = bar.value()
        old = self.area.takeWidget()
        if old is not None:
            old.hide()
            old.deleteLater()  # Not now: the change can come from one of its items
        content = QtWidgets.QWidget()
        lyt = QtWidgets.QGridLayout(content)
        self.boxes = [CategoryBox(self, category) for category in categories]
        for ix, box in enumerate(self.boxes):
            lyt.addWidget(box, ix // self.N_COLUMNS, ix % self.N_COLUMNS)
        for column in range(self.N_COLUMNS):
            lyt.setColumnStretch(column, 1)  # Same width, also while typing a name
        self.add_btn = add_button('+ Add a category')
        add_lyt = QtWidgets.QVBoxLayout()
        add_lyt.addWidget(self.add_btn)
        self.add_btn.clicked.connect(
            lambda: self.open_field(add_lyt, self.add_btn, '', self.add_category.emit))
        lyt.addLayout(add_lyt, lyt.rowCount(), 0, 1, self.N_COLUMNS)
        lyt.setRowStretch(lyt.rowCount(), 1)
        self._line = QtWidgets.QFrame(content)
        self._line.setObjectName('line')
        self._line.setAttribute(Qt.WA_TransparentForMouseEvents)
        self._line.hide()
        self._ghost = QtWidgets.QLabel(content)  # Image of the item under the mouse
        self._ghost.setAttribute(Qt.WA_TransparentForMouseEvents)
        self._ghost.hide()
        self.area.setWidget(content)
        self.area.setMinimumWidth(content.sizeHint().width() + 20)
        item = self.item(*select)
        if item is not None and self.isVisible():
            lyt.activate()
            content.resize(content.sizeHint().expandedTo(self.area.viewport().size()))
            bar.setValue(scrolled)
            item.setFocus()
            self.area.ensureWidgetVisible(item, 0, 10)

    def items(self) -> List[Item]:
        """All the categories and labels, in the order in which they are displayed."""
        return [item for box in self.boxes for item in (box.title, *box.items)]

    def item(self, category: str, label: str = '') -> Optional[Item]:
        """Find a (category, label), or a (category, empty label). None if it does not exist."""
        return {(item.category, item.label): item for item in self.items()}.get((category, label))

    def box(self, category: str) -> CategoryBox:
        """Find the box of a category, from its name."""
        return next(box for box in self.boxes if box.name == category)

    def shows(self, widget: QtWidgets.QWidget) -> bool:
        """False if it belongs to a content that was replaced"""
        return self.area.widget().isAncestorOf(widget)

    def focus_next(self, item: Item, step: int):
        """Give the focus to the next item, or to the previous one with a step of -1."""
        items = self.items()
        ix = items.index(item) + step
        if 0 <= ix < len(items):
            items[ix].setFocus()
            self.area.ensureWidgetVisible(items[ix], 0, 10)

    @Slot()
    def escape(self):
        """The Escape key cancels a drag, and leaves the edition otherwise."""
        if self.dragged is not None:
            self.cancel_drag()
        else:
            self.done.emit()

    # Names
    def open_field(self, layout: QtWidgets.QBoxLayout, replaced: QtWidgets.QWidget, text: str,
                   accept: Callable[[str], None]):
        """Type a name instead of this widget"""
        self.finish_field()
        if not self.shows(replaced):  # The labels were displayed again
            return
        field = NameField(text)
        parent = replaced.parentWidget()

        def finished(name: str):
            """Put the widget back, then use the name, unless it was cancelled."""
            self._field = None
            field.hide()
            field.deleteLater()
            replaced.show()
            if isinstance(parent, Item):
                parent.setFocus()
            if name:
                accept(name)
        field.finished.connect(finished)
        layout.insertWidget(layout.indexOf(replaced), field, layout.stretch(
            layout.indexOf(replaced)))
        replaced.hide()
        self._field = field
        field.show()  # The layout would do it later, without the focus
        field.setFocus()

    def finish_field(self):
        """Accept the name which is being typed, if any"""
        if self._field is not None:
            self._field.finish()

    # Positions
    def siblings(self, item: Item) -> List[Item]:
        """Items of the same kind, including this one"""
        if item.label:
            return self.box(item.category).items
        return [box.title for box in self.boxes]

    def move_to(self, item: Item, category: str, position: int):
        """Ask to move an item. category: the one in which a label goes, not used for a category."""
        siblings = self.siblings(item)
        if item.label and category != item.category:
            self.change_category.emit(item.category, item.label, category, position)
        elif position == siblings.index(item) or not 0 <= position < len(siblings):
            return
        elif item.label:
            self.move_label.emit(item.category, item.label, position)
        else:
            self.move_category.emit(item.category, position)

    def move_by(self, item: Item, step: int):
        """Move an item among the ones of the same kind."""
        self.move_to(item, item.category, self.siblings(item).index(item) + step)

    def item_menu(self, item: Item) -> QtWidgets.QMenu:
        """Same functions as with the mouse, and as with the keyboard"""
        menu = QtWidgets.QMenu(self)
        menu.setAttribute(Qt.WA_DeleteOnClose)
        menu.addAction('&Rename').triggered.connect(item.rename)
        siblings = self.siblings(item)
        ix = siblings.index(item)
        for text, step in (('Move &up', -1), ('Move do&wn', 1)):
            action = menu.addAction(text)
            action.setEnabled(0 <= ix + step < len(siblings))
            action.triggered.connect(lambda *_, step=step: self.move_by(item, step))
        if item.label:
            others = [box for box in self.boxes if box.name != item.category]
            submenu = menu.addMenu('Move to another &category')
            submenu.setEnabled(len(others) > 0)
            for box in others:
                submenu.addAction(box.name.replace('&', '&&')).triggered.connect(
                    lambda *_, box=box: self.move_to(item, box.name, len(box.items)))
        menu.addSeparator()
        menu.addAction('&Delete').triggered.connect(item.delete)
        return menu

    # Drag and drop
    def start_drag(self, item: Item):
        """The mouse has moved far enough with the button pressed: this is not a click."""
        self.finish_field()
        if not self.shows(item):
            return
        self.dragged = item
        effect = QtWidgets.QGraphicsOpacityEffect(self._ghost)
        effect.setOpacity(.7)
        self._ghost.setGraphicsEffect(effect)
        self._ghost.setPixmap((item if item.label else self.box(item.category)).grab())
        self._line.setStyleSheet('#line { background: #1a73e8; }' if item.label else
                                 '#line { background: rgba(26, 115, 232, 40); '
                                 'border: 3px solid #1a73e8; border-radius: 4px; }')
        self._ghost.adjustSize()
        item.setCursor(Qt.ClosedHandCursor)
        self._scroll_timer.start()

    def drag_to(self, global_pos: QtCore.QPoint):
        """Display where the item would go, and its image under the mouse."""
        if self.dragged is None:
            return
        pos = self.area.widget().mapFromGlobal(global_pos)
        self.target = self.find_target(self.dragged, pos)
        self._line.setVisible(self.target is not None)
        if self.target is not None:
            self._line.setGeometry(self.target.rect)
            self._line.raise_()
        self._ghost.move(pos + QtCore.QPoint(12, 8))
        self._ghost.show()
        self._ghost.raise_()

    def end_drag(self):
        """The button is released: move the item, if it has somewhere to go."""
        item, target = self.dragged, self.target
        self.cancel_drag()
        if item is not None and target is not None:
            self.move_to(item, target.category, target.position)

    def cancel_drag(self):
        """Hide what is displayed during a drag. Nothing is moved."""
        if self.dragged is not None:
            self.dragged.setCursor(Qt.OpenHandCursor)
            self._line.hide()
            self._ghost.hide()
        self.dragged = self.target = None
        self._scroll_timer.stop()

    @Slot()
    def scroll_while_dragging(self):
        """Called regularly during a drag, to reach the labels that are not visible."""
        viewport = self.area.viewport()
        mouse = QtGui.QCursor.pos()
        y = viewport.mapFromGlobal(mouse).y()
        near_bottom = y > viewport.height() - self.SCROLL_MARGIN
        step = 10 * (near_bottom - (y < self.SCROLL_MARGIN))
        bar = self.area.verticalScrollBar()
        before = bar.value()
        bar.setValue(before + step)
        if bar.value() != before:
            self.drag_to(mouse)

    def rect_of(self, widget: QtWidgets.QWidget) -> QtCore.QRect:
        """In the content of the scroll area"""
        return QtCore.QRect(widget.mapTo(self.area.widget(), QtCore.QPoint(0, 0)), widget.size())

    def find_target(self, item: Item, pos: QtCore.QPoint) -> Optional[Target]:
        """Where the item goes if it is dropped here, or None if it stays in its place"""
        if not item.label:
            return self.find_category_target(item, pos)
        for box in self.boxes:
            if not self.rect_of(box).contains(pos):
                continue
            rects = [self.rect_of(other) for other in box.items]
            n_before = sum(other.center().y() < pos.y() for other in rects)
            above = rects[n_before - 1] if n_before > 0 else self.rect_of(box.title)
            line = QtCore.QRect(above.left(), above.bottom() + 1, above.width(), 3)
            if box.name == item.category:
                n_before -= n_before > box.items.index(item)  # The item leaves its place
            return Target(box.name, n_before, line)
        return None

    def find_category_target(self, item: Item, pos: QtCore.QPoint) -> Optional[Target]:
        """The category takes the place of the one under the mouse, or of the nearest one"""
        if not self.area.widget().rect().contains(pos):
            return None

        def distance(rect: QtCore.QRect) -> int:
            """From the mouse to a box, 0 if it is inside."""
            nearest = QtCore.QPoint(min(max(pos.x(), rect.left()), rect.right()),
                                    min(max(pos.y(), rect.top()), rect.bottom()))
            return (pos - nearest).manhattanLength()
        rects = [self.rect_of(box) for box in self.boxes]
        position = min(range(len(rects)), key=lambda ix: distance(rects[ix]))
        if pos.y() >= rects[-1].top() and not rects[position].contains(pos):
            position = len(rects) - 1  # Empty place after the last one
        if self.boxes[position].name == item.category:
            return None
        return Target(item.category, position, rects[position])


def add_button(text: str) -> QtWidgets.QPushButton:
    """Button that looks like a link, to add a label or a category."""
    button = QtWidgets.QPushButton(text)
    button.setStyleSheet('QPushButton { text-align: left; padding: 4px 8px; color: #1a73e8; '
                         'border: 1px solid transparent; border-radius: 4px; } '
                         'QPushButton:hover { background: rgba(26, 115, 232, 40); } '
                         'QPushButton:focus { border-color: #1a73e8; }')
    button.setCursor(Qt.PointingHandCursor)
    return button
