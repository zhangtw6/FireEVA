"""Tabbed data manager, filters and selection restoration."""

from __future__ import annotations

import re

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from core.assessment import formation_text, inclusion_reason, raw_label, sample_assessment
from ..config import STYLES
from core.definitions import STATES, WAIT
from core.project_model import sample_summary, sample_columns, members, observations_of
from ..ui_components import (
    OBS_HEADERS,
    EntityCombo,
    add_entity_option,
    field,
    make_table,
    observation_cells,
    observation_tips,
    resize_window,
    selected_id,
    set_table_row,
)
from core.utils import (
    display_identifier,
    entity_search,
    full_identifier,
    method_key,
    natural_id,
    search_text,
    study_name,
)

from .evidence_browser import EvidenceBrowserDialog
from .study_group import GroupDialog


class DataManagerDialog(QDialog):
    """Three-tab project editor sharing the same underlying FireEVA JSON lists.
    Tabs are deliberately ordered: Study Groups → Samples (with Specimens) →
    Observations.  All write operations go through MainWindow to retain the
    existing validation, view refresh, and inference logic.
    """

    def __init__(self, host, initial_tab=0):
        super().__init__(host)
        self.host = host
        self.setWindowTitle("FireEVA — Data Manager")
        resize_window(self, "data_manager")
        outer = QVBoxLayout(self)
        self.tabs = QTabWidget()
        outer.addWidget(self.tabs, 1)
        self.build_groups_tab()
        self.build_samples_tab()
        self.build_observations_tab()
        close = QPushButton("Close")
        close.clicked.connect(self.accept)
        outer.addWidget(close, alignment=Qt.AlignmentFlag.AlignRight)
        self.reload_all()
        self.tabs.setCurrentIndex(max(0, min(2, int(initial_tab))))

    @staticmethod
    def toolbar(layout, actions):
        row = QHBoxLayout()
        for label, callback in actions:
            button = QPushButton(label)
            button.clicked.connect(callback)
            row.addWidget(button)
        row.addStretch()
        layout.addLayout(row)

    @staticmethod
    def put_rows(table, rows, restore_id=None, row_ids=None):
        """Replace table rows; hidden UIDs preserve selection without appearing in cells."""
        table.blockSignals(True)
        table.setRowCount(len(rows))
        row_ids = list(row_ids or [None] * len(rows))
        target = -1
        for i, cells in enumerate(rows):
            uid = row_ids[i] if i < len(row_ids) else None
            set_table_row(table, i, cells, uid)
            if uid and uid == restore_id:
                target = i
            elif not uid and str(cells[0]) == restore_id:
                target = i
        if target < 0 and rows:
            target = 0
        if target >= 0:
            table.setCurrentCell(target, 0)
        table.blockSignals(False)

    @staticmethod
    def selected(table):
        return selected_id(table)

    def build_groups_tab(self):
        page = QWidget()
        lay = QVBoxLayout(page)
        self.group_search = field(placeholder="Search studies, authors, years or methods…")
        lay.addWidget(self.group_search)
        self.group_table = make_table(["Citation", "Study title", "Samples", "Observations", "Methods"])
        lay.addWidget(self.group_table, 1)
        self.group_table.cellDoubleClicked.connect(lambda *_: self.open_group())
        self.toolbar(
            lay,
            [
                ("Add study group", self.add_group),
                ("Open / edit", self.open_group),
                ("Delete group", self.delete_group),
            ],
        )
        self.group_search.textChanged.connect(self.reload_groups)
        self.tabs.addTab(page, "Study Groups")

    def build_samples_tab(self):
        page = QWidget()
        lay = QVBoxLayout(page)
        self.sample_search = field(placeholder="Search samples, specimens, materials or provenience…")
        lay.addWidget(self.sample_search)
        self.sample_table = make_table(
            ["Sample ID", "Type", "Count", "Material", "Provenience", "Specimens", "Observations", "Assessment"]
        )
        lay.addWidget(self.sample_table, 3)
        self.sample_table.cellDoubleClicked.connect(lambda *_: self.open_sample())
        self.sample_table.itemSelectionChanged.connect(self.reload_specimens)
        self.toolbar(
            lay,
            [
                ("Add sample", self.add_sample),
                ("Open sample details", self.open_sample),
                ("Edit sample information", self.edit_sample),
            ],
        )
        self.selected_sample_label = QLabel("Specimens")
        self.selected_sample_label.setWordWrap(True)
        self.selected_sample_label.setStyleSheet(STYLES["sample_label"])
        lay.addWidget(self.selected_sample_label)
        self.specimen_table = make_table(
            ["Specimen ID", "Preparation / description", "Subsample location", "Observations"]
        )
        lay.addWidget(self.specimen_table, 2)
        self.specimen_table.cellDoubleClicked.connect(lambda *_: self.open_specimen())
        self.toolbar(
            lay,
            [
                ("Add specimen", self.add_specimen),
                ("Open / edit specimen", self.open_specimen),
                ("Add observation to sample", self.add_sample_observation),
            ],
        )
        self.sample_search.textChanged.connect(self.reload_samples)
        self.tabs.addTab(page, "Samples")

    def build_observations_tab(self):
        page = QWidget()
        lay = QVBoxLayout(page)
        filters = QHBoxLayout()
        self.obs_search = field(placeholder="Search records, methods, results or states…")
        filters.addWidget(self.obs_search, 1)
        self.obs_group_filter = EntityCombo()
        self.obs_group_filter.setMinimumWidth(245)
        self.obs_group_filter.add_choice("All study groups", None)
        filters.addWidget(self.obs_group_filter)
        lay.addLayout(filters)
        self.obs_table = make_table(OBS_HEADERS)
        lay.addWidget(self.obs_table, 1)
        self.obs_table.cellDoubleClicked.connect(lambda *_: self.edit_observation())
        self.toolbar(
            lay,
            [
                ("Add observation", self.add_observation),
                ("Edit observation", self.edit_observation),
                ("Delete observation", self.delete_observation),
            ],
        )
        self.obs_search.textChanged.connect(self.reload_observations)
        self.obs_group_filter.currentIndexChanged.connect(self.reload_observations)
        self.tabs.addTab(page, "Observations")

    def reload_all(self):
        self.reload_groups()
        self.reload_samples()
        self.reload_observation_groups()
        self.reload_observations()

    def tab_count(self, n, rows):
        title, key = [("Study Groups", "groups"), ("Samples", "samples"), ("Observations", "observations")][n]
        total = len(self.host.p[key])
        count = str(total) if total == len(rows) else f"{len(rows)} of {total}"
        self.tabs.setTabText(n, f"{title} ({count})")

    def reload_groups(self, *_):
        q = self.group_search.text().strip().casefold()
        rows = []
        row_ids = []
        for group in self.host.view.index.groups.values():
            idx = self.host.view.index
            rows_in_group = idx.by_group.get(group["id"], set())
            methods = {method_key(idx.records[r].get("method")) for r in rows_in_group}
            vals = [study_name(group), group.get("title", ""), len(members(group)), len(rows_in_group), len(methods)]
            if not q or q in search_text(entity_search(group), *methods, *vals):
                rows.append(vals)
                row_ids.append(group["id"])
        self.put_rows(self.group_table, rows, self.selected(self.group_table), row_ids)
        self.tab_count(0, rows)

    def reload_samples(self, *_):
        q = self.sample_search.text().strip().casefold()
        rows = []
        row_ids = []
        for sample in self.host.p["samples"]:
            sid = sample["id"]
            assessment = sample_assessment(self.host.p, sid)
            n_spec = sum(sp["sample_id"] == sid for sp in self.host.p["specimens"])
            status = formation_text(assessment)
            if assessment["pending"]:
                status += " · " + WAIT
            if not sample.get("included_in_context", True):
                status = "Outside context · " + status
            location = " · ".join(
                dict.fromkeys(
                    filter(
                        None,
                        (
                            sample.get(k)
                            for k in (
                                "layer",
                                "sublayer",
                                "excavation_unit",
                                "position",
                                "depth_elevation",
                                "feature_id",
                            )
                        ),
                    )
                )
            )
            vals = [
                full_identifier(sample),
                *sample_columns(sample),
                sample.get("material", ""),
                location,
                n_spec,
                assessment["record_count"],
                status,
            ]
            if not q or q in search_text(
                entity_search(sample),
                *vals,
                *(entity_search(sp) for sp in self.host.p["specimens"] if sp["sample_id"] == sid),
            ):
                rows.append(vals)
                row_ids.append(sid)
        self.put_rows(self.sample_table, rows, self.selected(self.sample_table), row_ids)
        samples = {s["id"]: s for s in self.host.p["samples"]}
        for i, sid in enumerate(row_ids):
            self.sample_table.item(i, 2).setToolTip(sample_summary(samples[sid]))
        self.tab_count(1, rows)
        self.reload_specimens()

    def reload_specimens(self, *_):
        sid = self.selected(self.sample_table)
        if not sid:
            self.selected_sample_label.setText("Specimens — select a Sample above")
            self.put_rows(self.specimen_table, [])
            return
        parent = next(sample for sample in self.host.p["samples"] if sample["id"] == sid)
        self.selected_sample_label.setText(f"Specimens of {display_identifier(parent)}")
        rows = []
        row_ids = []
        for specimen in self.host.p["specimens"]:
            if specimen["sample_id"] != sid:
                continue
            rows.append(
                [
                    full_identifier(specimen),
                    specimen.get("description", ""),
                    specimen.get("position", ""),
                    len(observations_of(self.host.p, specimen_id=specimen["id"])),
                ]
            )
            row_ids.append(specimen["id"])
        rows_with_ids = sorted(zip(rows, row_ids), key=lambda pair: natural_id(pair[0][0]))
        rows = [pair[0] for pair in rows_with_ids]
        row_ids = [pair[1] for pair in rows_with_ids]
        self.put_rows(self.specimen_table, rows, self.selected(self.specimen_table), row_ids)

    def reload_observation_groups(self):
        previous = self.obs_group_filter.currentData()
        self.obs_group_filter.blockSignals(True)
        self.obs_group_filter.clear()
        self.obs_group_filter.add_choice("All study groups", None)
        for g in self.host.view.index.groups.values():
            add_entity_option(self.obs_group_filter, g, "group")
        index = self.obs_group_filter.findData(previous)
        self.obs_group_filter.setCurrentIndex(index if index >= 0 else 0)
        self.obs_group_filter.blockSignals(False)
        self.obs_group_filter.update_tip()

    def reload_observations(self, *_):
        q = self.obs_search.text().strip().casefold()
        groups_by_id = {g["id"]: g for g in self.host.p["groups"]}
        samples_by_id = {row["id"]: row for row in self.host.p["samples"]}
        specs_by_id = {row["id"]: row for row in self.host.p["specimens"]}
        gid = self.obs_group_filter.currentData()
        rows = []
        row_ids = []
        for observation in self.host.p["observations"]:
            if gid and observation["group_id"] != gid:
                continue
            if re.fullmatch("o[0-9]{3,}", q) and q != observation["key"].casefold():
                continue
            group = groups_by_id[observation["group_id"]]
            sample = samples_by_id[observation["sample_id"]]
            specimen = specs_by_id[observation["specimen_id"]]
            vals = observation_cells(observation, group, sample, specimen)
            if not q or q in search_text(
                *vals,
                *(raw_label(observation, d) for d in STATES),
                entity_search(group),
                entity_search(sample),
                entity_search(specimen),
                entity_search(observation),
                inclusion_reason(sample, observation),
            ):
                rows.append(vals)
                row_ids.append(observation["id"])
        self.put_rows(self.obs_table, rows, self.selected(self.obs_table), row_ids)
        self.tab_count(2, rows)
        for i, rid in enumerate(row_ids):
            o = self.host.view.index.records[rid]
            observation_tips(self.obs_table, i, o, specs_by_id[o["specimen_id"]])

    def open_group(self):
        gid = self.selected(self.group_table)
        if gid:
            GroupDialog(self.host, gid).exec()
            self.reload_all()

    def add_group(self):
        self.host.add_group()
        self.reload_all()

    def delete_group(self):
        gid = self.selected(self.group_table)
        if gid:
            self.host.delete_group(gid)
            self.reload_all()

    def open_sample(self):
        sid = self.selected(self.sample_table)
        if sid:
            EvidenceBrowserDialog(self.host, "sample", sid).exec()
            self.reload_all()

    def add_sample(self):
        sid = self.host.add_sample()
        self.reload_all()
        if sid:
            self.select_sample(sid)

    def select_sample(self, sid):
        for i in range(self.sample_table.rowCount()):
            if self.sample_table.item(i, 0).data(Qt.ItemDataRole.UserRole) == sid:
                self.sample_table.setCurrentCell(i, 0)
                break

    def edit_sample(self):
        sid = self.selected(self.sample_table)
        if sid:
            self.host.edit_sample(sid)
            self.reload_all()

    def add_specimen(self):
        sid = self.selected(self.sample_table)
        if not sid:
            QMessageBox.information(self, "Select Sample", "Select a parent Sample first.")
            return
        self.host.add_specimen(selected_sample=sid)
        self.reload_all()

    def open_specimen(self):
        spid = self.selected(self.specimen_table)
        if spid:
            EvidenceBrowserDialog(self.host, "specimen", spid).exec()
            self.reload_all()

    def add_sample_observation(self):
        sid = self.selected(self.sample_table)
        if not sid:
            QMessageBox.information(self, "Select Sample", "Select a Sample first.")
            return
        # Never take the selected row in the child Specimens table as an
        # implicit fixed assignment.  Choose any of this Sample's Specimens.
        self.host.add_observation(selected_sample=sid)
        self.reload_all()

    def add_observation(self):
        self.host.add_observation()
        self.reload_all()

    def edit_observation(self):
        rid = self.selected(self.obs_table)
        if rid:
            self.host.edit_observation(rid)
            self.reload_all()

    def delete_observation(self):
        rid = self.selected(self.obs_table)
        if self.host.delete_record(rid):
            self.reload_all()
