"""Project metadata, context coverage and researcher notes."""

from __future__ import annotations

from PySide6.QtWidgets import QDialog, QFormLayout, QGroupBox, QLabel

from core.definitions import C_CODES, COVERAGE
from ..ui_components import (
    dialog_buttons,
    field,
    plain_editor,
    resize_window,
    scroll_form,
)
from core.utils import esc, format_code


class ProjectDialog(QDialog):
    def __init__(self, parent, metadata):
        super().__init__(parent)
        self.setWindowTitle("Context settings")
        resize_window(self, "project_settings")
        outer, layout = scroll_form(self)
        form = QFormLayout()
        self.fields = {}
        for key, label in (
            ("title", "Project title"),
            ("site", "Archaeological site"),
            ("context", "Archaeological context"),
        ):
            w = field(metadata.get(key, ""))
            form.addRow(label, w)
            self.fields[key] = w
        self.notes = plain_editor(metadata.get("notes", ""))
        self.notes.setMaximumHeight(80)
        form.addRow("Notes", self.notes)
        layout.addLayout(form)
        box = QGroupBox("Coverage for exclusions based on absence")
        f = QFormLayout(box)
        self.scope = {}
        hint = QLabel(
            "Leave blank if coverage is incomplete or unknown. Enter a justification only if preservation, sampling and detection are adequate to exclude the indicated component when absent."
        )
        hint.setWordWrap(True)
        f.addRow(hint)
        for code, label in COVERAGE.items():
            w = field(metadata.get("coverage", {}).get(code, ""), "Blank = cannot exclude by absence")
            self.scope[code] = w
            f.addRow(QLabel(format_code(code) + " · " + esc(label)), w)
        layout.addWidget(box)
        box = QGroupBox("Context-hypothesis evidence notes (not scores)")
        form2 = QFormLayout(box)
        self.c_notes = {}
        for m in C_CODES:
            entry = plain_editor(metadata.get("c_support_notes", {}).get(m, ""))
            entry.setMaximumHeight(55)
            self.c_notes[m] = entry
            form2.addRow(QLabel(format_code(m)), entry)
        layout.addWidget(box)
        outer.addWidget(dialog_buttons(self))

    def value(self):
        return {
            **{k: v.text().strip() for k, v in self.fields.items()},
            "notes": self.notes.toPlainText().strip(),
            "coverage": {k: w.text().strip() for k, w in self.scope.items()},
            "c_support_notes": {k: w.toPlainText().strip() for k, w in self.c_notes.items()},
        }
