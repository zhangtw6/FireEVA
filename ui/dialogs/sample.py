"""Sample metadata and provenience."""

from __future__ import annotations

from PySide6.QtWidgets import QCheckBox, QComboBox, QLabel, QDialog, QFormLayout, QMessageBox

from core.definitions import PROVENIENCE, SAMPLE_COUNTS, SAMPLE_TYPES
from core.validation import validate_sample_counts
from ..ui_components import dialog_buttons, field, resize_window, scroll_form
from core.utils import new_uid, short_identifier


class SampleDialog(QDialog):
    def __init__(self, parent, sample=None, site=""):
        super().__init__(parent)
        self.setWindowTitle("Sample information")
        resize_window(self, "sample")
        sample = sample or {}
        self.uid = str(sample.get("id") or new_uid())
        self.original_short = short_identifier(sample)
        outer, layout = scroll_form(self)
        form = QFormLayout()
        self.fields = {}
        for key, label, default, placeholder in (
            ("full_id", "Sample ID *", sample.get("full_id", ""), "Required: complete field / laboratory identifier"),
            ("material", "Material", sample.get("material", ""), ""),
            ("site", "Site", sample.get("site", site), ""),
            ("layer", "Context / layer", sample.get("layer", ""), ""),
            ("position", "Recovery position", sample.get("position", ""), ""),
            ("notes", "Notes", sample.get("notes", ""), ""),
        ):
            widget = field(default, placeholder)
            self.fields[key] = widget
            widget.setCursorPosition(0)
            form.addRow(label, widget)
            if key == "material":
                self.add_count_fields(form, sample)
        for key, label in PROVENIENCE.items():
            widget = field(
                sample.get(key, ""),
                "Separate multiple feature IDs with commas"
                if key == "feature_id"
                else "Only for units securely attributed to the same local fire"
                if key == "event_id"
                else "",
            )
            self.fields[key] = widget
            form.addRow(label, widget)
        layout.addLayout(form)
        self.in_context = QCheckBox("Include this sample in context-level assessment")
        self.in_context.setChecked(sample.get("included_in_context", True))
        layout.addWidget(self.in_context)
        layout.addStretch()
        outer.addWidget(dialog_buttons(self, self.check))

    def add_count_fields(self, form, sample):
        self.form = form
        self.kind = QComboBox()
        self.kind.addItem("Unspecified", None)
        for code, label in SAMPLE_TYPES.items():
            self.kind.addItem(label, code)
        kind = sample.get("record_type") if sample else "individual"
        self.kind.setCurrentIndex(self.kind.findData(kind) if kind else 0)
        form.addRow("Record type", self.kind)
        self.counts = {}
        for key, label in SAMPLE_COUNTS.items():
            n = sample.get(key)
            box = field("" if n is None else str(n), "Leave blank if unknown")
            self.counts[key] = box
            form.addRow(label, box)
        self.hint = QLabel()
        self.hint.setWordWrap(True)
        form.addRow(self.hint)
        self.original = {key: sample.get(key) for key in SAMPLE_COUNTS}
        self.original_kind = kind
        self.kind.currentIndexChanged.connect(self.show_counts)
        self.show_counts()

    def show_counts(self, *_):
        kind = self.kind.currentData()
        for key, box in self.counts.items():
            visible = kind == "subset" or (kind == "assemblage" and key != "subset_count")
            if kind == "individual" and key in ("examined_count", "positive_count"):
                visible = self.original_kind == kind and any(
                    self.original[k] is not None for k in ("examined_count", "positive_count")
                )
            self.form.setRowVisible(box, visible)
        self.hint.setVisible(kind in ("subset", "assemblage"))
        self.hint.setText(
            "Enter the collection total and the size of the selected subset. "
            "Examined and confirmed burned counts refer to this subset. "
            "Describe the material assessed in Notes."
            if kind == "subset" else
            "Enter the collection total and any reported test counts. "
            "Positive means confirmed burned. Leave unknown counts blank."
        )

    def count_values(self):
        kind = self.kind.currentData()
        data = {"record_type": kind, **dict.fromkeys(SAMPLE_COUNTS)}
        if kind == "individual":
            data["sample_count"] = 1
        for key, box in self.counts.items():
            raw = box.text().strip()
            if self.form.isRowVisible(box) and raw:
                if not raw.isascii() or not raw.isdecimal():
                    raise ValueError(f"{SAMPLE_COUNTS[key]} must be a non-negative integer or blank.")
                data[key] = int(raw)
        validate_sample_counts(data)
        return data

    def check(self):
        if not self.fields["full_id"].text().strip():
            QMessageBox.warning(self, "Missing ID", "Enter a sample ID.")
            return
        try:
            data = self.count_values()
        except ValueError as exc:
            QMessageBox.warning(self, "Invalid counts", str(exc))
            return
        if self.original_kind != data["record_type"] and any(
            old is not None and old != data[key] for key, old in self.original.items()
        ):
            answer = QMessageBox.question(
                self, "Change record type?",
                "Changing the record type will replace or clear existing counts. Continue?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
        self.accept()

    def value(self):
        values = {key: widget.text().strip() for key, widget in self.fields.items()}
        return {
            "id": self.uid,
            "short_id": self.original_short,
            **values,
            **self.count_values(),
            "included_in_context": self.in_context.isChecked(),
        }
