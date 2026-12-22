"""Qt graph items, two view layouts, node ordering, focus traversal, pan and zoom."""

from __future__ import annotations

import html
import math

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QFontMetricsF,
    QPainter,
    QPainterPath,
    QPen,
    QPolygonF,
)
from PySide6.QtWidgets import (
    QGraphicsEllipseItem,
    QGraphicsPathItem,
    QGraphicsPolygonItem,
    QGraphicsRectItem,
    QGraphicsScene,
    QGraphicsTextItem,
    QGraphicsView,
)

from core.assessment import (
    AssessmentIndex,
    active_record,
    describe_sample_conflict,
    formation_text,
    included,
    inclusion_reason,
    specimen_assessment,
    status_text,
)
from .config import (
    COLORS,
    DETAILED_LAYOUT,
    FONT_FAMILY,
    HEADING_COUNT_SIZE,
    HEADING_TITLE_SIZE,
    HEADING_Y,
    OVERVIEW_LAYOUT,
    STYLES,
)
from core.definitions import (
    C_CODES,
    C_NAMES,
    FIXED,
    LIMITED,
    OPEN,
    REVIEW,
    STATE_NAMES,
    STATES,
    UNASSESSED,
)
from core.project_model import sample_summary, members, method_abbreviation_for
from core.utils import (
    counted,
    display_identifier,
    full_identifier,
    method_display_name,
    method_key,
    natural_id,
    order_identifier,
    pretty,
    study_name,
)


def node_fill_color(code, base_color, mode="normal", conflict=False):
    """Resolve a node's semantic fill independently of its interaction border."""
    if code.startswith("f::"):
        if base_color == QColor(COLORS["f_resolved"]):
            return QColor(COLORS["f_resolved_fill"])
        if base_color == QColor(COLORS["f_unresolved"]):
            return QColor(COLORS["f_unresolved_fill"])    
        if base_color == QColor(COLORS["f_review"]):
            return QColor(COLORS["f_review_fill"])   
        return QColor(COLORS["f_unassessed_fill"])        

    is_review = base_color == QColor(COLORS["f_review"])
    if code.startswith("sample::"):
        key = "sample_review_fill" if is_review else "sample_fill"
    elif code.startswith("specimen::"):
        key = "specimen_review_fill" if is_review else "specimen_fill"
    elif code.startswith("method::"):
        key = "method_fill"
    elif code.startswith("observation::"):
        key = "observation_fill"
    elif code in STATE_NAMES:
        key = code[0] + "_fill"
    elif code in C_NAMES:
        if base_color == QColor(COLORS["text_secondary"]):
            key = "context_excluded_fill"
        elif base_color == QColor(COLORS["positive"]):
            key = "context_established_fill"
        elif base_color == QColor(COLORS["negative"]):
            key = "context_excluded_fill"
        else:
            key = "context_compatible_fill"
    else:
        # Group nodes use the bare stable UID as their diagram key.
        key = "group_fill"
    return QColor(COLORS["warning_fill" if conflict and not is_review else key])


def formation_color(r):
    if r["review_required"]:
        return COLORS["f_review"]
    if r["not_assessed"]:
        return COLORS["negative"]
    if len(r["f"]) == 1:
        return COLORS["f_resolved"]
    return COLORS["f_unresolved"]


def context_color(ctx, m):
    if ctx["insufficient"]:
        return COLORS["text_secondary"]
    if ctx["established"][m]:
        return COLORS["positive"]
    return COLORS["C"] if ctx["compatible"][m] else COLORS["negative"]


class EvidenceIndex(AssessmentIndex):
    """Map evidence to graph keys and trace paths for hover and pin interactions."""

    @staticmethod
    def record_node(rid):
        return "observation::" + rid

    @staticmethod
    def sample_node(sid):
        return "sample::" + sid

    @staticmethod
    def specimen_node(spid):
        return "specimen::" + spid

    @staticmethod
    def method_node(mk):
        return "method::" + mk

    @staticmethod
    def f_node(sid):
        return "f::" + sid

    def focus(self, node):
        records = set()
        memberships = set()
        samples = set()
        specimens = set()
        methods = set()
        states = set()
        groups = set()
        f_samples = set()
        selected_c = set()
        if node.startswith("observation::"):
            rid = node.split("::", 1)[1]
            if rid in self.records:
                records.add(rid)
        elif node.startswith("specimen::"):
            spid = node.split("::", 1)[1]
            if spid in self.specimens:
                specimens.add(spid)
                records.update(self.by_specimen.get(spid, ()))
                samples.add(self.specimens[spid]["sample_id"])
        elif node.startswith("sample::") or node.startswith("f::"):
            sid = node.split("::", 1)[1]
            if sid in self.samples:
                samples.add(sid)
                f_samples.add(sid)
                records.update(self.by_sample.get(sid, ()))
                specimens.update(sp["id"] for sp in self.specimens.values() if sp["sample_id"] == sid)
                memberships.update((s, g) for s, g in self.memberships if s == sid)
        elif node.startswith("method::"):
            mk = node.split("::", 1)[1]
            methods.add(mk)
            records.update(self.by_method.get(mk, ()))
        elif node in self.groups:
            groups.add(node)
            records.update(self.by_group.get(node, ()))
            memberships.update((s, g) for s, g in self.memberships if g == node)
        elif node in STATE_NAMES:
            states.add(node)
            records.update(rid for rid, refs in self.record_states.items() if node in refs)
            f_samples.update(sid for sid, codes in self.by_sample_state.items() if node in codes)
        elif node in C_CODES:
            selected_c.add(node)
            samples.update(self.ctx["relevant"][node])
            f_samples.update(samples)
            records.update(
                rid for rid, o in self.records.items() if o["sample_id"] in samples and self.record_states[rid]
            )
        edge_ids = set()
        # Sample / Sample F selection shows ALL physical subsamples, even if an
        # individual specimen has no observations yet. Single-observation paths
        # remain specific and are not expanded to the whole parent sample.
        if node.startswith(("sample::", "f::")):
            selected_sid = node.split("::", 1)[1]
            if selected_sid in self.samples:
                for spid, sp in self.specimens.items():
                    if sp["sample_id"] == selected_sid:
                        edge_ids.add(("sample_specimen", selected_sid, spid))
        # The isolated specimen itself still links back to its physical sample.
        elif node.startswith("specimen::"):
            spid = node.split("::", 1)[1]
            if spid in self.specimens:
                edge_ids.add(("sample_specimen", self.specimens[spid]["sample_id"], spid))
        focused_record_states = {}
        for rid in records:
            o = self.records[rid]
            sid, spid, gid = o["sample_id"], o["specimen_id"], o["group_id"]
            mk = method_key(o.get("method"))
            samples.add(sid)
            specimens.add(spid)
            methods.add(mk)
            groups.add(gid)
            f_samples.add(sid)
            memberships.add((sid, gid))
            edge_ids.add(("sample_specimen", sid, spid))
            edge_ids.add(("specimen_method", rid))
            edge_ids.add(("method_observation", rid))
            for state in self.record_states[rid]:
                if node in STATE_NAMES and state != node:
                    continue
                states.add(state)
                focused_record_states.setdefault(sid, set()).add(state)
                edge_ids.add(("observation_state", rid, state))
        for sid, gid in memberships:
            samples.add(sid)
            groups.add(gid)
            f_samples.add(sid)
            edge_ids.add(("group_sample", gid, sid))
        for sid in f_samples:
            for state in self.by_sample_state.get(sid, {}):
                # For a selected observation/method/specimen/group, only its
                # *own* state evidence is highlighted. Other observations of
                # this sample still inform F, but are not attributed to it.
                if node in STATE_NAMES and node != state:
                    continue
                if node.startswith(("observation::", "specimen::", "method::")) or node in self.groups:
                    if state not in focused_record_states.get(sid, set()):
                        continue
                states.add(state)
                edge_ids.add(("state_z", sid, state))
            edge_ids.add(("sample_f", sid))
            if node.startswith(("observation::", "specimen::", "method::")) or node in self.groups:
                if not focused_record_states.get(sid):
                    continue
            edge_ids.add(("f_merge", sid))
        for m in selected_c:
            edge_ids.add(("merge_c", m))
        nodes = {node}
        nodes.update(groups)
        nodes.update(self.sample_node(sid) for sid in samples)
        nodes.update(self.specimen_node(spid) for spid in specimens)
        nodes.update(self.method_node(mk) for mk in methods)
        nodes.update(self.record_node(rid) for rid in records)
        nodes.update(self.f_node(sid) for sid in f_samples)
        nodes.update(states)
        nodes.update(selected_c)
        # Linked sources are shown as related records only. They do not add evidence paths.
        if node.startswith("observation::"):
            ref = node.split("::", 1)[1]
            if ref in self.records:
                source = self.records[ref].get("source_observation_id")
                if source:
                    nodes.add(self.record_node(source))
                nodes.update(
                    self.record_node(k) for k, o in self.records.items() if o.get("source_observation_id") == ref
                )
        return nodes, edge_ids


