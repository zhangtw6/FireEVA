"""Study metadata and linked samples, specimens and observations."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QMessageBox,
    QPushButton,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from core.project_model import sample_summary, sample_columns, link_sample, members, observations_of, unlink_sample
from ..ui_components import (
    OBS_HEADERS,
    EntityCombo,
    add_entity_option,
    allow_removal,
    dialog_buttons,
    field,
    make_table,
    observation_cells,
    observation_tips,
    plain_editor,
    resize_window,
    selected_id,
    set_table_row,
)
from core.utils import display_identifier, full_identifier, study_name

from .summaries import comparisons


class GroupDialog(QDialog):
    def __init__(self, host, gid, initial_tab=0):
        super().__init__(host)
        self.host = host
        self.gid = gid
        self.setWindowTitle(
            (study_name(self.current_group()) + " — Study group details")
            if full_identifier(self.current_group())
            else "New study group"
        )
        resize_window(self, "study_group")
        lay = QVBoxLayout(self)
        self.tabs = QTabWidget()
        lay.addWidget(self.tabs)
        self.info_page = QWidget()
        self.samples_page = QWidget()
        self.specimens_page = QWidget()
        self.records_page = QWidget()
        self.results_page = QWidget()
        for page, label in (
            (self.info_page, "Study information"),
            (self.samples_page, "Linked samples"),
            (self.specimens_page, "Specimens"),
            (self.records_page, "Observations"),
            (self.results_page, "Formation summaries"),
        ):
            self.tabs.addTab(page, label)
        info = QVBoxLayout(self.info_page)
        form = QFormLayout()
        g = self.current_group()
        self.fields = {}
        if not full_identifier(g):
            for i in range(1, self.tabs.count()):
                self.tabs.setTabEnabled(i, False)
        for key, label in (
            ("authors", "Authors"),
            ("year", "Year"),
            ("citation", "Citation"),
            ("title", "Study title"),
            ("full_citation", "Full reference"),
            ("reference", "DOI / URL"),
            ("full_id", "Study ID"),
        ):
            if key in ("title", "full_citation"):
                entry = plain_editor(g.get(key, ""))
                entry.setMinimumHeight(58 if key == "full_citation" else 68)
                entry.setMaximumHeight(85 if key == "full_citation" else 110)
                entry.setPlaceholderText(
                    "Full bibliographic citation; keep the compact author–year label above"
                    if key == "full_citation"
                    else "Full study title (can be long)"
                )
            else:
                value = g.get(key, "")
                entry = field(value)
            self.fields[key] = entry
            form.addRow(label, entry)
        self.auto_id = not full_identifier(g) or full_identifier(g) == self.generated_id()
        self.auto_citation = not g.get("citation") or g["citation"] == self.generated_citation()
        self.fields["full_id"].setPlaceholderText("Generated from citation and title")
        self.fields["citation"].setPlaceholderText("Suggested from authors and year")
        self.fields["citation"].setToolTip("Edit the citation when two studies share an author and year.")
        self.fields["authors"].setPlaceholderText("Author or team as cited, e.g. Gao et al.")
        self.fields["full_id"].textEdited.connect(lambda s: setattr(self, "auto_id", not s.strip()))
        self.fields["citation"].textEdited.connect(lambda s: setattr(self, "auto_citation", not s.strip()))
        self.fields["citation"].editingFinished.connect(self.suggest_citation)
        self.fields["full_id"].editingFinished.connect(self.suggest_id)
        for key in ("authors", "year"):
            self.fields[key].textChanged.connect(self.suggest_citation)
        for key in ("title", "citation"):
            self.fields[key].textChanged.connect(self.suggest_id)
        self.notes = plain_editor(g.get("notes", ""))
        form.addRow("Notes", self.notes)
        info.addLayout(form)
        save = QPushButton("Save study information")
        save.clicked.connect(self.save_meta)
        info.addWidget(save, alignment=Qt.AlignmentFlag.AlignRight)
        info.addStretch()
        sample_lay = QVBoxLayout(self.samples_page)
        self.sample_table = make_table(["Sample ID", "Type", "Count", "Material", "Layer", "Position", "In context"])
        sample_lay.addWidget(self.sample_table)
        self.sample_table.cellDoubleClicked.connect(lambda *_: self.edit_sample())
        buttons = QHBoxLayout()
        for label, func in (
            ("Add sample", self.add_sample),
            ("Link existing", self.link_sample),
            ("Edit sample", self.edit_sample),
            ("Unlink from group", self.unlink_sample),
        ):
            button = QPushButton(label)
            button.clicked.connect(func)
            buttons.addWidget(button)
        sample_lay.addLayout(buttons)
        spec_lay = QVBoxLayout(self.specimens_page)
        self.specimen_table = make_table(
            ["Specimen ID", "Sample", "Preparation", "Subsample position", "Observations"]
        )
        spec_lay.addWidget(self.specimen_table)
        self.specimen_table.cellDoubleClicked.connect(lambda *_: self.edit_specimen())
        row = QHBoxLayout()
        for label, func in (("Add specimen", self.add_specimen), ("Edit specimen", self.edit_specimen)):
            button = QPushButton(label)
            button.clicked.connect(func)
            row.addWidget(button)
        row.addStretch()
        spec_lay.addLayout(row)
        rec_lay = QVBoxLayout(self.records_page)
        self.record_table = make_table(OBS_HEADERS[1:])
        rec_lay.addWidget(self.record_table)
        self.record_table.cellDoubleClicked.connect(lambda *_: self.edit_record())
        row = QHBoxLayout()
        for label, func in (
            ("Add observation", self.add_record),
            ("Edit observation", self.edit_record),
            ("Delete observation", self.delete_record),
        ):
            button = QPushButton(label)
            button.clicked.connect(func)
            row.addWidget(button)
        rec_lay.addLayout(row)
        result_lay = QVBoxLayout(self.results_page)
        self.result_text = QTextEdit()
        self.result_text.setReadOnly(True)
        result_lay.addWidget(self.result_text)
        close = QPushButton("Close")
        close.clicked.connect(self.accept)
        lay.addWidget(close, alignment=Qt.AlignmentFlag.AlignRight)
        self.tabs.setCurrentIndex(initial_tab)
        self.reload()

    def current_group(self):
        return next(g for g in self.host.p["groups"] if g["id"] == self.gid)

    def generated_citation(self):
        authors = self.fields["authors"].text().strip()
        year = self.fields["year"].text().strip()
        if not authors:
            return ""
        return authors + (" (" + year + ")" if year else "")

    def generated_id(self):
        return " — ".join(
            filter(None, (self.fields["citation"].text().strip(), self.fields["title"].toPlainText().strip()))
        )

    def suggest_id(self, *_):
        if self.auto_id:
            self.fields["full_id"].setText(self.generated_id())

    def suggest_citation(self, *_):
        if self.auto_citation:
            self.fields["citation"].setText(self.generated_citation())

    def save_meta(self):
        group = self.current_group()
        values = {
            k: (v.toPlainText() if isinstance(v, QTextEdit) else v.text()).strip() for k, v in self.fields.items()
        }
        if not values["citation"]:
            values["citation"] = self.generated_citation()
        if not values["full_id"]:
            values["full_id"] = " — ".join(filter(None, (values["citation"], values["title"])))
        if not values["full_id"]:
            QMessageBox.warning(self, "Missing study information", "Enter a citation, a title or a study ID.")
            return
        for key in ("citation", "full_id"):
            self.fields[key].setText(values[key])
        group.update(values)
        self.setWindowTitle(study_name(group) + " — Study group details")
        group["notes"] = self.notes.toPlainText().strip()
        for i in range(1, self.tabs.count()):
            self.tabs.setTabEnabled(i, True)
        self.host.refresh()
        self.reload()

    def reload(self):
        p = self.host.p
        group = self.current_group()
        member = set(group.get("sample_ids", []))
        samples = {s["id"]: s for s in p["samples"]}
        sample_ids = members(group)
        self.sample_table.setRowCount(len(sample_ids))
        for i, sid in enumerate(sample_ids):
            sample = samples[sid]
            cells = [
                full_identifier(sample),
                *sample_columns(sample),
                sample.get("material", ""),
                sample.get("layer", ""),
                sample.get("position", ""),
                "Yes" if sample.get("included_in_context", True) else "No",
            ]
            set_table_row(self.sample_table, i, cells, sid)
            self.sample_table.item(i, 2).setToolTip(sample_summary(sample))
        specs = [sp for sp in p["specimens"] if sp["sample_id"] in member]
        self.specimen_table.setRowCount(len(specs))
        for i, specimen in enumerate(specs):
            parent = samples[specimen["sample_id"]]
            cells = [
                full_identifier(specimen),
                display_identifier(parent),
                specimen.get("description", ""),
                specimen.get("position", ""),
                str(len(observations_of(p, specimen_id=specimen["id"]))),
            ]
            set_table_row(self.specimen_table, i, cells, specimen["id"])
        records = observations_of(p, group_id=self.gid)
        self.record_table.setRowCount(len(records))
        for i, o in enumerate(records):
            sample = samples[o["sample_id"]]
            sp = next(sp for sp in p["specimens"] if sp["id"] == o["specimen_id"])
            set_table_row(self.record_table, i, observation_cells(o, group, sample, sp)[1:], o["id"])
            observation_tips(self.record_table, i, o, sp, 1)
        self.result_text.setHtml(
            "<h2>Study and integrated assessments</h2>"
            "<p>Each study uses only its own enabled observations. Shared samples have one integrated result.</p>"
            + "".join(comparisons(p, sid, self.gid) for sid in sample_ids)
        )

    def add_sample(self):
        self.host.add_sample(self.gid)
        self.reload()

    def add_specimen(self):
        self.host.add_specimen(self.gid)
        self.reload()

    def link_sample(self):
        linked = set(self.current_group().get("sample_ids", []))
        options = [s for s in self.host.p["samples"] if s["id"] not in linked]
        if not options:
            QMessageBox.information(self, "No available samples", "All existing samples are already linked.")
            return
        dlg = QDialog(self)
        dlg.setWindowTitle("Link existing sample")
        lay = QVBoxLayout(dlg)
        cb = EntityCombo()
        for s in options:
            add_entity_option(cb, s, "sample")
        lay.addWidget(cb)
        lay.addWidget(dialog_buttons(dlg))
        if dlg.exec() == QDialog.DialogCode.Accepted:
            link_sample(self.current_group(), cb.currentData())
            self.host.refresh()
            self.reload()

    def edit_sample(self):
        sid = selected_id(self.sample_table)
        if sid:
            self.host.edit_sample(sid)
            self.reload()

    def edit_specimen(self):
        spid = selected_id(self.specimen_table)
        if spid:
            self.host.edit_specimen(spid)
            self.reload()

    def unlink_sample(self):
        sid = selected_id(self.sample_table)
        if not sid:
            return
        count = len(observations_of(self.host.p, sid, self.gid))
        if (
            QMessageBox.question(
                self,
                "Unlink sample",
                f"Unlink {display_identifier(next(s for s in self.host.p['samples'] if s['id'] == sid))} "
                f"from {display_identifier(self.current_group())}? {count} observations of this group will be deleted. "
                "Other groups and the physical sample are kept.",
            )
            != QMessageBox.StandardButton.Yes
        ):
            return
        removing = {o["id"] for o in observations_of(self.host.p, sid, self.gid)}
        if not allow_removal(self, self.host.p, removing):
            return
        unlink_sample(self.host.p, self.gid, sid)
        self.host.refresh()
        self.reload()

    def add_record(self):
        self.host.add_observation(self.gid)
        self.reload()

    def edit_record(self):
        rid = selected_id(self.record_table)
        if rid:
            self.host.edit_observation(rid)
            self.reload()

    def delete_record(self):
        rid = selected_id(self.record_table)
        if self.host.delete_record(rid):
            self.reload()
