"""Observation source, measured result, interpretation and assessment editor."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QSizePolicy,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from ..config import STYLES
from core.definitions import ROLES, STATE_LABELS, STATE_NAMES, STATES
from core.project_model import canonical_method_name, method_abbreviation_for
from ..ui_components import (
    EntityCombo,
    StateCheck,
    StateCombo,
    add_entity_option,
    compact_combo,
    dialog_buttons,
    field,
    resize_window,
    scroll_form,
)
from core.utils import (
    entity_search,
    full_identifier,
    method_key,
    natural_id,
    pretty,
    record_name,
    search_text,
    study_name,
    tooltip,
)


class ObservationDialog(QDialog):
    def __init__(
        self,
        parent,
        project,
        record=None,
        selected_group=None,
        selected_sample=None,
        selected_specimen=None,
        lock_sample=False,
        lock_specimen=False,
    ):
        super().__init__(parent)
        self.p = project
        record = record or {}
        self.setWindowTitle("Edit observation" if record else "New observation")
        resize_window(self, "observation")
        outer, layout = scroll_form(self)
        layout.setSpacing(10)

        def section(title):
            group = QGroupBox(title)
            if title in ("Evidence source", "Record and inclusion"):
                group.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
            group.setStyleSheet(STYLES["form_section"])
            layout.addWidget(group)
            form = QFormLayout(group)
            form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
            form.setVerticalSpacing(6)
            return form

        form = self.associations = section("Evidence source")
        self._locked_sample = selected_sample if lock_sample else None
        self._locked_specimen = selected_specimen if lock_specimen else None
        self.group_combo = EntityCombo()
        for g in sorted(project["groups"], key=lambda r: natural_id(r.get("year") or "9999")):
            add_entity_option(self.group_combo, g, "group")
        gid = record.get("group_id", selected_group)
        if gid:
            index = self.group_combo.findData(gid)
            if index >= 0:
                self.group_combo.setCurrentIndex(index)
        self.sample_combo = EntityCombo()
        self.specimen_combo = EntityCombo()
        self.specimen_readout = QLabel()
        self.specimen_readout.setWordWrap(True)
        self.specimen_readout.setTextFormat(Qt.TextFormat.PlainText)
        self.specimen_readout.setStyleSheet(STYLES["specimen_readout"])
        self.sample_combo.setAccessibleName("Sample")
        form.addRow("Study group", self.group_combo)
        form.addRow("Sample", self.sample_combo)
        form.addRow("Specimen", self.specimen_combo)
        form.addRow("Specimen", self.specimen_readout)
        self.sample_combo.currentIndexChanged.connect(lambda _: self.fill_specimens())
        self.fill_samples(record.get("sample_id", selected_sample), record.get("specimen_id", selected_specimen))
        self.group_combo.currentIndexChanged.connect(lambda _: self.fill_samples())
        self.sample_combo.setEnabled(not bool(self._locked_sample))
        self.method = QComboBox()
        self.method.setEditable(True)
        self.method.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        existing_methods = {}
        for observation in project.get("observations", []):
            name = str(observation.get("method") or "").strip()
            if name:
                existing_methods.setdefault(method_key(name), name)
        self.method.addItems(sorted(existing_methods.values(), key=str.casefold))
        self.method.setCurrentText(record.get("method", ""))
        self.method.setToolTip("Select an existing method to keep names consistent, or type a genuinely new method.")
        if self.method.completer():
            self.method.completer().setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
            self.method.completer().setFilterMode(Qt.MatchFlag.MatchContains)
        initial_alias = record.get("method_abbreviation", "") or method_abbreviation_for(
            project, self.method.currentText()
        )
        self.method_abbreviation = field(initial_alias, "Optional; leave blank to show the full Method name")
        # Reuse an existing abbreviation when selecting/typing a known Method.
        # Once the user edits the abbreviation manually, do not override it.
        self._method_abbreviation_edited = False
        self.method.currentTextChanged.connect(self.suggest_method_abbreviation)
        self.method_abbreviation.textEdited.connect(self.mark_method_abbreviation_edited)
        self.reference = field(record.get("reference", ""))
        self.result_field = QTextEdit()
        self.result_field.setPlainText(record.get("result", ""))
        self.result_field.setMaximumHeight(75)
        self.justification = QTextEdit()
        self.justification.setPlainText(record.get("justification", ""))
        self.justification.setMaximumHeight(75)
        method_row = QHBoxLayout()
        method_row.addWidget(self.method, 3)
        method_row.addWidget(QLabel("Abbreviation"))
        method_row.addWidget(self.method_abbreviation, 1)
        self.method_abbreviation.setPlaceholderText("Optional")
        form.addRow("Method", method_row)
        form.addRow("Reference", self.reference)
        form = section("Observation and interpretation")
        form.addRow("Observed result", self.result_field)
        self.interpretation = QTextEdit()
        self.interpretation.setPlainText(record.get("published_interpretation", ""))
        self.interpretation.setPlaceholderText("Author interpretation only. Does not assign T, D or H.")
        self.interpretation.setMaximumHeight(72)
        form.addRow("Published interpretation", self.interpretation)
        for w in (self.interpretation, self.justification, self.result_field):
            w.setMinimumHeight(55)
            w.setMaximumHeight(93)
            w.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        formation = section("Formation assessment")
        line = QHBoxLayout()
        formation.addRow(line)
        review_lay = self.review_form = section("Record and inclusion")
        self.role = QComboBox()
        for code, title in ROLES.items():
            self.role.addItem(title, code)
        self.role.setCurrentIndex(self.role.findData(record.get("role", "original")))
        self.source = EntityCombo()
        self.source.add_choice("No linked source", "")
        for o in project["observations"]:
            if o.get("role", "original") in ("original", "negative") and o["id"] != record.get("id"):
                group = next(g for g in project["groups"] if g["id"] == o["group_id"])
                sample = next(s for s in project["samples"] if s["id"] == o["sample_id"])
                self.source.add_choice(
                    study_name(group) + " · " + full_identifier(sample),
                    o["id"],
                    o.get("method", "") + " · " + o.get("result", ""),
                    search_text(o["key"], entity_search(sample), entity_search(group)),
                    tip=record_name(project, o),
                )
        self.source.setCurrentIndex(max(0, self.source.findData(record.get("source_observation_id", ""))))
        compact_combo(self.method)
        review_lay.addRow("Record type", self.role)
        review_lay.addRow("Source observation", self.source)
        self.use_in_inference = QCheckBox("Include in synthesis")
        self.use_in_inference.setChecked(record.get("use_in_inference", True))
        review_lay.addRow("", self.use_in_inference)
        self.exclusion_reason = field(
            record.get("exclusion_reason", ""), "Required if excluded; do not erase original observations"
        )
        review_lay.addRow("Exclusion reason", self.exclusion_reason)
        self.use_in_inference.toggled.connect(
            lambda checked: self.review_form.setRowVisible(self.exclusion_reason, not checked)
        )
        self.review_form.setRowVisible(self.exclusion_reason, not self.use_in_inference.isChecked())
        self.role.currentIndexChanged.connect(self.sync_role)
        self._independent_enabled = self.use_in_inference.isChecked()
        self._reference_mode = False
        self.sync_role()

        self.choices = {}
        self.refinements = {}
        old = record.get("assessments", {})
        for dim, states in STATES.items():
            box = QWidget()
            box.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            v = QVBoxLayout(box)
            v.setContentsMargins(1, 1, 1, 1)
            v.addWidget(QLabel({"T": "Thermal (T)", "D": "Depositional (D)", "H": "Hominin involvement (H)"}[dim]))
            cb = StateCombo()
            cb.addItem("Not assessed", "")
            for state in states:
                cb.addItem(state + "  " + STATE_LABELS[state], state)
                cb.setItemData(cb.count() - 1, tooltip(state + "  " + STATE_NAMES[state]), Qt.ItemDataRole.ToolTipRole)
            cb.addItem("Unresolved", "unresolved")
            a = old.get(dim)
            current = a.get("value") if a and a["status"] == "selected" else ("unresolved" if a else "")
            cb.setCurrentIndex(max(0, cb.findData(current)))
            v.addWidget(cb)
            refined = QWidget()
            r = QHBoxLayout(refined)
            r.setContentsMargins(3, 0, 3, 0)
            refined.setToolTip("Select all compatible states.")
            boxes = {}
            allowed = a.get("compatible", states) if a and a["status"] == "unresolved" else states
            for st in states:
                check = StateCheck(st)
                check.setChecked(st in allowed)
                boxes[st] = check
                r.addWidget(check)
            r.addStretch()
            v.addWidget(refined)
            v.addStretch()
            refined.setVisible(current == "unresolved")
            cb.currentIndexChanged.connect(
                lambda _, control=cb, panel=refined: panel.setVisible(control.currentData() == "unresolved")
            )
            self.choices[dim] = cb
            self.refinements[dim] = boxes
            line.addWidget(box, 1, Qt.AlignmentFlag.AlignTop)
            compact_combo(cb)
            cb.currentIndexChanged.connect(
                lambda _, c=cb: c.setToolTip(c.currentData(Qt.ItemDataRole.ToolTipRole) or c.currentText())
            )
            cb.setToolTip(cb.currentData(Qt.ItemDataRole.ToolTipRole) or cb.currentText())
        self.prerequisite = QLabel()
        self.prerequisite.setWordWrap(True)
        self.prerequisite.setStyleSheet(STYLES["prerequisite"])
        formation.addRow(self.prerequisite)
        formation.addRow("Assessment justification", self.justification)
        for cb in self.choices.values():
            cb.currentIndexChanged.connect(self.sync_conditions)
        for box in self.refinements["D"].values():
            box.toggled.connect(self.sync_conditions)
        self.role.currentIndexChanged.connect(self.sync_conditions)
        self.sync_conditions()
        for form in [self.associations, form, formation, self.review_form]:
            for i in range(form.rowCount()):
                cell = form.itemAt(i, QFormLayout.ItemRole.LabelRole)
                if cell and cell.widget():
                    cell.widget().setMinimumWidth(158)
        outer.addWidget(dialog_buttons(self, self.check))

    def sync_role(self, *_):

        reference = self.role.currentData() not in ("original", "negative")
        if reference and not self._reference_mode:
            self._independent_enabled = self.use_in_inference.isChecked()
        if not reference and self._reference_mode:
            self.use_in_inference.setChecked(self._independent_enabled)
            if self.exclusion_reason.text() in (
                "Reference only: linked evidence or interpretation",
                "Missing evidence",
            ):
                self.exclusion_reason.clear()
        self._reference_mode = reference
        self.review_form.setRowVisible(self.source, self.role.currentData() in ("reuse", "reinterpretation"))
        if self.role.currentData() == "missing":
            self.source.setCurrentIndex(0)
        self.use_in_inference.setEnabled(not reference)
        if reference:
            self.use_in_inference.setChecked(False)
            if not self.exclusion_reason.text().strip():
                self.exclusion_reason.setText(
                    "Missing evidence"
                    if self.role.currentData() == "missing"
                    else "Reference only: linked evidence or interpretation"
                )
        else:
            self.source.setCurrentIndex(0)

    def sync_conditions(self, *_):
        missing = self.role.currentData() == "missing"
        for cb in self.choices.values():
            if missing and cb.currentIndex():
                cb.setCurrentIndex(0)
        self.choices["T"].setEnabled(not missing)
        t, d, h = (self.choices[k].currentData() for k in STATES)
        hints = []
        if t == "T_N":
            hints.append("D and H are not applicable under T_N.")
        elif d == "D_E":
            hints.append("H is not applicable under D_E.")
        if t not in ("T_N", "T_C") and (d or h):
            hints.append("D and H require T_C in the sample assessment.")
        local = d in ("D_R", "D_P") or (d == "unresolved" and not self.refinements["D"]["D_E"].isChecked())
        if h and not local and t != "T_N" and d != "D_E":
            hints.append("H requires evidence excluding D_E.")
        for dim in ("D", "H"):
            cb = self.choices[dim]
            na = t == "T_N" or (dim == "H" and d == "D_E")
            cb.setItemText(0, "Not applicable" if na else "Not assessed")
            if na and cb.currentIndex() != 0:
                cb.setCurrentIndex(0)
            cb.setEnabled(not na and not missing)
        if missing:
            hints = ["Missing evidence has no T, D or H assessment."]
        self.prerequisite.setText(pretty(" ".join(hints)))
        self.prerequisite.setVisible(bool(hints))

    def mark_method_abbreviation_edited(self, *_):
        self._method_abbreviation_edited = True

    def suggest_method_abbreviation(self, *_):
        if not self._method_abbreviation_edited:
            self.method_abbreviation.setText(method_abbreviation_for(self.p, self.method.currentText()))

    def fill_samples(self, selected=None, specimen=None):
        # Promote linked items without resetting a shared sample or its selected portion.
        old = selected or self.sample_combo.currentData()
        group = next((g for g in self.p["groups"] if g["id"] == self.group_combo.currentData()), {})
        linked = set(group.get("sample_ids", []))
        combo = self.sample_combo
        combo.blockSignals(True)
        combo.clear()
        for s in sorted(self.p["samples"], key=lambda s: s["id"] not in linked):
            if not self._locked_sample or s["id"] == self._locked_sample:
                add_entity_option(
                    combo,
                    s,
                    "sample",
                    section="Linked samples" if s["id"] in linked else "All samples · other records",
                )
        if old:
            combo.setCurrentIndex(combo.findData(old))
        combo.blockSignals(False)
        combo.update_tip()
        self.fill_specimens(specimen)

    def fill_specimens(self, selected=None):
        cb = self.specimen_combo
        old = selected or cb.currentData()
        cb.clear()
        sid = self.sample_combo.currentData()
        sample = next((s for s in self.p["samples"] if s["id"] == sid), {})
        specs = [
            sp
            for sp in self.p["specimens"]
            if sp["sample_id"] == sid and (not self._locked_specimen or sp["id"] == self._locked_specimen)
        ]
        for sp in specs:
            add_entity_option(cb, sp, "specimen", sample)
        if old and cb.findData(old) >= 0:
            cb.setCurrentIndex(cb.findData(old))
        hide = (
            len(specs) == 1
            and specs[0].get("is_default")
            and full_identifier(specs[0]) == full_identifier(sample)
            and not self._locked_specimen
        )
        self.specimen_readout.setText(cb.currentText() or "No specimen linked")
        self.specimen_readout.setToolTip(cb.toolTip())
        self.associations.setRowVisible(cb, len(specs) > 1)
        self.associations.setRowVisible(self.specimen_readout, len(specs) <= 1 and not hide)

    def assessments_value(self):
        result = {}
        for dim, cb in self.choices.items():
            value = cb.currentData()
            if value == "unresolved":
                allowed = [code for code, check in self.refinements[dim].items() if check.isChecked()]
                if len(allowed) < 2:
                    raise ValueError(f"{dim}: Unresolved requires at least two alternatives.")
                result[dim] = {"status": "unresolved", "compatible": allowed}
            elif value:
                result[dim] = {"status": "selected", "value": value}
        return result

    def check(self):
        if not all(
            (self.group_combo.currentData(), self.sample_combo.currentData(), self.specimen_combo.currentData())
        ):
            QMessageBox.warning(
                self,
                "Missing association",
                "Create or select a group, sample and specimen before recording observations.",
            )
            return
        if not self.result_field.toPlainText().strip():
            QMessageBox.warning(self, "Missing observation", "Enter the observed result.")
            return
        if self.role.currentData() == "reuse" and not self.source.currentData():
            QMessageBox.warning(self, "Missing source", "Select the original observation.")
            return
        if not self.use_in_inference.isChecked() and not self.exclusion_reason.text().strip():
            QMessageBox.warning(self, "Exclusion reason required", "Document the reason for exclusion from synthesis.")
            return
        try:
            if self.assessments_value() and self.role.currentData() == "missing":
                raise ValueError("Clear T/D/H for missing evidence.")
        except ValueError as exc:
            QMessageBox.warning(self, "Invalid assessment", str(exc))
            return
        self.accept()

    def value(self):
        return {
            "group_id": self.group_combo.currentData(),
            "sample_id": self.sample_combo.currentData(),
            "specimen_id": self.specimen_combo.currentData(),
            "method": canonical_method_name(self.p, self.method.currentText()),
            "method_abbreviation": self.method_abbreviation.text().strip(),
            "reference": self.reference.text().strip(),
            "result": self.result_field.toPlainText().strip(),
            "justification": self.justification.toPlainText().strip(),
            "published_interpretation": self.interpretation.toPlainText().strip(),
            "role": self.role.currentData(),
            "source_observation_id": self.source.currentData() or "",
            "use_in_inference": self.use_in_inference.isChecked(),
            "exclusion_reason": "" if self.use_in_inference.isChecked() else self.exclusion_reason.text().strip(),
            "assessments": self.assessments_value(),
        }
