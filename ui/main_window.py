"""Application shell, project lifecycle, command routing and dialog coordination."""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QButtonGroup,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .config import (
    ACTION_HEIGHT,
    APP_VERSION,
    SIDEBAR_CONTAINER_WIDTH,
    SIDEBAR_WIDTH,
    STATUS_MESSAGE_MS,
    STYLES,
)
from .diagram import DiagramView
from .dialogs.assessment_report import AssessmentReport
from .dialogs.data_manager import DataManagerDialog
from .dialogs.definitions_dialog import DefinitionsDialog
from .dialogs.evidence_browser import EvidenceBrowserDialog
from .dialogs.node_ordering import NodeOrderingDialog
from .dialogs.observation import ObservationDialog
from .dialogs.project_settings import ProjectDialog
from .dialogs.sample import SampleDialog
from .dialogs.specimen import SpecimenDialog
from .dialogs.study_group import GroupDialog
from core.export import export_csv, export_svg
from core.project_io import read_project, write_project
from core.project_model import (
    create_group,
    empty_project,
    observation_change,
    observations_of,
    register_sample,
    register_specimen,
    remove_group,
    remove_observations,
    update_sample,
)
from .ui_components import AutoFitTitle, allow_removal, resize_window
from core.utils import display_identifier, full_identifier, record_name, tooltip
from core.validation import validate_project