ORDER_MODES = (("automatic", "Automatic"), ("by_id", "By ID"), ("by_group", "By Group"), ("custom", "Custom"))


def diagram_order_setting(p, kind):
    info = p.get("metadata", {}).get("diagram_order", {}).get(kind, {})
    return {"mode": info.get("mode", "automatic"), "custom": list(info.get("custom", []))}


def _custom_first(ids, custom, fallback):
    valid = set(ids)
    chosen = [x for x in custom if x in valid]
    chosen.extend(x for x in fallback if x not in set(chosen))
    return chosen


def ordered_records(p, index, mode=None, custom=None):
    setting = diagram_order_setting(p, "records")
    mode = setting["mode"] if mode is None else mode
    custom = setting["custom"] if custom is None else custom
    if mode == "by_id":
        return sorted(
            index.records,
            key=lambda rid: (
                natural_id(order_identifier(index.groups[index.records[rid]["group_id"]])),
                natural_id(order_identifier(index.samples[index.records[rid]["sample_id"]])),
                natural_id(order_identifier(index.specimens[index.records[rid]["specimen_id"]])),
                str(index.records[rid].get("method", "")).casefold(),
            ),
        )
    if mode == "by_group":
        return sorted(
            index.records,
            key=lambda rid: (
                natural_id(order_identifier(index.groups[index.records[rid]["group_id"]])),
                natural_id(order_identifier(index.samples[index.records[rid]["sample_id"]])),
                str(index.records[rid].get("method", "")).casefold(),
            ),
        )
    auto = list(index.record_order)
    return _custom_first(index.records, custom, auto) if mode == "custom" else auto


