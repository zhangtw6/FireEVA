"""Observation browsing and comparison across studies."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from core.assessment import (
    describe_sample_conflict,
    formation_text,
    sample_assessment,
    specimen_assessment,
)
from ..config import STYLES
from core.project_model import observations_of, sample_summary
from ..ui_components import (
    OBS_HEADERS,
    make_table,
    observation_cells,
    observation_tips,
    resize_window,
    selected_id,
    set_table_row,
)
from core.utils import display_identifier, full_identifier, method_key, natural_id, pretty

from .study_group import GroupDialog
from .summaries import comparisons


class EvidenceBrowserDialog(QDialog):
    """Browse observations without exposing internal UIDs in visible tables."""

    def __init__(self, host, kind, identity=None):
        super().__init__(host)
        self.host = host
        self.kind = kind
        self.identity = identity
        resize_window(self, "evidence_browser")
        self.setWindowTitle(f"FireEVA — {kind.title()} observations")
        layout = QVBoxLayout(self)
        self.header = QLabel()
        self.header.setWordWrap(True)
        self.header.setStyleSheet(STYLES["evidence_header"])
        layout.addWidget(self.header)
        self.specimen_table = None
        if kind == "sample":
            self.tabs = QTabWidget()
            layout.addWidget(self.tabs, 1)
            evidence = QWidget()
            self.comparison = QTextEdit()
            self.comparison.setReadOnly(True)
            self.tabs.addTab(evidence, "Evidence")
            self.tabs.addTab(self.comparison, "Study comparison")
            layout = QVBoxLayout(evidence)
            layout.addWidget(QLabel("Specimens (double-click to open)"))
            self.specimen_table = make_table(["Specimen ID", "Preparation / description", "Observations"])
            self.specimen_table.setMaximumHeight(165)
            self.specimen_table.cellDoubleClicked.connect(lambda *_: self.open_specimen())
            layout.addWidget(self.specimen_table)
        layout.addWidget(QLabel("Observations"))
        self.table = make_table(OBS_HEADERS)
        layout.addWidget(self.table)
        self.table.cellDoubleClicked.connect(lambda *_: self.edit_record())
        row = QHBoxLayout()
        if kind == "sample":
            for label, callback in (("Add specimen", self.add_specimen), ("Add observation", self.add_observation)):
                button = QPushButton(label)
                button.clicked.connect(callback)
                row.addWidget(button)
        elif kind == "specimen":
            button = QPushButton("Add observation")
            button.clicked.connect(self.add_observation)
            row.addWidget(button)
        for label, callback in (("Edit observation", self.edit_record), ("Open study group", self.open_group)):
            button = QPushButton(label)
            button.clicked.connect(callback)
            row.addWidget(button)
        if kind in ("sample", "specimen"):
            button = QPushButton("Edit " + kind)
            button.clicked.connect(self.edit_object)
            row.addWidget(button)
        row.addStretch()
        close = QPushButton("Close")
        close.clicked.connect(self.accept)
        row.addWidget(close)
        layout.addLayout(row)
        self.reload()

    def relevant(self):
        project = self.host.p
        if self.kind == "sample":
            return observations_of(project, sample_id=self.identity)
        if self.kind == "specimen":
            return observations_of(project, specimen_id=self.identity)
        if self.kind == "method":
            return [o for o in project["observations"] if method_key(o.get("method")) == self.identity]
        return list(project["observations"])

    def reload(self):
        project = self.host.p
        groups = {g["id"]: g for g in project["groups"]}
        samples = {s["id"]: s for s in project["samples"]}
        specimens = {sp["id"]: sp for sp in project["specimens"]}
        observations = sorted(
            self.relevant(),
            key=lambda o: natural_id(
                display_identifier(groups[o["group_id"]])
                + "|"
                + display_identifier(samples[o["sample_id"]])
                + "|"
                + display_identifier(specimens[o["specimen_id"]])
            ),
        )
        if self.kind == "sample":
            selected_sample = samples[self.identity]
            linked = sorted(
                (sp for sp in project["specimens"] if sp["sample_id"] == self.identity),
                key=lambda sp: natural_id(display_identifier(sp)),
            )
            self.specimen_table.setRowCount(len(linked))
            for i, specimen in enumerate(linked):
                values = [
                    full_identifier(specimen),
                    specimen.get("description", ""),
                    str(len(observations_of(project, specimen_id=specimen["id"]))),
                ]
                set_table_row(self.specimen_table, i, values, specimen["id"])
            assessment = sample_assessment(project, self.identity)
            self.comparison.setHtml(comparisons(project, self.identity))
            header = (
                f"Sample: {display_identifier(selected_sample)}"
                f" | {sample_summary(selected_sample)}"
                f" | Material: {selected_sample.get('material', '')}"
                f" | {len(observations)} observations"
                f" | Formation: {formation_text(assessment)}"
            )
            if assessment["review_required"]:
                header += " | Review: " + describe_sample_conflict(assessment)
        elif self.kind == "specimen":
            specimen = specimens[self.identity]
            parent = samples[specimen["sample_id"]]
            assessment = specimen_assessment(project, self.identity)
            header = (
                f"Specimen: {display_identifier(specimen)}"
                f" | Sample: {display_identifier(parent)}"
                f" | {sample_summary(parent)}"
                f" | {len(observations)} observations"
            )
            if assessment["conflicts"]:
                header += " | Conflict: " + ", ".join(assessment["conflicts"])
        elif self.kind == "method":
            method = next((o.get("method", "Unspecified") for o in observations), "Unspecified")
            header = f"Method: {method} · {len(observations)} observations"
        else:
            header = f"All observations · {len(observations)} entries"
        self.header.setTextFormat(Qt.TextFormat.RichText)
        self.header.setText(pretty(header))
        self.table.setRowCount(len(observations))
        for i, observation in enumerate(observations):
            g = groups[observation["group_id"]]
            s = samples[observation["sample_id"]]
            sp = specimens[observation["specimen_id"]]
            set_table_row(self.table, i, observation_cells(observation, g, s, sp), observation["id"])
            observation_tips(self.table, i, observation, sp)

    def selected_record(self):
        return selected_id(self.table)

    def open_specimen(self):
        if self.specimen_table is None:
            return
        specimen_uid = selected_id(self.specimen_table)
        if specimen_uid:
            EvidenceBrowserDialog(self.host, "specimen", specimen_uid).exec()
            self.reload()

    def add_specimen(self):
        if self.kind == "sample":
            new_specimen = self.host.add_specimen(selected_sample=self.identity)
            self.reload()
            if new_specimen and self.specimen_table is not None:
                for row in range(self.specimen_table.rowCount()):
                    item = self.specimen_table.item(row, 0)
                    if item and item.data(Qt.ItemDataRole.UserRole) == new_specimen:
                        self.specimen_table.setCurrentCell(row, 0)
                        break

    def add_observation(self):
        if self.kind == "sample":
            self.host.add_observation(selected_sample=self.identity)
        elif self.kind == "specimen":
            self.host.add_observation(selected_specimen=self.identity)
        self.reload()

    def edit_record(self):
        record_uid = self.selected_record()
        if record_uid:
            self.host.edit_observation(record_uid)
            self.reload()

    def open_group(self):
        record_uid = self.selected_record()
        if not record_uid:
            return
        record = next((o for o in self.host.p["observations"] if o["id"] == record_uid), None)
        if record:
            GroupDialog(self.host, record["group_id"], 3).exec()
            self.reload()

    def edit_object(self):
        if self.kind == "sample":
            self.host.edit_sample(self.identity)
        elif self.kind == "specimen":
            self.host.edit_specimen(self.identity)
        self.reload()