class MainWindow(QMainWindow):
    def __init__(self, filepath=None):
        super().__init__()
        self.p = read_project(filepath) if filepath else empty_project()
        self.path = filepath
        self.saved = deepcopy(self.p)
        self.started = bool(filepath)
        self.setWindowTitle(f"FireEVA {APP_VERSION} — Fire Evidence Visualization and Assessment")
        resize_window(self, "main_window")
        self.build_ui()
        self.refresh()

    def build_ui(self):
        center = QWidget(self)
        self.setCentralWidget(center)
        root = QVBoxLayout(center)
        root.setContentsMargins(10, 8, 10, 8)
        root.setSpacing(6)
        body = QHBoxLayout()
        body.setSpacing(9)
        rail = QWidget()
        rail.setFixedWidth(SIDEBAR_WIDTH)
        rail.setStyleSheet(STYLES["rail"])
        panel = QVBoxLayout(rail)
        panel.setContentsMargins(9, 9, 9, 9)
        panel.setSpacing(6)

        def heading(title):
            lab = QLabel(title.upper())
            lab.setStyleSheet(STYLES["rail_heading"])
            panel.addWidget(lab)

        self.actions = {}

        def action(title, func):
            button = QPushButton(title)
            self.actions[title] = button
            button.setMinimumHeight(ACTION_HEIGHT)
            button.setStyleSheet(STYLES["rail_button"])
            button.clicked.connect(func)
            panel.addWidget(button)

        heading("Project")
        action("New project", self.new_project)
        action("Open project", self.open_project)
        action("Save project", self.save_project)
        action("Context settings", self.project_settings)
        heading("Data")
        action("Data Manager", self.data_manager)
        action("Add observation", self.add_observation)
        heading("View / Export")
        action("Assessment", lambda: AssessmentReport(self).exec())
        action("Diagnostics", lambda: AssessmentReport(self, "issues").exec())
        action("Node ordering", self.node_ordering)
        action("Definitions", self.definitions)
        action("Export SVG", self.export_svg)
        action("Export CSV", self.export_csv)
        zoom = QHBoxLayout()
        self.zoom_buttons = []
        for label, fun in (
            ("−", lambda: self.view.zoom_out()),
            ("+", lambda: self.view.zoom_in()),
            ("Fit", lambda: self.view.fit_content()),
        ):
            btn = QPushButton(label)
            btn.setMinimumHeight(30)
            btn.setStyleSheet("color:#000000;")
            btn.clicked.connect(fun)
            self.zoom_buttons.append(btn)
            zoom.addWidget(btn)
        panel.addLayout(zoom)
        panel.addStretch()
        # action("Help", self.show_help)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFixedWidth(SIDEBAR_CONTAINER_WIDTH)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setWidget(rail)
        body.addWidget(scroll)
        right = QWidget()
        right_lay = QVBoxLayout(right)
        right_lay.setContentsMargins(0, 0, 0, 0)
        right_lay.setSpacing(3)
        self.stack = QStackedWidget()
        right_lay.addWidget(self.stack, 1)
        self.start_page = QWidget()
        self.start_page.setStyleSheet(STYLES["start_page"])
        launch = QVBoxLayout(self.start_page)
        launch.setSpacing(11)
        launch.addStretch(4)
        self.brand = AutoFitTitle()
        self.brand.maximum_font_size = 40
        self.brand.setFixedHeight(65)
        self.brand.setSizePolicy(
            QSizePolicy.Policy.Ignored,
            QSizePolicy.Policy.Fixed
        )
        self.brand.setStyleSheet("color:#000000;")
        self.brand.set_heading("FireEVA")
        # self.brand.setStyleSheet(STYLES["brand"])
        # self.brand.setTextFormat(Qt.TextFormat.PlainText)
        # self.brand.setWordWrap(True)
        # self.brand.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.tagline = QLabel("Fire Evidence Visualization and Assessment")
        self.tagline.setStyleSheet(STYLES["tagline"])
        self.begin = QLabel("Start a project")
        self.begin.setStyleSheet(STYLES["start_heading"])
        self.prompt = QLabel()
        self.prompt.setStyleSheet(STYLES["start_prompt"])
        for widget in (self.brand, self.tagline, self.begin, self.prompt):
            if widget == self.begin:
                launch.addSpacing(27)
            if widget == self.brand:
                launch.addWidget(widget)
            else:
                launch.addWidget(
                    widget,
                    alignment = Qt.AlignmentFlag.AlignCenter
                )
        launch.addWidget(widget, alignment=Qt.AlignmentFlag.AlignCenter)
        start = QHBoxLayout()
        start.addStretch()
        self.launch_buttons = []
        for i, (label, call) in enumerate(
            [
                ("New project", self.new_project),
                ("Open project", self.open_project),
                ("Add study group", self.add_group),
            ]
        ):
            btn = QPushButton(label)
            btn.clicked.connect(lambda checked=False, f=call: f())
            btn.setStyleSheet(STYLES["start_secondary" if i == 1 else "start_primary"])
            start.addWidget(btn)
            self.launch_buttons.append(btn)
        start.addStretch()
        launch.addSpacing(8)
        launch.addLayout(start)
        launch.addStretch(5)
        self.stack.addWidget(self.start_page)
        self.chart_page = QWidget()
        self.chart_page.setStyleSheet(STYLES["chart_page"])
        chart = QVBoxLayout(self.chart_page)
        chart.setContentsMargins(0, 0, 0, 0)
        chart.setSpacing(0)
        bar = QHBoxLayout()
        bar.setContentsMargins(10, 3, 10, 4)
        self.project_title = AutoFitTitle()
        self.project_title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        bar.addWidget(self.project_title, 1)
        # This strip is a sibling of the graphics view and never enters the SVG scene.
        self.mode = QButtonGroup(self)
        self.mode.setExclusive(True)
        segment = QHBoxLayout()
        segment.setSpacing(0)
        for index, name in [(1, "Overview"), (0, "Detailed view")]:
            button = QPushButton(name)
            button.setCheckable(True)
            button.setMinimumHeight(32)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            side = "left" if index else "right"
            button.setStyleSheet(STYLES["view_button"].replace("SIDE", side))
            self.mode.addButton(button, index)
            segment.addWidget(button)
        self.mode.button(1).setChecked(True)
        self.mode.idClicked.connect(self.set_view)
        bar.addLayout(segment)
        chart.addLayout(bar)
        self.view = DiagramView()
        chart.addWidget(self.view, 1)
        self.stack.addWidget(self.chart_page)
        body.addWidget(right, 1)
        root.addLayout(body, 1)

    def project_heading(self):
        m = self.p["metadata"]
        return "  |  ".join(m[k] for k in ("title", "site", "context") if m.get(k)) or "Untitled project"

    def set_view(self, index):
        self.mode.button(index).setChecked(True)
        if self.view.overview != bool(index):
            self.refresh()

    def refresh(self):
        text = self.project_heading()
        self.project_title.set_heading(text)
        self.project_title.setToolTip(tooltip(str(self.path or text)))
        self.view.overview = self.mode.checkedId() == 1
        has_data = bool(self.p["groups"] or self.p["samples"])
        self.stack.setCurrentWidget(self.chart_page if has_data else self.start_page)
        if not has_data:
            started = bool(self.started or self.path or self.p != empty_project())
            self.brand.set_heading(text if started else "FireEVA")
            self.tagline.setVisible(not started)
            self.begin.setVisible(not started)
            self.prompt.setText(
                "Add a study group to begin organizing fire evidence."
                if started
                else "Create a new project or open an existing FireEVA project."
            )
            for i, button in enumerate(self.launch_buttons):
                button.setVisible((i == 2) == started)
        for key in ("Export SVG", "Export CSV", "Assessment", "Diagnostics", "Node ordering"):
            self.actions[key].setEnabled(has_data)
        self.actions["Add observation"].setEnabled(bool(self.p["groups"] and self.p["specimens"]))
        for button in self.zoom_buttons:
            button.setEnabled(has_data)
        self.view.render_project(
            self.p,
            self.group_double,
            self.state_double,
            self.c_double,
            self.observation_double,
            self.sample_double,
            self.specimen_double,
            self.method_double,
            self.f_double,
        )

    # def show_help(self):
    #     QMessageBox.information(
    #         self,
    #         "FireEVA — Help",
    #         "Switch views at the top right. Overview shows four columns. Detailed view adds specimens, methods, observations and states.\n"
    #         "Double-click F for Study comparison. Double-click C to see the evidence and highlight its sources.\n"
    #         "Diagnostics flags data issues. Double-click linked findings to locate the record.\n"
    #         "Only informative samples constrain C. Both inclusion flags must be enabled.\n"
    #         "Published interpretations, reuse and reinterpretation do not assign states. "
    #         "Negative findings need explicit assessment. Missing evidence cannot constrain an assessment.\n"
    #         "Use a common Feature ID for related locations. Only link an existing sample when its identity is known.\n\n"
    #         "Eight columns: Study Groups → Samples → Specimens → Methods → "
    #         "Observations → Formation Dimensions → Sample-level Formation Components → Context-level Formation Hypotheses.\n\n"
    #         "Hover a node: preview evidence paths.\nSingle click: lock/unlock highlighting.\n"
    #         "Double click: open details or edit.\nWheel: zoom. Drag empty canvas: pan.\n"
    #         "Data Manager has three tabs: Study Groups, Samples (including Specimens), and Observations.\n"
    #         "Use Add observation to record a result. A single specimen is selected automatically.\n"
    #         "The Observation form lets you select an existing Method or type a new one; abbreviations remain optional.\n"
    #         "Groups, Samples, Sample-level Formation Components and Methods use unlabeled circles; hover or click to view details. Group short citations appear to the left of Group circles.\n"
    #         "The diagram arranges Groups, Samples, Specimens and Observations in adaptive multi-column grids.\n"
    #         "The top project | site | context header stays fixed and one-line.\n"
    #         "Column headings move with the diagram and are not clickable.\n"
    #         "Dark gray = association; colored solid = determinate assessment; "
    #         "colored dashed = restricted unresolved assessment.\n"
    #         "Red Sample, Specimen and Sample formation nodes mark samples requiring review.\n"
    #         "Only informative, included samples without review flags link sample-level formation components to the hub.\n"
    #         "Conflicting observations on one specimen are distinguished from "
    #         "differences between separate specimens.\n"
    #         "Use Save project to keep the editable file. Export SVG or CSV for sharing.",
    #     )

    def group_double(self, code):
        if code in {g["id"] for g in self.p["groups"]}:
            GroupDialog(self, code).exec()

    def sample_double(self, code):
        sid = code.split("::", 1)[1]
        self.show_sample(sid)

    def show_sample(self, sid, compare=False):
        dlg = EvidenceBrowserDialog(self, "sample", sid)
        if compare or self.view.index.results[sid]["review_required"]:
            dlg.tabs.setCurrentIndex(1)
        dlg.exec()

    def specimen_double(self, code):
        spid = code.split("::", 1)[1]
        sid = self.view.index.specimens[spid]["sample_id"]
        if self.view.index.results[sid]["review_required"]:
            self.show_sample(sid, True)
        else:
            EvidenceBrowserDialog(self, "specimen", spid).exec()

    def observation_double(self, code):
        rid = code.split("::", 1)[1]
        self.edit_observation(rid)

    def method_double(self, code):
        mk = code.split("::", 1)[1]
        EvidenceBrowserDialog(self, "method", mk).exec()

    def f_double(self, code):
        sid = code.split("::", 1)[1]
        self.show_sample(sid, True)

    def state_double(self, code):
        DefinitionsDialog(self).exec()

    def c_double(self, code):
        AssessmentReport(self, code).exec()

    def may_discard(self):
        if self.p == self.saved:
            return True
        choice = QMessageBox.StandardButton
        answer = QMessageBox.question(
            self,
            "Unsaved edits",
            "Save your edits before continuing?",
            choice.Save | choice.Discard | choice.Cancel,
            choice.Save,
        )
        if answer == choice.Save:
            return bool(self.save_project())
        return answer == choice.Discard

    def closeEvent(self, event):
        if self.may_discard():
            event.accept()
        else:
            event.ignore()

    def new_project(self):
        dlg = ProjectDialog(self, empty_project()["metadata"])
        dlg.setWindowTitle("New project")
        if dlg.exec() != QDialog.DialogCode.Accepted or not self.may_discard():
            return
        self.p = empty_project()
        self.path = None
        self.saved = deepcopy(self.p)
        self.started = True
        self.mode.button(1).setChecked(True)
        self.p["metadata"].update(dlg.value())
        self.view.clear_pin()
        self.refresh()

    def open_project(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Open FireEVA JSON", "", "FireEVA JSON (*.FireEVA.json *.json);;All files (*)"
        )
        if not path:
            return
        try:
            p = read_project(path)
        except Exception as exc:
            QMessageBox.critical(self, "Open failed", str(exc))
            return
        if not self.may_discard():
            return
        try:
            self.p = read_project(path) if self.path and Path(path) == Path(self.path) else p
        except Exception as exc:
            QMessageBox.critical(self, "Open failed", str(exc))
            return
        self.saved = deepcopy(self.p)
        self.path = path
        self.started = True
        self.mode.button(1).setChecked(True)
        self.view.clear_pin()
        self.refresh()
        self.statusBar().showMessage("Project opened", STATUS_MESSAGE_MS)

    def save_project(self):
        target = Path(self.path) if self.path else Path("FireEVA_project.FireEVA.json")
        path, _ = QFileDialog.getSaveFileName(
            self, "Save FireEVA project", str(target), "FireEVA JSON (*.FireEVA.json);;JSON (*.json)"
        )
        if not path:
            return
        if not path.lower().endswith(".json"):
            path += ".FireEVA.json"
        try:
            write_project(self.p, path)
        except Exception as exc:
            QMessageBox.critical(self, "Save failed", str(exc))
            return
        self.path = path
        self.project_title.setToolTip(tooltip(str(path)))
        self.statusBar().showMessage("Project saved", STATUS_MESSAGE_MS)
        self.saved = deepcopy(self.p)
        return True

    def project_settings(self):
        dlg = ProjectDialog(self, self.p["metadata"])
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.started = True
            self.p["metadata"].update(dlg.value())
            self.refresh()

    def add_group(self):
        group = create_group(self.p)
        gid = group["id"]
        self.refresh()
        GroupDialog(self, gid).exec()
        if not full_identifier(group):
            remove_group(self.p, gid)
            self.refresh()
            return None
        return gid

    def delete_group(self, gid):
        group = next((item for item in self.p["groups"] if item["id"] == gid), None)
        label = display_identifier(group) if group else "selected study group"
        if (
            QMessageBox.question(
                self,
                "Delete study group",
                f"Delete {label} and its observations? Shared samples and specimens are retained.",
            )
            != QMessageBox.StandardButton.Yes
        ):
            return
        removing = {o["id"] for o in observations_of(self.p, group_id=gid)}
        if not allow_removal(self, self.p, removing):
            return
        remove_group(self.p, gid)
        self.refresh()

    def add_sample(self, gid=None):
        gid = gid if isinstance(gid, str) else None
        dlg = SampleDialog(self, site=self.p["metadata"].get("site", ""))
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return None
        sample = dlg.value()
        if any(row["id"] == sample["id"] for row in self.p["samples"]):
            QMessageBox.warning(self, "Duplicate UID", "The generated Sample UID already exists. Please retry.")
            return None
        register_sample(self.p, sample, gid)
        self.refresh()
        return sample["id"]

    def edit_sample(self, sid):
        row = next(s for s in self.p["samples"] if s["id"] == sid)

        dlg = SampleDialog(self, row)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            update_sample(self.p, sid, dlg.value())
            self.refresh()

    def add_specimen(self, gid=None, selected_sample=None):
        if not self.p["samples"]:
            QMessageBox.information(self, "No samples", "Create a sample first.")
            return
        selected = selected_sample
        if isinstance(gid, str):
            members = next(g["sample_ids"] for g in self.p["groups"] if g["id"] == gid)
            if not members:
                QMessageBox.information(self, "No linked samples", "Link a sample first.")
                return
            if selected is None:
                selected = members[0]
            elif selected not in members:
                sample = next(s for s in self.p["samples"] if s["id"] == selected)
                group = next(g for g in self.p["groups"] if g["id"] == gid)
                QMessageBox.warning(
                    self,
                    "Sample not linked",
                    f"{display_identifier(sample)} is not linked to {display_identifier(group)}.",
                )
                return
        dlg = SpecimenDialog(self, self.p, selected_sample=selected, lock_sample=bool(selected_sample))
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        sp = dlg.value()
        if any(row["id"] == sp["id"] for row in self.p["specimens"]):
            QMessageBox.warning(self, "Duplicate UID", "The generated Specimen UID already exists. Please retry.")
            return
        if isinstance(gid, str) and sp["sample_id"] not in members:
            parent = next(s for s in self.p["samples"] if s["id"] == sp["sample_id"])
            QMessageBox.warning(
                self, "Sample not linked", f"{display_identifier(parent)} is not linked to this study group."
            )
            return
        register_specimen(self.p, sp)
        self.refresh()
        return sp["id"]

    def edit_specimen(self, spid):
        row = next(sp for sp in self.p["specimens"] if sp["id"] == spid)
        dlg = SpecimenDialog(self, self.p, specimen=row)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            row.update(dlg.value())
            self.refresh()

    def confirm_group_sample_link(self, gid, sid):
        """Require explicit consent before adding a new Group↔Sample relation."""
        group = next((g for g in self.p["groups"] if g["id"] == gid), None)
        if group is None:
            return False
        if sid in group.get("sample_ids", []):
            return True
        sample = next(s for s in self.p["samples"] if s["id"] == sid)
        message = (
            f"{display_identifier(sample)} is not yet linked to "
            f"Study Group {display_identifier(group)}.\n\n"
            "Link this Sample to the Group and save the Observation?"
        )
        if (
            QMessageBox.question(
                self,
                "Link Sample to Study Group",
                message,
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.Yes,
            )
            != QMessageBox.StandardButton.Yes
        ):
            return False

        return True

    def add_observation(self, gid=None, selected_sample=None, selected_specimen=None):
        if not self.p["groups"] or not self.p["samples"] or not self.p["specimens"]:
            QMessageBox.information(
                self, "Missing data", "Create a Study Group, Sample and Specimen in Data Manager first."
            )
            return None
        if selected_specimen:
            spec = next((sp for sp in self.p["specimens"] if sp["id"] == selected_specimen), None)
            if spec is None:
                return None
            selected_sample = spec["sample_id"]
        gid = gid if isinstance(gid, str) else None
        if selected_sample and not gid:
            linked = [g["id"] for g in self.p["groups"] if selected_sample in g.get("sample_ids", [])]
            if linked:
                gid = linked[0]
        dlg = ObservationDialog(
            self,
            self.p,
            selected_group=gid,
            selected_sample=selected_sample,
            selected_specimen=selected_specimen,
            lock_sample=bool(selected_sample),
            lock_specimen=bool(selected_specimen),
        )
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return None
        item = dlg.value()
        if not self.confirm_group_sample_link(item["group_id"], item["sample_id"]):
            return None
        try:
            with observation_change(self.p, item) as added:
                validate_project(self.p)
        except ValueError as exc:
            QMessageBox.warning(self, "Invalid observation", str(exc))
            return None
        self.refresh()
        self.statusBar().showMessage("Observation added", STATUS_MESSAGE_MS)
        return added["id"]

    def edit_observation(self, rid):
        row = next(o for o in self.p["observations"] if o["id"] == rid)
        dlg = ObservationDialog(self, self.p, record=row)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            updated = dlg.value()
            if not self.confirm_group_sample_link(updated["group_id"], updated["sample_id"]):
                return
            try:
                with observation_change(self.p, updated, row):
                    validate_project(self.p)
            except ValueError as exc:
                QMessageBox.warning(self, "Invalid relation", str(exc))
                return
            self.refresh()
            self.statusBar().showMessage("Assessment updated", STATUS_MESSAGE_MS)

    def data_manager(self):
        DataManagerDialog(self).exec()

    def delete_record(self, rid):
        if not rid or not allow_removal(self, self.p, {rid}):
            return False
        records = self.p["observations"]
        row = next(o for o in records if o["id"] == rid)
        if (
            QMessageBox.question(self, "Delete observation", "Delete " + record_name(self.p, row) + "?")
            != QMessageBox.StandardButton.Yes
        ):
            return False
        remove_observations(self.p, {rid})
        self.refresh()
        self.statusBar().showMessage("Observation deleted", STATUS_MESSAGE_MS)
        return True

    def node_ordering(self):
        dlg = NodeOrderingDialog(self, self.p)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.refresh()
            self.statusBar().showMessage("Node order updated", STATUS_MESSAGE_MS)

    def definitions(self):
        DefinitionsDialog(self).exec()

    def export_svg(self):
        path, _ = QFileDialog.getSaveFileName(self, "Export diagram as SVG", "", "SVG (*.svg)")
        if not path:
            return
        if not path.lower().endswith(".svg"):
            path += ".svg"
        try:
            export_svg(self.view, path, self.project_heading())
        except Exception as exc:
            QMessageBox.critical(self, "SVG export failed", str(exc))
            return

        self.statusBar().showMessage("SVG exported", STATUS_MESSAGE_MS)

    def export_csv(self):
        path, _ = QFileDialog.getSaveFileName(self, "Export observations", "", "CSV (*.csv)")
        if not path:
            return
        if not path.lower().endswith(".csv"):
            path += ".csv"
        try:
            export_csv(self.p, path)
        except Exception as exc:
            QMessageBox.critical(self, "CSV export failed", str(exc))
            return
        self.statusBar().showMessage("CSV exported", STATUS_MESSAGE_MS)
