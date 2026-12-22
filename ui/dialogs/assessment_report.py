"""Context assessment, diagnostic messages and links back to the graph."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTabBar,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from ..config import SEVERITY_COLORS, STYLES
from core.definitions import C_CODES, C_NAMES
from core.project_model import observations_of
from ..ui_components import make_table, resize_window, selected_id, set_table_row
from core.utils import display_identifier, esc, format_code, pretty, study_name, tooltip
from core.validation import project_diagnostics

from .summaries import html_table


class AssessmentReport(QDialog):
    """Explain the same assessments drawn in either view. No project edits."""

    def __init__(self, host, select=""):
        super().__init__(host)
        self.host = host
        self.idx = host.view.index
        self.ctx = self.idx.ctx
        self.setWindowTitle("FireEVA · Assessment and diagnostics")
        resize_window(self, "assessment_report")
        layout = QVBoxLayout(self)
        self.tabs = QTabWidget()
        layout.addWidget(self.tabs)
        self.summary = QTextEdit()
        self.summary.setReadOnly(True)
        self.tabs.addTab(self.summary, "Summary")
        ctx = self.ctx
        counts = list(ctx["stats"].items())
        coverage = " · ".join(format_code(k) + (" documented" if ok else " open") for k, ok in ctx["scope"].items())
        coverage += "<br><b>Assessment completeness</b> · " + (
            "Complete"
            if ctx["complete"]
            else (str(len(ctx["gaps"])) + " sample(s) with gaps" if ctx["gaps"] else "No eligible samples")
        )
        if ctx["event_issues"]:
            coverage += "<br>Review shared event assignments in Diagnostics."
        self.summary.setHtml(
            "<h2>Context assessment</h2>"
            + html_table(
                ["Hypothesis", "Status", "Basis"], [(m, ctx["status"][m], ctx["reasons"][m]) for m in C_CODES]
            )
            + "<p><b>Coverage</b> · "
            + coverage
            + "</p><p>Included observations meet both inclusion flags. "
            "Assessment counts refer to samples with included records. Informative samples narrow F without conflicts. "
            "Only these samples constrain the context.</p>"
            + html_table(
                ["Measure", "Count", "Measure", "Count"],
                [list(a) + list(b) for a, b in zip(counts[::2], counts[1::2] + [("", "")])],
            )
        )
        self.tables = {}
        for m in C_CODES:
            page = QWidget()
            box = QVBoxLayout(page)
            tab = self.tabs.addTab(page, "")
            tablabel = QLabel(format_code(m) + " · " + ctx["status"][m])
            tablabel.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            tablabel.setStyleSheet(STYLES["tab_label"])
            self.tabs.tabBar().setTabButton(tab, QTabBar.ButtonPosition.LeftSide, tablabel)
            self.tabs.setTabToolTip(tab, tooltip(m + " · " + ctx["status"][m]))
            tablabel.setAccessibleName(m + " " + ctx["status"][m])
            title = QLabel("<b>" + esc(C_NAMES[m]) + "</b><br>" + pretty(ctx["reasons"][m]))
            title.setWordWrap(True)
            box.addWidget(title)
            note = host.p["metadata"].get("c_support_notes", {}).get(m, "")
            if note:
                text = QTextEdit()
                text.setHtml(pretty("Researcher notes · " + note))
                text.setReadOnly(True)
                text.setMaximumHeight(88)
                box.addWidget(text)
            table = make_table(["Sample", "Joint F", "Study", "Method", "Observation"])
            self.tables[m] = table
            for j, width in enumerate([175, 150, 155, 160]):
                table.setColumnWidth(j, width)
            box.addWidget(table)
            for sid in ctx["relevant"][m]:
                for o in observations_of(host.p, sample_id=sid):
                    if not self.idx.record_states[o["id"]]:
                        continue
                    i = table.rowCount()
                    table.insertRow(i)
                    vals = [
                        display_identifier(self.idx.samples[sid]),
                        ", ".join(ctx["joint"][sid]),
                        study_name(self.idx.groups[o["group_id"]]),
                        o.get("method", ""),
                        o.get("result", ""),
                    ]
                    set_table_row(table, i, vals, o["id"])
                    for j, v in enumerate(vals):
                        table.item(i, j).setToolTip(tooltip(v))
            table.cellDoubleClicked.connect(lambda *_, t=table: self.highlight(t, "observation::"))
            actions = QHBoxLayout()
            for title, mode in [("Highlight observation", "observation::"), ("Highlight sample", "sample::")]:
                button = QPushButton(title)
                button.clicked.connect(lambda checked=False, t=table, k=mode: self.highlight(t, k))
                actions.addWidget(button)
            box.addLayout(actions)
            if table.rowCount():
                table.selectRow(0)
            box.addWidget(
                QLabel(
                    "Rows show component evidence for relevant samples. Compatibility alone does not establish a hypothesis."
                )
            )
        issues = project_diagnostics(host.p)
        self.issues = make_table(["Severity", "Object", "Finding"])
        self.issues.setColumnWidth(0, 110)
        self.issues.setColumnWidth(1, 330)
        self.issues.setRowCount(len(issues))
        self.tabs.addTab(self.issues, f"Diagnostics ({len(issues)})")
        for i, (severity, name, detail, key) in enumerate(issues):
            set_table_row(self.issues, i, [severity, name, detail], key)
            for j, v in enumerate((severity, name, detail)):
                self.issues.item(i, j).setToolTip(tooltip(v))
            self.issues.item(i, 0).setForeground(QColor(SEVERITY_COLORS[severity]))
        self.issues.resizeRowsToContents()
        self.issues.cellDoubleClicked.connect(self.issue_focus)
        if select in C_CODES:
            self.tabs.setCurrentIndex(C_CODES.index(select) + 1)
        elif select == "issues":
            self.tabs.setCurrentWidget(self.issues)
        close = QPushButton("Close")
        close.clicked.connect(self.accept)
        layout.addWidget(close, alignment=Qt.AlignmentFlag.AlignRight)

    def highlight(self, table, mode):
        rid = selected_id(table)
        if not rid:
            return
        self.pin(mode + (self.idx.records[rid]["sample_id"] if mode == "sample::" else rid))

    def issue_focus(self, row, col):
        key = self.issues.item(row, 0).data(Qt.ItemDataRole.UserRole)
        if key:
            self.pin(key)

    def pin(self, key):
        view = self.host.view
        if key not in view.nodes and key.startswith(("observation::", "specimen::", "method::")):
            self.host.set_view(0)
        if key in view.nodes:
            view.pinned = key
            view.hovered = None
            view.apply_focus()
            self.accept()