def ordered_samples(p, index, record_positions=None, mode=None, custom=None, record_ids=None):
    setting = diagram_order_setting(p, "samples")
    mode = setting["mode"] if mode is None else mode
    custom = setting["custom"] if custom is None else custom
    if mode == "by_id":
        return sorted(index.samples, key=lambda sid: natural_id(order_identifier(index.samples[sid])))
    if mode == "by_group":
        related = {
            sid: sorted(
                {g for s, g in index.memberships if s == sid},
                key=lambda gid: natural_id(order_identifier(index.groups[gid])),
            )
            for sid in index.samples
        }
        return sorted(
            index.samples,
            key=lambda sid: (
                natural_id(order_identifier(index.groups[related[sid][0]])) if related[sid] else ("\U0010ffff",),
                natural_id(order_identifier(index.samples[sid])),
            ),
        )
    if record_positions is None:
        if record_ids is None:
            record_ids = ordered_records(p, index)
        tracks = 1 if len(record_ids) <= 55 else 2 if len(record_ids) <= 120 else 3 if len(record_ids) <= 220 else 4
        record_positions = {rid: (0, i // tracks) for i, rid in enumerate(record_ids)}
    ys = [q[1] for q in record_positions.values()]
    mid = (min(ys) + max(ys)) / 2 if ys else 0
    auto = sorted(
        index.samples,
        key=lambda sid: (
            sum(record_positions[rid][1] for rid in index.by_sample.get(sid, ()) if rid in record_positions)
            / len([r for r in index.by_sample.get(sid, ()) if r in record_positions])
            if any(r in record_positions for r in index.by_sample.get(sid, ()))
            else mid,
            natural_id(order_identifier(index.samples[sid])),
        ),
    )
    return _custom_first(index.samples, custom, auto) if mode == "custom" else auto


def column_grid_positions(items, first_x, center_y, max_rows, column_step, row_step):
    """Arrange ordered items in vertical columns, filling each column top-to-bottom.
    Each column is vertically centered independently. The returned order remains
    the input order when read down the first column, then down subsequent columns.
    """
    items = list(items)
    if not items:
        return {}, 1, 0
    max_rows = max(1, int(max_rows))
    ncols = math.ceil(len(items) / max_rows)
    positions = {}
    for i, item in enumerate(items):
        col, row = divmod(i, max_rows)
        rows_in_col = min(max_rows, len(items) - col * max_rows)
        x = first_x + col * column_step
        y = center_y + (row - (rows_in_col - 1) / 2) * row_step
        positions[item] = (x, y)
    return positions, ncols, min(max_rows, len(items))


class _NodeEvents:
    def _bind(self, code, hover, clicked, doubled, tooltip):
        self.code = code
        self.on_hover = hover
        self.on_click = clicked
        self.on_double = doubled
        self.tooltip_text = str(tooltip or "")
        self.setAcceptHoverEvents(True)
        # Details are shown in the in-diagram floating overlay on hover / pin.
        self.setToolTip("")
        self.setZValue(6)

    def hoverEnterEvent(self, event):
        self.on_hover(self.code)
        event.accept()

    def hoverLeaveEvent(self, event):
        self.on_hover(None)
        event.accept()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.on_click(self.code)
            event.accept()
        else:
            event.ignore()

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.on_double(self.code)
            event.accept()
        else:
            event.ignore()

    def display(self, mode):
        # Keep the column/status fill in all interaction states. Highlighting
        # changes the outline and opacity, not the semantic node color.
        is_review = self.base_color == QColor(COLORS["f_review"]) and self.code.startswith(
            ("sample::", "specimen::", "f::")
        )
        if mode == "focus":
            self.setOpacity(1.0)
            border = self.base_color if self.code.startswith("f::") or is_review else QColor(COLORS["focus"])
            self.setPen(QPen(border, 3.0))
            self.setZValue(15)
        elif mode == "dim":
            self.setOpacity(0.15)
            self.setPen(QPen(self.base_color, 1.4))
            self.setZValue(6)
        else:
            self.setOpacity(1.0)
            self.setPen(
                QPen(QColor(COLORS["warning"]) if self.conflict else self.base_color, 2.4 if self.conflict else 1.9)
            )
            self.setZValue(6)
        self.setBrush(QBrush(node_fill_color(self.code, self.base_color, mode, self.conflict)))


class CircleNode(QGraphicsEllipseItem):
    _bind = _NodeEvents._bind
    hoverEnterEvent = _NodeEvents.hoverEnterEvent
    hoverLeaveEvent = _NodeEvents.hoverLeaveEvent
    mousePressEvent = _NodeEvents.mousePressEvent
    mouseDoubleClickEvent = _NodeEvents.mouseDoubleClickEvent
    display = _NodeEvents.display

    def __init__(
        self, x, y, radius, code, color, hover, clicked, doubled, tooltip="", tiny=False, conflict=False, label=None
    ):
        super().__init__(-radius, -radius, 2 * radius, 2 * radius)
        self.setPos(x, y)
        self.radius = radius
        self.base_color = QColor(color)
        self.conflict = conflict
        self.tiny = tiny
        self.label = label if label is not None else code
        self._bind(code, hover, clicked, doubled, tooltip)
        self.display("normal")

    def paint(self, painter, option, widget=None):
        super().paint(painter, option, widget)
        if self.tiny or not self.label:
            return
        painter.save()
        painter.setPen(QColor(COLORS["text_primary"]))
        txt = self.label
        if txt in STATE_NAMES or txt in C_NAMES:
            main, sub = txt.split("_", 1)
            big = QFont(FONT_FAMILY, 17, QFont.Weight.Bold)
            small = QFont(FONT_FAMILY, 11, QFont.Weight.Bold)
            wa = QFontMetricsF(big).horizontalAdvance(main)
            wb = QFontMetricsF(small).horizontalAdvance(sub)
            xx = -(wa + wb) / 2
            painter.setFont(big)
            painter.drawText(QPointF(xx, 6), main)
            painter.setFont(small)
            painter.drawText(QPointF(xx + wa, 13), sub)
        else:
            sz = 14 if len(txt) <= 3 else 11
            font = QFont(FONT_FAMILY, sz, QFont.Weight.Bold)
            while sz > 8 and QFontMetricsF(font).horizontalAdvance(txt) > self.rect().width() - 7:
                sz -= 1
                font.setPointSize(sz)
            painter.setFont(font)
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, txt)
        painter.restore()


def headings_for(idx):
    stats = idx.ctx["stats"]
    established = sum(idx.ctx["established"].values())
    compatible = sum(idx.ctx["compatible"].values())
    verdict = (
        "Review required"
        if idx.ctx["conflicts"] and not established
        else "Awaiting evidence"
        if idx.ctx["insufficient"]
        else f"{established} established"
        if established
        else f"{compatible} compatible"
    )
    return {
        "group": ("Study Groups", counted(len(idx.groups), "group")),
        "sample": (
            "Samples",
            counted(len(idx.samples), "sample") + f" ({stats['Samples with included records']} included)",
        ),
        "specimen": ("Specimens", counted(len(idx.specimens), "specimen")),
        "method": ("Methods", counted(len(idx.methods), "method")),
        "record": (
            "Observations",
            counted(len(idx.records), "observation") + f" ({stats['Included observations']} included)",
        ),
        "state": ("Formation\nDimensions", "3 dimensions"),
        "f": ("Sample-level\nFormation Components", counted(stats["Informative samples"], "informative sample")),
        "c": ("Context-level\nFormation Hypotheses", verdict),
    }


class HeadingNode(QGraphicsRectItem):
    @staticmethod
    def font_for(secondary):
        font = QFont(FONT_FAMILY)
        font.setPixelSize(HEADING_COUNT_SIZE if secondary else HEADING_TITLE_SIZE)
        font.setBold(True)
        return font

    @classmethod
    def width_for(cls, title, summary):
        return 16 + math.ceil(
            max(
                QFontMetricsF(cls.font_for(i)).horizontalAdvance(line)
                for i, txt in enumerate((title, summary))
                for line in txt.splitlines()
            )
        )

    def __init__(self, x, y, title, summary, width):
        super().__init__(-width / 2, 0, width, 86)
        self.setPos(x, y)
        self.text = title
        self.summary = summary
        self.setPen(QPen(Qt.PenStyle.NoPen))
        self.setZValue(4)
        self.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
        self.setData(0, "diagram_heading")

    def paint(self, painter, option, widget=None):
        painter.save()
        r = self.rect()
        painter.setPen(QColor(COLORS["heading"]))
        painter.setFont(self.font_for(False))
        painter.drawText(QRectF(r.left(), 0, r.width(), 52), Qt.AlignmentFlag.AlignCenter, self.text)
        painter.setFont(self.font_for(True))
        painter.setPen(QColor(COLORS["heading_summary"]))
        painter.drawText(QRectF(r.left(), 53, r.width(), 24), Qt.AlignmentFlag.AlignCenter, self.summary)
        painter.setPen(QPen(QColor(COLORS["heading_line"]), 1.6))
        painter.drawLine(QPointF(r.left(), 84), QPointF(r.right(), 84))
        painter.restore()


class ArrowEdge(QGraphicsPathItem):
    def __init__(self, start, end, color, edge_id, dashed=False, background=False):
        a, b = QPointF(*start), QPointF(*end)
        dx = max(16, abs(b.x() - a.x()) * 0.44)
        path = QPainterPath(a)
        path.cubicTo(QPointF(a.x() + dx, a.y()), QPointF(b.x() - dx, b.y()), b)
        super().__init__(path)
        self.edge_id = edge_id
        self.base = QColor(color)
        self.dashed = dashed
        self.background = background
        self.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
        self.setZValue(-4)
        size = 5.6 if background else 8.3
        arrow = QPolygonF([b, QPointF(b.x() - size, b.y() - size * 0.45), QPointF(b.x() - size, b.y() + size * 0.45)])
        self.head = QGraphicsPolygonItem(arrow, self)
        self.head.setPen(QPen(Qt.PenStyle.NoPen))
        self.head.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
        self.display("normal")

    def display(self, mode):
        if mode == "focus":
            col = QColor(COLORS["focus"])
            opacity = 1.0
            weight = 3.0 if self.background else 2.8
            z = 2
        elif mode == "dim":
            col = self.base
            opacity = 0.035
            weight = 1.0
            z = -7
        else:
            col = self.base
            opacity = 0.52 if self.background else (0.45 if self.dashed else 0.65)
            weight = 1.65 if self.background else 1.85
            z = -4
        pen = QPen(
            col,
            weight,
            Qt.PenStyle.DashLine if self.dashed else Qt.PenStyle.SolidLine,
            Qt.PenCapStyle.RoundCap,
            Qt.PenJoinStyle.RoundJoin,
        )
        if self.dashed:
            pen.setDashPattern([5, 4])
        self.setPen(pen)
        self.setOpacity(opacity)
        self.setZValue(z)
        self.head.setBrush(QBrush(col))


class DiagramView(QGraphicsView):
    LAYOUT = DETAILED_LAYOUT
    # Shared dimensions for node drawing and edge geometry.
    GROUP_RADIUS = LAYOUT["radii"]["group"]
    SAMPLE_RADIUS = LAYOUT["radii"]["sample"]
    SPECIMEN_RADIUS = LAYOUT["radii"]["specimen"]
    FORMATION_RADIUS = LAYOUT["radii"]["formation"]
    METHOD_RADIUS = LAYOUT["radii"]["method"]
    OBSERVATION_RADIUS = LAYOUT["radii"]["observation"]
    HUB_RADIUS = LAYOUT["radii"]["hub"]
    METHOD_MAX_ROWS = LAYOUT["max_rows"]["method"]
    METHOD_COLUMN_STEP = LAYOUT["fixed_spacing"]["method"]["column_step"]
    METHOD_ROW_STEP = LAYOUT["fixed_spacing"]["method"]["row_step"]
    WIDTH = 2580

    @classmethod
    def proportional_spacing(cls, node_type, axis):
        """Return Sample/Specimen pitch scaled from the Observation baseline.
        axis is 'column' or 'row'. The returned value is centre-to-centre
        spacing, not an edge gap.
        """
        baseline = cls.LAYOUT["observation_baseline"][f"{axis}_step"]
        baseline_radius = cls.LAYOUT["radii"]["observation"]
        node_radius = cls.LAYOUT["radii"][node_type]
        multiplier = cls.LAYOUT["auto_spacing_scale"][node_type][axis]
        return baseline * (node_radius / baseline_radius) * multiplier

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setScene(QGraphicsScene(self))
        self.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        self.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        self.setBackgroundBrush(QBrush(QColor(COLORS["background"])))
        self.setDragMode(QGraphicsView.DragMode.NoDrag)
        self.setCursor(Qt.CursorShape.ArrowCursor)
        self.viewport().setCursor(Qt.CursorShape.ArrowCursor)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorViewCenter)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setStyleSheet(STYLES["canvas"])
        self._pan_start = None
        self._pan_button = None
        self._pan_moved = False
        self._fit_in_progress = False
        self._zoom_factor = 1.0
        self.autofit = True
        self.nodes = {}
        self.edges = []
        self.index = None
        self.pinned = None
        self.hovered = None
        self._headings = []
        self._header_rects = []
        self._annotation_items = []
        self._overlay = None
        self._overlay_text = None
        self._layout = {}

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.autofit and self.scene().items():
            self.fit_content()

    def wheelEvent(self, event):
        delta = event.angleDelta().y()
        if not delta:
            event.ignore()
            return
        factor = 1.15 if delta > 0 else 1 / 1.15
        if 0.15 <= self._zoom_factor * factor <= 25:
            self.autofit = False
            self.scale(factor, factor)
            self._zoom_factor *= factor
        event.accept()

    def fit_content(self):
        if self._fit_in_progress or not self._headings or self.scene().sceneRect().isEmpty():
            return
        self._fit_in_progress = True
        try:
            rect = self.scene().sceneRect().adjusted(-15, -15, 15, 15)
            self.resetTransform()
            self.fitInView(rect, Qt.AspectRatioMode.KeepAspectRatio)
            self.autofit = True
            self._zoom_factor = 1.0
        finally:
            self._fit_in_progress = False

    def zoom_in(self):
        self.autofit = False
        self._zoom_factor *= 1.2
        self.scale(1.2, 1.2)

    def zoom_out(self):
        self.autofit = False
        self._zoom_factor /= 1.2
        self.scale(1 / 1.2, 1 / 1.2)

    def mousePressEvent(self, event):
        position = event.position().toPoint()
        if event.button() in (Qt.MouseButton.LeftButton, Qt.MouseButton.MiddleButton):
            scene_point = self.mapToScene(position)
            if any(rect.contains(scene_point) for rect in self._header_rects):
                event.accept()
                return
            item = self.itemAt(position)
            while item is not None and not isinstance(item, CircleNode):
                item = item.parentItem()
            if event.button() == Qt.MouseButton.MiddleButton or item is None:
                self._pan_start = position
                self._pan_button = event.button()
                self._pan_moved = False
                event.accept()
                return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._pan_start is not None:
            location = event.position().toPoint()
            delta = location - self._pan_start
            if delta.manhattanLength() > 1:
                self._pan_moved = True
                self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() - delta.x())
                self.verticalScrollBar().setValue(self.verticalScrollBar().value() - delta.y())
            self._pan_start = location
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self._pan_start is not None and event.button() == self._pan_button:
            if not self._pan_moved and self._pan_button == Qt.MouseButton.LeftButton:
                self.clear_pin()
            self._pan_start = None
            self._pan_button = None
            self._pan_moved = False
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def label(self, x, y, content, size=10, color=None, bold=False):
        text = QGraphicsTextItem()
        text.setPlainText(str(content))
        font = QFont(FONT_FAMILY, size)
        font.setBold(bold)
        text.setFont(font)
        text.setDefaultTextColor(QColor(color or COLORS["text_secondary"]))
        rect = text.boundingRect()
        text.setPos(x - rect.width() / 2, y - rect.height() / 2)
        text.setZValue(24)
        text.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
        self.scene().addItem(text)
        self._annotation_items.append(text)
        return text

    def heading(self, x, key, width):
        title, summary = self.heading_text[key]
        item = HeadingNode(x, HEADING_Y, title, summary, width)
        self.scene().addItem(item)
        self._headings.append(item)
        self._header_rects.append(item.sceneBoundingRect())

    def circle(self, x, y, radius, key, color, tip, callback, tiny=False, conflict=False, label=None):
        item = CircleNode(
            x, y, radius, key, color, self.set_hover, self.toggle_pin, callback, tip, tiny, conflict, label
        )
        self.scene().addItem(item)
        self.nodes[key] = item
        return item

    def edge(self, a, b, color, key, dashed=False, background=False):
        item = ArrowEdge(a, b, color, key, dashed, background)
        self.scene().addItem(item)
        self.edges.append(item)
        return item

    def render_overview(self, p, on_group, on_c, on_sample, on_f):
        idx = self.index
        scene = self.scene()
        ctx = idx.ctx
        group_ids = list(idx.groups)
        order = ordered_samples(p, idx)
        if diagram_order_setting(p, "samples")["mode"] == "automatic":
            priority = {g: i for i, g in enumerate(group_ids)}
            order.sort(
                key=lambda s: min((priority[g] for sid, g in idx.memberships if sid == s), default=len(priority))
            )
        cfg = OVERVIEW_LAYOUT
        limit = cfg["max_rows"]
        group_step = cfg["group_column_step"]
        sample_step = cfg["sample_column_step"]
        groups, ng, rg = column_grid_positions(group_ids, cfg["group_x"], 0, limit, group_step, cfg["group_row_step"])
        # A small offset across columns keeps parallel sample and F links distinct.
        count = max(1, math.ceil(len(order) / limit))
        pitch = max(cfg["minimum_pitch"], 9 * count + cfg["column_offset"])
        span = max(cfg["minimum_span"], rg * cfg["group_row_step"], min(limit, len(order)) * pitch)
        cy = span / 2 + cfg["top"]
        sx = cfg["group_x"] + group_step * (ng - 1) + cfg["group_sample_gap"]
        fx = sx + cfg["sample_formation_gap"] + sample_step * (count - 1)
        hx = fx + sample_step * (count - 1) + cfg["formation_hub_gap"]
        cx = hx + cfg["hub_context_gap"]
        self.WIDTH = cx + cfg["right"]
        height = span + cfg["top"] + cfg["bottom"]
        scene.setSceneRect(QRectF(0, 0, self.WIDTH, height))
        groups = {gid: (x, y + cy) for gid, (x, y) in groups.items()}
        samples = {}
        forms = {}
        for i, sid in enumerate(order):
            col, row = divmod(i, limit)
            y = cy + (row - (min(len(order), 24) - 1) / 2) * pitch + (col - (count - 1) / 2) * cfg["column_offset"]
            samples[sid] = (sx + col * sample_step, y)
            forms[sid] = (fx + col * sample_step, y)
        cpos = {m: (cx, cy + (i - 1.5) * cfg["context_step"]) for i, m in enumerate(C_CODES)}
        self._layout = {
            "groups": groups,
            "samples": samples,
            "f": forms,
            "c": cpos,
            "height": height,
            "width": self.WIDTH,
            "sample_order": order,
        }
        for key, mid in [
            ("group", cfg["group_x"] - 105 + (ng - 1) * group_step / 2),
            ("sample", sx + (count - 1) * sample_step / 2),
            ("f", fx + (count - 1) * sample_step / 2),
            ("c", cx),
        ]:
            width = max(
                HeadingNode.width_for(*self.heading_text[key]),
                {"group": 255 + (ng - 1) * group_step, "sample": 230, "f": 255, "c": 255}[key],
            )
            self.heading(mid, key, width)
        for x in (sx - 145, (sx + fx + sample_step * (count - 1)) / 2, hx + 18):
            scene.addLine(
                x, 112, x, height - 70, QPen(QColor(COLORS["overview_divider"]), 1, Qt.PenStyle.DotLine)
            ).setZValue(-8)
        for gid, (x, y) in groups.items():
            g = idx.groups[gid]
            self.circle(x, y, 14, gid, COLORS["group_border"], study_name(g) + "\n" + full_identifier(g), on_group, label="")
            font = QFont(FONT_FAMILY, 12)
            fm = QFontMetricsF(font)
            title = fm.elidedText(study_name(g), Qt.TextElideMode.ElideRight, 208)
            label = self.label(x - 23 - fm.horizontalAdvance(title) / 2, y, title, 12, COLORS["text_primary"])
            label.setToolTip(study_name(g))
        for sid, (x, y) in samples.items():
            s = idx.samples[sid]
            r = idx.results[sid]
            tip = full_identifier(s) + "\n" + sample_summary(s) + "\n" + formation_text(r) + "\n" + "\n".join(status_text(r, d) for d in STATES)
            if not s.get("included_in_context", True):
                tip += "\nOutside context"
            self.circle(
                x,
                y,
                11,
                idx.sample_node(sid),
                COLORS["f_review"] if r["review_required"] else COLORS["sample_border"],
                tip,
                on_sample,
                label="",
            )
            xx, yy = forms[sid]
            self.circle(xx, yy, 11, idx.f_node(sid), formation_color(r), tip, on_f, label="")
            self.edge(
                (x + 12, y),
                (xx - 12, yy),
                COLORS["provenance"],
                ("sample_f", sid),
                dashed=not r["informative"],
                background=True,
            )
            if sid in ctx["informative_ids"]:
                self.edge(
                    (xx + 12, yy),
                    (hx - 12, cy),
                    COLORS["line"],
                    ("f_merge", sid),
                    dashed=len(r["f"]) != 1,
                    background=True,
                )
        for sid, gid in idx.memberships:
            gx, gy = groups[gid]
            x, y = samples[sid]
            enabled = any(active_record(idx.records[rid]) for rid in idx.by_sample_group.get((sid, gid), ()))
            self.edge(
                (gx + 15, gy),
                (x - 12, y),
                COLORS["provenance"],
                ("group_sample", gid, sid),
                dashed=not enabled,
                background=True,
            )
        hub = scene.addEllipse(hx - 9, cy - 9, 18, 18, QPen(QColor("white")), QBrush(QColor(COLORS["F"])))
        hub.setZValue(6)
        for m, (x, y) in cpos.items():
            color = context_color(ctx, m)
            self.circle(x, y, 34, m, color, C_NAMES[m] + "\n" + ctx["reasons"][m], on_c)
            self.label(
                x, y + 53, ctx["status"][m], 11, COLORS["text_secondary"] if color == COLORS["negative"] else color, True
            )
            if ctx["compatible"][m]:
                self.edge((hx + 12, cy), (x - 36, y), COLORS["C"], ("merge_c", m), dashed=not ctx["established"][m])

    def render_project(self, p, on_group, on_state, on_c, on_observation, on_sample, on_specimen, on_method, on_f):
        saved_pin = self.pinned
        scene = self.scene()
        scene.clear()
        self.nodes = {}
        self.edges = []
        self.hovered = None
        self._overlay = None
        self._overlay_text = None
        self._headings = []
        self._header_rects = []
        self._annotation_items = []
        self.index = EvidenceIndex(p)
        idx = self.index
        self.heading_text = headings_for(self.index)
        if not p["groups"] and not p["samples"]:
            self.pinned = None
            self._layout = {}
            self.scene().setSceneRect(QRectF())
            return
        if getattr(self, "overview", False):
            self.render_overview(p, on_group, on_c, on_sample, on_f)
            self.finish_scene(scene, saved_pin)
            return
        review_samples = {sid for sid in idx.samples if idx.results[sid]["review_required"]}
        # Adaptive multi-column layout. All limits and spacing values are
        # defined in config.DETAILED_LAYOUT.
        cfg = self.LAYOUT
        max_rows = cfg["max_rows"]
        radii = cfg["radii"]
        fixed = cfg["fixed_spacing"]
        canvas = cfg["canvas"]
        baseline = cfg["observation_baseline"]
        group_order = list(idx.groups)
        record_order = ordered_records(p, idx)
        group_cols = max(1, math.ceil(len(group_order) / max_rows["group"]))
        sample_cols = max(1, math.ceil(len(p["samples"]) / max_rows["sample"]))
        specimen_cols = max(1, math.ceil(len(p["specimens"]) / max_rows["specimen"]))
        method_cols = max(1, math.ceil(len(idx.method_order) / max_rows["method"]))
        record_cols = max(1, math.ceil(len(record_order) / max_rows["observation"]))
        group_rows = min(max_rows["group"], len(group_order)) if group_order else 1
        sample_rows = min(max_rows["sample"], len(p["samples"])) if p["samples"] else 1
        specimen_rows = min(max_rows["specimen"], len(p["specimens"])) if p["specimens"] else 1
        method_rows = min(max_rows["method"], len(idx.method_order)) if idx.method_order else 1
        record_rows = min(max_rows["observation"], len(record_order)) if record_order else 1
        # Observation is the standard pitch. Sample and Specimen are scaled
        # in both axes by their radius / Observation radius ratio.
        group_col_step = fixed["group"]["column_step"]
        group_row_step = fixed["group"]["row_step"]
        sample_col_step = self.proportional_spacing("sample", "column")
        sample_row_step = self.proportional_spacing("sample", "row")
        specimen_col_step = self.proportional_spacing("specimen", "column")
        specimen_row_step = self.proportional_spacing("specimen", "row")
        method_col_step = fixed["method"]["column_step"]
        method_row_step = fixed["method"]["row_step"]
        record_col_step = baseline["column_step"]
        record_row_step = baseline["row_step"]
        group_span = max(0, group_rows - 1) * group_row_step
        sample_span = max(0, sample_rows - 1) * sample_row_step
        specimen_span = max(0, specimen_rows - 1) * specimen_row_step
        record_span = max(0, record_rows - 1) * record_row_step
        method_span = max(0, method_rows - 1) * method_row_step + 2 * radii["method"]
        span = max(
            canvas["minimum_span"],
            group_span + canvas["vertical_padding"],
            sample_span + canvas["vertical_padding"],
            specimen_span + canvas["vertical_padding"],
            record_span + canvas["vertical_padding"],
            method_span + canvas["vertical_padding"],
        )
        top = canvas["top"]
        height = top + span + canvas["bottom_padding"]
        center = top + span / 2
        # The node grid and both heading lines share a measured lane.
        f_col_step = sample_col_step
        widths = {}
        left = {}
        nx = {}
        cursor = 9
        grid_spans = {
            "group": (group_cols - 1) * group_col_step,
            "sample": (sample_cols - 1) * sample_col_step,
            "specimen": (specimen_cols - 1) * specimen_col_step,
            "method": (method_cols - 1) * method_col_step,
            "record": (record_cols - 1) * record_col_step,
            "state": 0,
            "f": (sample_cols - 1) * f_col_step,
            "c": 0,
        }
        label_room = cfg["group_citation"]["width"] + cfg["group_citation"]["gap"]
        for key, extent in grid_spans.items():
            pad = label_room if key == "group" else 0
            minimum = cfg["minimum_widths"].get(key, cfg["default_width"])
            width = max(minimum, extent + pad + cfg["node_padding"], HeadingNode.width_for(*self.heading_text[key]))
            widths[key] = width
            nx[key] = cursor + width / 2
            left[key] = nx[key] - extent / 2 + pad / 2
            cursor += width + cfg["column_gaps"].get(key, cfg["default_gap"])
        group_base_x, sample_base_x, specimen_base_x, method_base_x, record_base_x, state_x, f_base_x, context_x = (
            left.values()
        )
        group_last_x = group_base_x + grid_spans["group"]
        sample_last_x = sample_base_x + grid_spans["sample"]
        specimen_last_x = specimen_base_x + grid_spans["specimen"]
        method_last_x = method_base_x + grid_spans["method"]
        record_last_x = record_base_x + grid_spans["record"]
        f_last_x = f_base_x + grid_spans["f"]
        hubx = (f_last_x + context_x) / 2
        self.WIDTH = cursor
        scene.setSceneRect(QRectF(0, 0, self.WIDTH, height))
        group_positions, _, _ = column_grid_positions(
            group_order, group_base_x, center, max_rows["group"], group_col_step, group_row_step
        )
        record_positions, _, _ = column_grid_positions(
            record_order, record_base_x, center, max_rows["observation"], record_col_step, record_row_step
        )
        specimen_order = sorted(
            idx.specimens,
            key=lambda sp: (
                sum(record_positions[r][1] for r in idx.by_specimen.get(sp, ())) / len(idx.by_specimen[sp])
                if idx.by_specimen.get(sp)
                else center,
                natural_id(order_identifier(idx.specimens[sp])),
            ),
        )
        specimen_positions, _, _ = column_grid_positions(
            specimen_order, specimen_base_x, center, max_rows["specimen"], specimen_col_step, specimen_row_step
        )
        sample_order = ordered_samples(p, idx, record_positions=record_positions)
        sample_positions, _, _ = column_grid_positions(
            sample_order, sample_base_x, center, max_rows["sample"], sample_col_step, sample_row_step
        )
        # One Formation Component per Sample; same row/column geometry.
        f_positions = {
            sid: (f_base_x + (sample_positions[sid][0] - sample_base_x), sample_positions[sid][1])
            for sid in sample_order
        }

        # Method spacing is fixed (not radius-scaled), but its column count
        # and maximum rows are centrally configured.
        def method_mean_y(mk):
            rids = idx.by_method[mk]
            return sum(record_positions[r][1] for r in rids) / len(rids)

        ordering = sorted(idx.method_order, key=lambda mk: (method_mean_y(mk), idx.methods[mk].casefold(), mk))
        methods, _, _ = column_grid_positions(
            ordering, method_base_x, center, max_rows["method"], method_col_step, method_row_step
        )
        state_offsets = cfg["state_layout"]["offsets"]
        states = {code: (state_x, center + offset) for code, offset in state_offsets.items()}
        context_step = cfg["context_layout"]["row_step"]
        cpositions = {m: (context_x, center + (i - 1.5) * context_step) for i, m in enumerate(C_CODES)}
        for key, mid in nx.items():
            self.heading(mid, key, widths[key])
        method_left = method_base_x - radii["method"]
        method_right = method_last_x + radii["method"]
        separator_xs = (
            (group_last_x + radii["group"] + sample_base_x - radii["sample"]) / 2,
            (sample_last_x + radii["sample"] + specimen_base_x - radii["specimen"]) / 2,
            (specimen_last_x + radii["specimen"] + method_left) / 2,
            (method_right + record_base_x - radii["observation"]) / 2,
            (record_last_x + radii["observation"] + state_x - cfg["state_layout"]["anchor"]) / 2,
            (state_x + cfg["state_layout"]["anchor"] + f_base_x - radii["formation"] - 1) / 2,
            (f_last_x + radii["formation"] + 1 + context_x - cfg["context_layout"]["anchor"]) / 2,
        )
        for x in separator_xs:
            ln = scene.addLine(
                x,
                cfg["separator_top"],
                x,
                height - cfg["separator_bottom"],
                QPen(QColor(COLORS["detail_divider"]), 1, Qt.PenStyle.DotLine),
            )
            ln.setZValue(-8)
            ln.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
        self._layout = {
            "groups": group_positions,
            "samples": sample_positions,
            "specimens": specimen_positions,
            "methods": methods,
            "records": record_positions,
            "states": states,
            "f": f_positions,
            "c": cpositions,
            "record_order": record_order,
            "sample_order": sample_order,
            "group_columns": group_cols,
            "sample_columns": sample_cols,
            "specimen_columns": specimen_cols,
            "formation_columns": sample_cols,
            "record_columns": record_cols,
            "method_columns": method_cols,
            "method_rows": method_rows,
            "max_rows": dict(max_rows),
            "spacing": {
                "group": (group_col_step, group_row_step),
                "sample": (sample_col_step, sample_row_step),
                "specimen": (specimen_col_step, specimen_row_step),
                "method": (method_col_step, method_row_step),
                "observation": (record_col_step, record_row_step),
            },
            "height": height,
            "width": self.WIDTH,
        }
        for gid, (x, y) in group_positions.items():
            g = idx.groups[gid]
            self.circle(
                x,
                y,
                self.GROUP_RADIUS,
                gid,
                COLORS["group_border"],
                f"ID: {full_identifier(g) or '(not specified)'}\n"
                f"Title: {g.get('title', '')}\n"
                f"Citation: {g.get('citation', '')}\n"
                f"Full citation: {g.get('full_citation', '')}\n"
                f"{len(members(g))} linked samples\n"
                "Double-click: group details",
                on_group,
                label="",
            )
            citation = study_name(g)
            if citation:
                item = QGraphicsTextItem()
                font = QFont(FONT_FAMILY, cfg["group_citation"]["font_size"])
                metrics = QFontMetricsF(font)
                room = cfg["group_citation"]["width"] - 10
                if metrics.horizontalAdvance(citation) > room * 1.7:
                    citation = metrics.elidedText(citation, Qt.TextElideMode.ElideRight, room)
                item.setHtml(f'<div style="text-align: right;">{html.escape(citation)}</div>')
                item.setFont(font)
                item.setDefaultTextColor(QColor(COLORS["text_primary"]))
                item.setTextWidth(cfg["group_citation"]["width"])
                item.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
                item.setZValue(24)
                rect = item.boundingRect()
                # Right-align each citation to the circle and keep a small,
                # consistent gap between the text and the node boundary.
                item.setPos(x - radii["group"] - cfg["group_citation"]["gap"] - rect.width(), y - rect.height() / 2)
                scene.addItem(item)
                self._annotation_items.append(item)
        for sid, (x, y) in sample_positions.items():
            s = idx.samples[sid]
            r = idx.results[sid]
            nsp = sum(sp["sample_id"] == sid for sp in p["specimens"])
            tip = (
                f"ID: {full_identifier(s) or '(not specified)'}\n"
                f"{s.get('material', '')} | {s.get('layer', '')} | {s.get('position', '')}\n"
                f"{sample_summary(s)}\n"
                f"{nsp} specimens; {r['record_count']} observations\n"
            )
            if r["review_required"]:
                tip += "Note:" + describe_sample_conflict(r) + "\n"
            tip += "Double-click: sample evidence and assessment"
            sample_color = COLORS["f_review"] if sid in review_samples else COLORS["sample_border"]
            self.circle(
                x, y, self.SAMPLE_RADIUS, idx.sample_node(sid), sample_color, tip, on_sample, label="", conflict=False
            )
            fx, fy = f_positions[sid]
            ftip = (
                f"Sample: {display_identifier(s)}\nFormation: {formation_text(r)}\n"
                + "  |  ".join(d + ": " + status_text(r, d) for d in STATES)
                + "\n"
                + describe_sample_conflict(r)
                + "\nDouble-click: study comparison"
            )
            f_color = formation_color(r)
            f_status = (
                REVIEW
                if r["review_required"]
                else (
                    UNASSESSED
                    if r["not_assessed"]
                    else (FIXED if len(r["f"]) == 1 else (LIMITED if r["informative"] else OPEN))
                )
            )
            self.circle(
                fx,
                fy,
                self.FORMATION_RADIUS,
                idx.f_node(sid),
                f_color,
                ftip + f"\nAssessment status: {f_status}",
                on_f,
                conflict=False,
                label="",
            )
        for spid, (x, y) in specimen_positions.items():
            sp = idx.specimens[spid]
            r = specimen_assessment(p, spid)
            parent_sample = idx.samples[sp["sample_id"]]
            tip = (
                f"ID: {full_identifier(sp) or '(not specified)'}\n"
                f"Sample: {display_identifier(parent_sample)}\n"
                f"{sp.get('description', '')}\n"
                f"{len(idx.by_specimen.get(spid, ()))} observations\n"
                + ("CONFLICT: " + ", ".join(r["conflicts"]) + "\n" if r["conflicts"] else "")
                + "Double-click: specimen evidence"
            )
            specimen_color = COLORS["f_review"] if sp["sample_id"] in review_samples else COLORS["specimen_border"]
            self.circle(
                x,
                y,
                self.SPECIMEN_RADIUS,
                idx.specimen_node(spid),
                specimen_color,
                tip,
                on_specimen,
                tiny=True,
                conflict=False,
            )
        for mk, (x, y) in methods.items():
            alias = method_abbreviation_for(p, idx.methods[mk])
            tip = (
                f"Method: {idx.methods[mk]}"
                + (f" [{alias}]" if alias else "")
                + f"\n{len(idx.by_method[mk])} observations\n"
                + "Double-click: observations by method"
            )
            self.circle(
                x, y, self.METHOD_RADIUS, idx.method_node(mk), COLORS["method_border"], tip, on_method, label=""
            )
        for rid, (x, y) in record_positions.items():
            o = idx.records[rid]
            assessments = ", ".join(
                dim
                + ": "
                + str(
                    o.get("assessments", {})
                    .get(dim, {})
                    .get("value", o.get("assessments", {}).get(dim, {}).get("status", "Not assessed"))
                )
                for dim in STATES
            )
            sample = idx.samples[o["sample_id"]]
            specimen = idx.specimens[o["specimen_id"]]
            group = idx.groups[o["group_id"]]
            tip = (
                f"{method_display_name(o.get('method'), o.get('method_abbreviation'))}\n"
                f"Group: {display_identifier(group)} | Sample: {display_identifier(sample)}\n"
                f"Specimen: {display_identifier(specimen)}\n{assessments}\n"
                + (inclusion_reason(sample, o) + "\n" if not included(sample, o) else "")
                + str(o.get("result", ""))[:320]
                + "\nDouble-click: edit observation"
            )
            self.circle(
                x,
                y,
                self.OBSERVATION_RADIUS,
                idx.record_node(rid),
                COLORS["observation_border"],
                tip,
                on_observation,
                tiny=True,
            )
        for dim, codes in STATES.items():
            above = states[codes[0]][1] - cfg["state_layout"]["label_offset"]
            self.label(
                nx["state"], above, {"T": "THERMAL", "D": "DEPOSITIONAL", "H": "HOMININ"}[dim], 10, COLORS[f"{dim}_border"], True
            )
            for state in codes:
                x, y = states[state]
                self.circle(
                    x,
                    y,
                    radii["state"],
                    state,
                    COLORS[f"{dim}_border"],
                    f"{state}: {STATE_NAMES[state]}\nDouble-click: definitions",
                    on_state,
                )
        ctx = idx.ctx
        for m, (x, y) in cpositions.items():
            status = ctx["status"][m]
            tone = context_color(ctx, m)
            self.circle(
                x,
                y,
                radii["context"],
                m,
                tone,
                f"{m}: {C_NAMES[m]}\n{status}\nReview required: {ctx['conflicts']} sample(s)\nDouble-click: context evidence",
                on_c,
            )
            self.label(
                x,
                y + cfg["context_layout"]["label_offset"],
                status,
                9,
                COLORS["text_secondary"] if tone == COLORS["negative"] else tone,
            )
        if ctx["conflicted_sample_ids"]:
            self.label(
                nx["c"],
                center + cfg["context_layout"]["review_label_offset"],
                f"Review required: {ctx['conflicts']} sample(s)\n(Red circle)",
                11,
                COLORS["f_review"],
                True,
            )
        # Edge 1: Study Group → Sample is membership, not a scientific claim.
        for sid, gid in sorted(idx.memberships, key=lambda x: (natural_id(x[1]), natural_id(x[0]))):
            gx, gy = group_positions[gid]
            sx, sy = sample_positions[sid]
            # Membership without any observation is retained as a dashed link.
            has = bool(idx.by_sample_group.get((sid, gid)))
            self.edge(
                (gx + self.GROUP_RADIUS + 2, gy),
                (sx - self.SAMPLE_RADIUS - 2, sy),
                COLORS["provenance"],
                ("group_sample", gid, sid),
                dashed=not has,
                background=True,
            )
        # Edge 2: Sample → Specimen; only real child specimens.
        for spid, (x, y) in specimen_positions.items():
            sid = idx.specimens[spid]["sample_id"]
            sx, sy = sample_positions[sid]
            self.edge(
                (sx + self.SAMPLE_RADIUS + 2, sy),
                (x - self.SPECIMEN_RADIUS - 2, y),
                COLORS["provenance"],
                ("sample_specimen", sid, spid),
                background=True,
            )
        # Edges 3-4: Specimen → Method → Observation are keyed by observation ID.
        for rid in record_order:
            o = idx.records[rid]
            spid = o["specimen_id"]
            mk = method_key(o.get("method"))
            spx, spy = specimen_positions[spid]
            mx, my = methods[mk]
            ox, oy = record_positions[rid]
            half_method_width = self.METHOD_RADIUS
            self.edge(
                (spx + self.SPECIMEN_RADIUS + 2, spy),
                (mx - half_method_width - 2, my),
                COLORS["provenance"],
                ("specimen_method", rid),
                background=True,
            )
            self.edge(
                (mx + half_method_width + 2, my),
                (ox - self.OBSERVATION_RADIUS - 2, oy),
                COLORS["provenance"],
                ("method_observation", rid),
                background=True,
            )
        # Edge 5: Observation → assessed formation states (no invented arrows).
        for rid, refs in idx.record_states.items():
            ox, oy = record_positions[rid]
            for state, mode in refs.items():
                tx, ty = states[state]
                self.edge(
                    (ox + self.OBSERVATION_RADIUS + 2, oy),
                    (tx - cfg["state_layout"]["anchor"], ty),
                    COLORS[f"{state[0]}_border"],
                    ("observation_state", rid, state),
                    dashed=mode == "unresolved",
                )
        # Edge 6: shared formation dimensions → per-sample F, after synthesis.
        for sid, codes in idx.by_sample_state.items():
            fx, fy = f_positions[sid]
            for state, status in codes.items():
                tx, ty = states[state]
                color = COLORS["warning"] if status == "review" else COLORS[f"{state[0]}_border"]
                self.edge(
                    (tx + cfg["state_layout"]["anchor"], ty),
                    (fx - self.FORMATION_RADIUS - cfg["formation_layout"]["state_edge_padding"], fy),
                    color,
                    ("state_z", sid, state),
                    dashed=(status != "selected"),
                )
        for sid, (fx, fy) in f_positions.items():
            if sid not in ctx["informative_ids"]:
                continue
            confirmed = len(idx.results[sid]["f"]) == 1
            self.edge(
                (fx + self.FORMATION_RADIUS + cfg["formation_layout"]["state_edge_padding"], fy),
                (hubx - self.HUB_RADIUS - 3, center),
                COLORS["line"],
                ("f_merge", sid),
                dashed=not confirmed,
                background=True,
            )
        hub = QGraphicsEllipseItem(-self.HUB_RADIUS, -self.HUB_RADIUS, 2 * self.HUB_RADIUS, 2 * self.HUB_RADIUS)
        hub.setPos(hubx, center)
        hub.setBrush(QBrush(QColor(COLORS["F"])))
        hub.setPen(QPen(QColor("white"), 1))
        hub.setZValue(6)
        hub.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
        scene.addItem(hub)
        for m, (x, y) in cpositions.items():
            if ctx["compatible"][m]:
                self.edge(
                    (hubx + self.HUB_RADIUS + cfg["formation_layout"]["hub_edge_anchor"], center),
                    (x - cfg["context_layout"]["anchor"], y),
                    COLORS["C"],
                    ("merge_c", m),
                    dashed=not ctx["established"][m],
                )
        if not group_order:
            self.label(nx["group"], center, "Use Data Manager to add a study group", 12)
        self.finish_scene(scene, saved_pin)

    def finish_scene(self, scene, saved_pin):
        self._overlay = QGraphicsRectItem()
        self._overlay.setPen(QPen(QColor(COLORS["overlay_border"]), 1))
        self._overlay.setBrush(QBrush(QColor("white")))
        self._overlay.setZValue(26)
        self._overlay.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
        scene.addItem(self._overlay)
        self._overlay_text = QGraphicsTextItem(self._overlay)
        self._overlay_text.setFont(QFont(FONT_FAMILY, 11))
        self._overlay_text.setDefaultTextColor(QColor(COLORS["text_primary"]))
        self._overlay_text.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
        self._overlay.setVisible(False)
        self.pinned = saved_pin if saved_pin in self.nodes else None
        self.apply_focus()
        self.fit_content()
        QTimer.singleShot(0, self.fit_content)

    def set_hover(self, code):
        self.hovered = code
        self.apply_focus()

    def toggle_pin(self, code):
        self.pinned = None if self.pinned == code else code
        self.hovered = None
        self.apply_focus()

    def clear_pin(self):
        self.pinned = None
        self.hovered = None
        self.apply_focus()

    def apply_focus(self):
        for item in self._annotation_items:
            item.setVisible(True)
            item.setOpacity(1.0)
            item.setZValue(24)
        key = self.hovered or self.pinned
        if not key or key not in self.nodes or self.index is None:
            for node in self.nodes.values():
                node.display("normal")
            for edge in self.edges:
                edge.display("normal")
            if self._overlay:
                self._overlay.setVisible(False)
            return
        nodes, edges = self.index.focus(key)
        for code, node in self.nodes.items():
            if code in nodes:
                node.display("focus")
            elif code in C_CODES and key not in C_CODES:
                node.display("normal")
            else:
                node.display("dim")
        for edge in self.edges:
            if edge.edge_id[0] == "merge_c" and key not in C_CODES:
                edge.display("normal")
            else:
                edge.display("focus" if edge.edge_id in edges else "dim")
        text = ""
        if key.startswith("observation::"):
            rid = key.split("::", 1)[1]
            observation = self.index.records[rid]
            group = self.index.groups[observation["group_id"]]
            sample = self.index.samples[observation["sample_id"]]
            specimen = self.index.specimens[observation["specimen_id"]]
            text = (
                f"Observation\n{method_display_name(observation.get('method'), observation.get('method_abbreviation'))}\n"
                f"Group: {display_identifier(group)}\n"
                f"Sample: {display_identifier(sample)}\n"
                f"Specimen: {display_identifier(specimen)}"
            )
        elif key.startswith("specimen::"):
            spid = key.split("::", 1)[1]
            specimen = self.index.specimens[spid]
            parent = self.index.samples[specimen["sample_id"]]
            text = (
                f"Specimen\nID: {full_identifier(specimen)}\n"
                f"Sample: {display_identifier(parent)}\n"
                f"{len(self.index.by_specimen.get(spid, ()))} observation(s)"
            )
        elif key.startswith("sample::") or key.startswith("f::"):
            sid = key.split("::", 1)[1]
            sample = self.index.samples[sid]
            text = (
                f"Sample\nID: {full_identifier(sample)}\n"
                f"{sample.get('material', '')} · {sample.get('layer', '')}\n"
                f"{sample_summary(sample)}\n"
                f"{len(self.index.by_sample.get(sid, ()))} observation(s)"
            )
            if key.startswith("f::"):
                result = self.index.results[sid]
                text += (
                    "\nFormation: "
                    + formation_text(result)
                    + "\n"
                    + "  |  ".join(d + ": " + status_text(result, d) for d in STATES)
                )
        elif key.startswith("method::"):
            mk = key.split("::", 1)[1]
            method = self.index.methods.get(mk, "Unspecified")
            alias = method_abbreviation_for(self.index.p, method)
            text = (
                f"Method\n{method}"
                + (f" [{alias}]" if alias else "")
                + f"\n{len(self.index.by_method.get(mk, ()))} observation(s)"
            )
        elif key in self.index.groups:
            group = self.index.groups[key]
            text = (
                f"Study group · {study_name(group)}\n{group.get('title', '')}\n{len(members(group))} linked sample(s)"
            )
        elif key in STATE_NAMES:
            text = f"{key}\n{STATE_NAMES[key]}"
        elif key in C_NAMES:
            text = f"{key}\n{C_NAMES[key]}"
        if text and self._overlay:
            self._overlay_text.setTextWidth(min(480, self.WIDTH / 2))
            self._overlay_text.setHtml(pretty(text))
            self._overlay_text.adjustSize()
            rect = self._overlay_text.boundingRect()
            self._overlay.setRect(QRectF(0, 0, rect.width() + 14, rect.height() + 8))
            self._overlay_text.setPos(6, 3)
            pt = self.nodes[key].scenePos()
            width = rect.width() + 14
            x = pt.x() + 17 if pt.x() + width + 20 < self.WIDTH else pt.x() - width - 17
            self._overlay.setPos(max(0, min(x, self.WIDTH - rect.width() - 10)), max(0, pt.y() - rect.height() - 28))
            self._overlay.setVisible(True)
        elif self._overlay:
            self._overlay.setVisible(False)
