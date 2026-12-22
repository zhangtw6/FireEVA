"""Specimen and subsample editor."""

from __future__ import annotations

from PySide6.QtWidgets import QDialog, QFormLayout, QLabel, QMessageBox, QVBoxLayout

from ..ui_components import (
    EntityCombo,
    add_entity_option,
    dialog_buttons,
    field,
    resize_window,
)
from core.utils import new_uid, short_identifier


class SpecimenDialog(QDialog):
    def __init__(self, parent, project, specimen=None, selected_sample=None, lock_sample=False):
        super().__init__(parent)
        self.setWindowTitle("Specimen")
        resize_window(self, "specimen")
        specimen = specimen or {}
        self.uid = str(specimen.get("id") or new_uid())
        self.is_default = bool(specimen.get("is_default", False))
        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.sample = EntityCombo()
        for sample in project["samples"]:
            add_entity_option(self.sample, sample, "sample")
        selection = specimen.get("sample_id", selected_sample)
        if selection:
            self.sample.setCurrentIndex(max(0, self.sample.findData(selection)))
        self.sample.setEnabled(not (bool(specimen) or lock_sample))
        self.full_id = field(specimen.get("full_id", ""), "Required: complete laboratory / subsample identifier")
        self.original_short = short_identifier(specimen)
        self.description = field(specimen.get("description", ""))
        self.position = field(specimen.get("position", ""))
        self.notes = field(specimen.get("notes", ""))
        form.addRow("Specimen ID *", self.full_id)
        form.addRow("Sample", self.sample)
        form.addRow("Preparation / description", self.description)
        form.addRow("Subsample location", self.position)
        form.addRow("Notes", self.notes)
        layout.addLayout(form)
        layout.addWidget(QLabel("One laboratory specimen may generate multiple observations."))
        layout.addStretch()
        layout.addWidget(dialog_buttons(self, self.check))

    def check(self):
        if not self.full_id.text().strip() or not self.sample.currentData():
            QMessageBox.warning(self, "Missing information", "Specimen ID and parent sample are required.")
            return
        self.accept()

    def value(self):
        full = self.full_id.text().strip()
        return {
            "id": self.uid,
            "full_id": full,
            "short_id": self.original_short,
            "sample_id": self.sample.currentData(),
            "description": self.description.text().strip(),
            "position": self.position.text().strip(),
            "notes": self.notes.text().strip(),
            "is_default": self.is_default,
        }
