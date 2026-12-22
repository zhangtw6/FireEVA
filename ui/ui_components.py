"""Reusable Qt editors, search pickers, tables, typography and confirmation controls."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QPoint, QRect, QSize, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPalette, QTextDocument
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QDialogButtonBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QScrollArea,
    QSizePolicy,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionComboBox,
    QStyleOptionViewItem,
    QStylePainter,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from core.assessment import included, raw_label
from .config import (
    COLORS,
    FONT_FAMILY,
    PICKER_HEIGHT,
    PICKER_MIN_WIDTH,
    STYLES,
    TABLE_WIDTHS,
    WINDOW_MARGINS,
    WINDOW_SIZES,
)
from core.definitions import STATE_NAMES, STATES
from core.utils import (
    _SYMBOLS,
    entity_search,
    format_code,
    full_identifier,
    method_display_name,
    pretty,
    search_text,
    specimen_name,
    study_name,
    tooltip,
)
from core.validation import removal_blocked


def draw_rich(painter, rect, font, color, text):
    doc = QTextDocument()
    doc.setDocumentMargin(0)
    doc.setDefaultFont(font)
    doc.setHtml('<span style="color:' + color.name() + '">' + pretty(" ".join(text.splitlines())) + "</span>")
    painter.save()
    painter.setClipRect(rect, Qt.ClipOperation.IntersectClip)
    painter.translate(rect.x(), rect.y() + (rect.height() - doc.size().height()) / 2)
    doc.drawContents(painter)
    painter.restore()


class SymbolDelegate(QStyledItemDelegate):
    """Tables retain their original item text for filtering, editing and export."""

    def paint(self, painter, option, index):
        text = str(index.data() or "")
        if not _SYMBOLS.search(text):
            return super().paint(painter, option, index)
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        opt.text = ""
        style = opt.widget.style() if opt.widget else QApplication.style()
        style.drawControl(QStyle.ControlElement.CE_ItemViewItem, opt, painter, opt.widget)
        role = (
            QPalette.ColorRole.HighlightedText
            if opt.state & QStyle.StateFlag.State_Selected
            else QPalette.ColorRole.Text
        )
        draw_rich(painter, opt.rect.adjusted(5, 0, -4, 0), opt.font, opt.palette.color(role), text)


class StateCombo(QComboBox):
    def __init__(self):
        super().__init__()
        self.setItemDelegate(SymbolDelegate(self))

    def paintEvent(self, event):
        if not _SYMBOLS.search(self.currentText()):
            return super().paintEvent(event)
        opt = QStyleOptionComboBox()
        self.initStyleOption(opt)
        painter = QStylePainter(self)
        painter.drawComplexControl(QStyle.ComplexControl.CC_ComboBox, opt)
        rect = self.style().subControlRect(
            QStyle.ComplexControl.CC_ComboBox, opt, QStyle.SubControl.SC_ComboBoxEditField, self
        )
        draw_rich(
            painter,
            rect.adjusted(2, 0, -1, 0),
            self.font(),
            opt.palette.color(QPalette.ColorRole.ButtonText),
            self.currentText(),
        )
        painter.end()


class StateCheck(QCheckBox):
    def __init__(self, code):
        super().__init__()
        self.setAccessibleName(code)
        self.setToolTip(STATE_NAMES[code])
        label = QLabel(format_code(code))
        label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        line = QHBoxLayout(self)
        line.setContentsMargins(self.style().pixelMetric(QStyle.PixelMetric.PM_IndicatorWidth) + 4, 0, 0, 0)
        line.addWidget(label)
        self.setFixedSize(line.sizeHint().expandedTo(super().sizeHint()) + QSize(3, 4))

    def hitButton(self, pos):
        return self.rect().contains(pos)


DETAIL = int(Qt.ItemDataRole.UserRole) + 1
SEARCH = DETAIL + 1
SECTION = DETAIL + 2


class PickerList(QStyledItemDelegate):
    def paint(self, painter, option, index):
        p = QStyleOptionViewItem(option)
        self.initStyleOption(p, index)
        p.text = ""
        p.widget.style().drawControl(QStyle.ControlElement.CE_ItemViewItem, p, painter, p.widget)
        painter.save()
        r = p.rect.adjusted(10, 3, -10, -3)
        selected = p.state & QStyle.StateFlag.State_Selected
        font = QFont(p.font)
        for i, txt in enumerate((index.data(), index.data(DETAIL))):
            if not txt:
                continue
            font.setBold(not i)
            painter.setFont(font)
            painter.setPen(
                p.palette.highlightedText().color()
                if selected
                else QColor(COLORS["picker_detail"] if i else COLORS["picker_label"])
            )
            line = QRect(
                r.x(), r.y() + i * (r.height() // 2), r.width(), r.height() // 2 if index.data(DETAIL) else r.height()
            )
            painter.drawText(
                line,
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                painter.fontMetrics().elidedText(str(txt), Qt.TextElideMode.ElideRight, r.width()),
            )
        painter.restore()


class EntityCombo(QComboBox):
    """Search in a separate popup so typing cannot silently change the selected UID."""

    def __init__(self):
        super().__init__()
        compact_combo(self)
        self.currentIndexChanged.connect(self.update_tip)
        self.popup = QFrame(self, Qt.WindowType.Popup)
        self.popup.setObjectName("lookup")
        self.popup.setStyleSheet(STYLES["picker"])
        box = QVBoxLayout(self.popup)
        box.setContentsMargins(5, 5, 5, 5)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search by name, ID or description…")
        self.search.setClearButtonEnabled(True)
        self.results = QListWidget()
        self.results.setItemDelegate(PickerList(self.results))
        self.results.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        box.addWidget(self.search)
        box.addWidget(self.results)
        self.search.textChanged.connect(self.filter_list)
        self.results.itemClicked.connect(self.choose)
        self.results.itemActivated.connect(self.choose)
        for w in (self.search, self.results):
            w.installEventFilter(self)

    def update_tip(self, *_):
        self.setToolTip(self.currentData(Qt.ItemDataRole.ToolTipRole) or tooltip(self.currentText()))

    def add_choice(self, name, uid, detail="", search="", section="", tip=""):
        self.addItem(name, uid)
        i = self.count() - 1
        self.setItemData(i, detail, DETAIL)
        self.setItemData(i, search_text(name, detail, search), SEARCH)
        self.setItemData(i, section, SECTION)
        self.setItemData(i, tooltip(tip or "\n".join(filter(None, (name, detail)))), Qt.ItemDataRole.ToolTipRole)
        if self.currentIndex() == i:
            self.update_tip()

    def filter_list(self, *_):
        self.results.clear()
        q = self.search.text().strip().casefold()
        previous = None
        current = None
        first = None
        for i in range(self.count()):
            if q and q not in (self.itemData(i, SEARCH) or self.itemText(i).casefold()):
                continue
            section = self.itemData(i, SECTION)
            if section and previous != section:
                header = QListWidgetItem(section)
                header.setFlags(Qt.ItemFlag.NoItemFlags)
                header.setSizeHint(QSize(0, 26))
                self.results.addItem(header)
            previous = section
            item = QListWidgetItem(self.itemText(i))
            item.setData(Qt.ItemDataRole.UserRole, i)
            detail = self.itemData(i, DETAIL)
            item.setData(DETAIL, detail)
            item.setToolTip(self.itemData(i, Qt.ItemDataRole.ToolTipRole) or "")
            item.setSizeHint(QSize(0, (2 if detail else 1) * (self.fontMetrics().height() + 3) + 10))
            self.results.addItem(item)
            if first is None:
                first = item
            if self.currentIndex() == i:
                current = item
        if first is not None:
            self.results.setCurrentItem(current if current is not None and not q else first)
        else:
            empty = QListWidgetItem("No matches")
            empty.setFlags(Qt.ItemFlag.NoItemFlags)
            self.results.addItem(empty)

    def choose(self, item):
        if item is None:
            return
        i = item.data(Qt.ItemDataRole.UserRole)
        if i is None:
            return
        self.setCurrentIndex(i)
        self.hidePopup()

    def eventFilter(self, obj, e):
        if e.type() == QEvent.Type.KeyPress:
            if e.key() == Qt.Key.Key_Escape:
                self.hidePopup()
                return True
            if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                self.choose(self.results.currentItem())
                return True
            if obj == self.search and e.key() in (Qt.Key.Key_Down, Qt.Key.Key_Up):
                QApplication.sendEvent(self.results, e)
                return True
        return super().eventFilter(obj, e)

    def keyPressEvent(self, e):
        if e.text().isprintable() and e.text().strip() and not e.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.showPopup()
            self.search.setText(e.text())
        else:
            super().keyPressEvent(e)

    def wheelEvent(self, event):
        event.ignore()

    def showPopup(self):
        self.search.clear()
        self.filter_list()
        screen = self.screen().availableGeometry()
        start = self.mapToGlobal(QPoint(0, self.height()))
        width = min(max(PICKER_MIN_WIDTH, self.width()), screen.width() - 12)
        height = min(
            PICKER_HEIGHT,
            76 + sum(self.results.sizeHintForRow(i) for i in range(min(8, self.results.count()))),
            screen.height() - 12,
        )
        x = max(screen.left(), min(start.x(), screen.right() - width))
        y = (
            start.y()
            if start.y() + height <= screen.bottom()
            else max(screen.top(), start.y() - self.height() - height)
        )
        self.popup.setGeometry(x, y, width, height)
        self.popup.show()
        self.search.setFocus(Qt.FocusReason.PopupFocusReason)
        if self.results.currentItem():
            self.results.scrollToItem(self.results.currentItem())

    def hidePopup(self):
        if hasattr(self, "popup"):
            self.popup.hide()
        super().hidePopup()


def add_entity_option(combo, row, kind, parent=None, section=""):
    if kind == "group":
        label = study_name(row)
        detail = row.get("title", "")
    elif kind == "sample":
        label = full_identifier(row)
        detail = " · ".join(filter(None, (row.get("material"), row.get("layer"), row.get("sublayer"))))
    else:
        label = specimen_name(row, parent or {})
        detail = row.get("description", "")
    info = "\n".join(dict.fromkeys(filter(None, (label, full_identifier(row), detail, row.get("position")))))
    combo.add_choice(label, row["id"], detail, entity_search(row), section, info)


OBS_HEADERS = ["Study group", "Sample", "Specimen", "Method", "Observed result", "T", "D", "H", "Included"]


def observation_cells(o, g, s, sp):
    return [
        study_name(g),
        full_identifier(s),
        specimen_name(sp, s),
        method_display_name(o.get("method"), o.get("method_abbreviation")),
        o.get("result", ""),
        *(raw_label(o, d).split(" · ")[-1] for d in STATES),
        "Yes" if included(s, o) else "No",
    ]


def observation_tips(table, i, o, sp, offset=0):
    table.item(i, 2 - offset).setToolTip(tooltip(full_identifier(sp)))
    table.item(i, 3 - offset).setToolTip(tooltip(o.get("method", "")))
    for j, d in enumerate(STATES, 5 - offset):
        table.item(i, j).setToolTip(tooltip(raw_label(o, d)))


def set_table_row(table, row_index, values, uid=None):
    """Populate one row and keep the internal UID in UserRole, never in visible text."""
    for column, value in enumerate(values):
        item = QTableWidgetItem(str(value))
        item.setToolTip(tooltip(value))
        if isinstance(value, int) or str(value).isdecimal() or value in ("Yes", "No"):
            item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        if column == 0 and uid:
            item.setData(Qt.ItemDataRole.UserRole, uid)
        table.setItem(row_index, column, item)


def field(value="", placeholder=""):
    entry = QLineEdit(str(value or ""))
    entry.setPlaceholderText(placeholder)
    return entry


def dialog_buttons(dialog, handler=None):
    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
    buttons.accepted.connect(handler or dialog.accept)
    buttons.rejected.connect(dialog.reject)
    return buttons


def plain_editor(value):
    # Avoid interpreting markup in a pasted bibliographic record or field note.
    editor = QTextEdit()
    editor.setAcceptRichText(False)
    editor.setPlainText(value)
    return editor


def scroll_form(dialog):
    outer = QVBoxLayout(dialog)
    scroll = QScrollArea()
    scroll.setFrameShape(QScrollArea.Shape.NoFrame)
    scroll.setWidgetResizable(True)
    content = QWidget()
    scroll.setWidget(content)
    outer.addWidget(scroll, 1)
    return outer, QVBoxLayout(content)


def compact_combo(combo):
    combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
    combo.setMinimumContentsLength(16)
    combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
    combo.view().setTextElideMode(Qt.TextElideMode.ElideMiddle)
    combo.currentIndexChanged.connect(lambda *_: combo.setToolTip(tooltip(combo.currentText())))
    combo.setToolTip(tooltip(combo.currentText()))


def make_table(headers):
    table = QTableWidget()
    table.setColumnCount(len(headers))
    table.setHorizontalHeaderLabels(headers)
    table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
    table.setItemDelegate(SymbolDelegate(table))
    table.verticalHeader().hide()
    table.verticalHeader().setDefaultSectionSize(max(32, table.fontMetrics().height() + 10))
    table.setWordWrap(False)
    table.setTextElideMode(Qt.TextElideMode.ElideRight)
    table.setShowGrid(False)
    table.setStyleSheet(STYLES["table"])
    widths = TABLE_WIDTHS
    expand = next(
        (
            headers.index(k)
            for k in (
                "Study title",
                "Observed result",
                "Provenience",
                "Preparation / description",
                "Preparation",
                "Position",
            )
            if k in headers
        ),
        len(headers) - 1,
    )
    for col, name in enumerate(headers):
        table.setColumnWidth(col, widths.get(name, 135))
    table.horizontalHeader().setMinimumSectionSize(82)
    table.horizontalHeader().setSectionResizeMode(expand, QHeaderView.ResizeMode.Stretch)
    table.setAlternatingRowColors(True)
    table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    return table


def selected_id(table):
    index = table.currentRow()
    cell = table.item(index, 0) if index >= 0 else None
    if not cell:
        return None
    return cell.data(Qt.ItemDataRole.UserRole) or cell.text()


def allow_removal(parent, p, removing):
    if removal_blocked(p, removing):
        QMessageBox.warning(
            parent, "Source in use", "Another record cites this observation. Edit its source link before deleting it."
        )
        return False
    return True


class AutoFitTitle(QLabel):
    """Fixed screen position; one bold line, font scales with available width."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setWordWrap(False)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setFixedHeight(45)
        self.setStyleSheet(STYLES["project_title"])

    @staticmethod
    def fitted_font(text, width, maximum=23):
        width = max(width - 16, 15)
        font = QFont(FONT_FAMILY)
        font.setBold(True)
        for pixels in range(maximum, 0, -1):
            font.setPixelSize(pixels)
            if QFontMetricsF(font).horizontalAdvance(text) <= width:
                break
        return font

    def set_heading(self, text):
        self.setText(text)
        self.adjust_font()

    def adjust_font(self):
        maximum = getattr(self, "maximum_font_size", 23)
        self.setFont(
            self.fitted_font(
                self.text(),
                self.width(),
                maximum=maximum
            )
        )

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.adjust_font()


def resize_window(window, key):
    """Use the configured initial size, bounded by the available desktop."""
    width, height = WINDOW_SIZES[key]
    dx, dy = WINDOW_MARGINS.get(key, (30, 65))
    screen = QApplication.primaryScreen().availableGeometry()
    window.resize(min(width, screen.width() - dx), min(height, screen.height() - dy))
