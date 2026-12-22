"""User-facing state definitions and inference help."""

from __future__ import annotations

import html

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QPushButton, QTextEdit, QVBoxLayout

from core.definitions import C_NAMES, F_NAMES, STATE_NAMES, STATES
from ..ui_components import resize_window
from core.utils import format_code, rich_codes


class DefinitionsDialog(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("Definitions and inference rules")
        resize_window(self, "definitions")
        layout = QVBoxLayout(self)
        doc = QTextEdit()
        doc.setReadOnly(True)
        sections = [
            "<h2>FireEVA — Evidence provenance and formation history</h2>",
            "<p><b>Groups</b> organize published studies/analytical work. "
            "<b>Samples</b> are unique archaeological materials. "
            "<b>Specimens</b> are laboratory preparations or subsamples (a default whole-sample "
            "specimen is allowed). Each <b>Observation</b> belongs to exactly one specimen and "
            "one group; the same specimen can have multiple observations.</p>",
            "<p>Every sample has one sample-level formation node. Its internal UUID is hidden "
            "from the interface and is distinct from the four possible formation components "
            "F<sub>N</sub> ... F<sub>H</sub>.</p>",
            "<p>Search by citation, sample or specimen ID, or a saved record code. The application links records internally.</p>",
        ]
        for dim, label in (("T", "Thermal state"), ("D", "Depositional relationship"), ("H", "Hominin involvement")):
            sections.append(f"<h3>{dim} — {label}</h3>")
            for state in STATES[dim]:
                sections.append(f"<p><b>{format_code(state)}</b>: {html.escape(STATE_NAMES[state])}</p>")
        for heading, names in (
            ("Sample-level formation components", F_NAMES),
            ("Exclusive context-level hypotheses", C_NAMES),
        ):
            sections.append(f"<h3>{heading}</h3>")
            for key, val in names.items():
                sections.append(f"<p><b>{format_code(key)}</b>: {html.escape(val)}</p>")
        sections.extend(
            [
                "<h3>Interpretive conditions</h3>",
                "<p>T_N is a formation state, not a default for missing evidence; evidence of heating "
                "without a resolved heat source may remain compatible with both T_N and T_C. "
                "D_E, D_R and D_P apply conditionally only when T_C is established. "
                "D_E refers to movement into the predefined context, without assuming a natural "
                "or anthropogenic transport mechanism. H_N and H_H concern causal involvement "
                "in local combustion and apply only when D_E is excluded and T_C is established.</p>",
                "<p>F_N / F_E / F_L / F_H are mutually exclusive sample formation components. "
                "C_N / C_E / C_L / C_H are mutually exclusive context hypotheses; C_H may "
                "coexist with samples of any other F type. Absence of evidence for local combustion "
                "does not prove C_E or C_N without adequate sampling and preservation coverage.</p>",
                "<h3>Assessment vs. formation</h3>",
                "<p><b>Not assessed</b> and <b>Unresolved</b> are epistemic assessments, "
                "not formation-state nodes. Each Observation constrains T/D/H only where justified. "
                "Compatible state intersections are a consistency screen, not automatic verification.</p>",
                "<p><b>Pending prerequisite</b> retains D or H without inferring upstream states. "
                "T_N makes D and H inapplicable. D_E makes H inapplicable. "
                "An incompatible definite entry triggers review. Shared feature IDs link locations only. "
                "Reuse, reinterpretation and published interpretations are reference material.</p>",
                "<h3>Two-stage synthesis</h3>",
                "<p>Within one specimen, conflicting hard T/D/H assignments are flagged. "
                "Between distinct specimens of the same sample, nonoverlap is flagged as "
                "<b>heterogeneity / review</b>, not silently voted away. "
                "A single formation component is determined only when the available evidence is coherent and sufficiently constraining.</p>",
                "<p>Use a secure local fire ID only for samples established as local and linked to the same event. "
                "They must allow a common H. A mismatch withholds affected samples for review. "
                "Context settings record separate justifications for excluding unobserved components. "
                "Incomplete assessments keep unobserved components open. A secure F_H establishes C_H even under incomplete coverage.</p>",
                "<h3>Connections</h3>",
                "<p>Dark gray: provenance / physical association. "
                "Colored solid: determinate assessed formation state. "
                "Colored dashed: restricted but unresolved alternatives. "
                "Sample F → hub is solid when the sample formation is determinate, and "
                "dashed when assessed but unresolved. Out-of-context, unassessed and "
                "review-flagged samples are not connected to the hub. Hub → C is solid "
                "only when the context hypothesis is established. Red nodes indicate "
                "contradictions or between-specimen differences requiring review.</p>",
                "<p>Hover: temporary highlighting. Single click: pin/unpin. "
                "Double click: open details. Wheel: zoom. Drag empty area: pan. "
                "The header above the drawing stays fixed during zoom/pan.</p>",
                "<p>FireEVA is a qualitative evidence-mapping tool, not a numerical probability "
                "calculator. Do not infer human agency solely from evidence of heating or in situ burning.</p>",
            ]
        )
        doc.setHtml(rich_codes("".join(sections)))
        layout.addWidget(doc)
        close = QPushButton("Close")
        close.clicked.connect(self.accept)
        layout.addWidget(close, alignment=Qt.AlignmentFlag.AlignRight)
