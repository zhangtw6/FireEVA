"""Export evidence as CSV or render a Qt scene to SVG. Only SVG needs a GUI."""

from __future__ import annotations

from PySide6.QtCore import QRect, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtSvg import QSvgGenerator

import csv

from .assessment import (
    active_record,
    context_assessment,
    describe_sample_conflict,
    formation_text,
    included,
    inclusion_reason,
    raw_label,
    sample_assessment,
    status_text,
)

from .definitions import PROVENIENCE, ROLES, STATES, SAMPLE_COUNTS
from .utils import full_identifier, record_name, short_identifier

from ui.ui_components import AutoFitTitle
from ui.config import COLORS, SVG_HEADER_HEIGHT, SVG_MAX_WIDTH_MM

def export_csv(p, path):
    """Export user-facing identifiers and observations without exposing internal UIDs."""
    samples = {s["id"]: s for s in p["samples"]}
    groups = {g["id"]: g for g in p["groups"]}
    specimens = {sp["id"]: sp for sp in p["specimens"]}
    fields = [
        "observation_key",
        "group_short_id",
        "group_citation",
        "sample_short_id",
        "sample_full_id",
        "record_type",
        *SAMPLE_COUNTS,
        "specimen_short_id",
        "specimen_full_id",
        "method",
        "observed_result",
        "published_interpretation",
        "T",
        "D",
        "H",
        "in_synthesis",
        "exclusion_reason",
        "justification",
        "reference",
        "role",
        "source_key",
        "material",
        "site",
        "layer",
        "position",
        *PROVENIENCE,
        "method_abbreviation",
        "sample_in_context",
        "observation_enabled",
        "sample_T",
        "sample_D",
        "sample_H",
        "sample_F",
        "sample_informative",
        "review",
        "pending",
        "joint_F",
        "context_review",
        "source_observation",
        "specimen_description",
        "specimen_position",
        "specimen_notes",
        "sample_notes",
        "group_full_id",
        "group_title",
        "group_year",
        "group_authors",
        "group_reference",
        "group_notes",
        "group_full_citation",
    ]
    results = {sid: sample_assessment(p, sid) for sid in samples}
    ctx = context_assessment(p, results)
    keys = {o["id"]: o["key"] for o in p["observations"]}
    records = {o["id"]: o for o in p["observations"]}
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        for o in p["observations"]:
            sample = samples[o["sample_id"]]
            group = groups[o["group_id"]]
            specimen = specimens[o["specimen_id"]]
            result = results[o["sample_id"]]
            src = records.get(o.get("source_observation_id"))

            def value(dim):
                return raw_label(o, dim)

            writer.writerow(
                {
                    "observation_key": keys[o["id"]],
                    "source_key": keys.get(o.get("source_observation_id"), ""),
                    "joint_F": ", ".join(ctx["joint"].get(sample["id"], [])),
                    "context_review": ctx["event_issues"].get(sample["id"], ""),
                    "specimen_description": specimen.get("description", ""),
                    "sample_notes": sample.get("notes", ""),
                    "specimen_position": specimen.get("position", ""),
                    "specimen_notes": specimen.get("notes", ""),
                    **{"group_" + k: group.get(k, "") for k in ("year", "reference", "authors", "notes")},
                    "group_full_id": full_identifier(group),
                    "group_short_id": short_identifier(group),
                    "group_title": group.get("title", ""),
                    "group_citation": group.get("citation", ""),
                    "group_full_citation": group.get("full_citation", ""),
                    "sample_full_id": full_identifier(sample),
                    "record_type": sample.get("record_type"),
                    **{name: sample.get(name) for name in SAMPLE_COUNTS},
                    "sample_short_id": short_identifier(sample),
                    "material": sample.get("material", ""),
                    "site": sample.get("site", ""),
                    "layer": sample.get("layer", ""),
                    "position": sample.get("position", ""),
                    "specimen_full_id": full_identifier(specimen),
                    "specimen_short_id": short_identifier(specimen),
                    "method": o.get("method", ""),
                    "method_abbreviation": o.get("method_abbreviation", ""),
                    "observed_result": o.get("result", ""),
                    "reference": o.get("reference", ""),
                    "justification": o.get("justification", ""),
                    "T": value("T"),
                    "D": value("D"),
                    "H": value("H"),
                    "in_synthesis": included(sample, o),
                    "exclusion_reason": inclusion_reason(sample, o),
                    **{k: sample.get(k, "") for k in PROVENIENCE},
                    "published_interpretation": o.get("published_interpretation", ""),
                    "role": ROLES[o.get("role", "original")],
                    "source_observation": record_name(p, src, export=True) if src else "",
                    "sample_in_context": sample.get("included_in_context", True),
                    "observation_enabled": active_record(o),
                    **{"sample_" + d: status_text(result, d) for d in STATES},
                    "sample_F": formation_text(result),
                    "sample_informative": result["informative"],
                    "review": describe_sample_conflict(result),
                    "pending": " | ".join(result["pending"].values()),
                }
            )


def export_svg(view, path, title):
    """Render the scene without the UI controls, restoring the active highlight on exit."""

    pinned, hovered = view.pinned, view.hovered
    view.pinned = None
    view.hovered = None
    view.apply_focus()
    try:
        rect = view.scene().sceneRect()
        width, height = round(rect.width()), round(rect.height())
        header_height = SVG_HEADER_HEIGHT
        gen = QSvgGenerator()
        gen.setFileName(str(path))
        gen.setTitle("FireEVA — Archaeological Fire Evidence")
        # gen.setSize(QSize(width, height + header_height))
        # gen.setViewBox(QRect(0, 0, width, height + header_height))
        total_height = height + header_height
        dpi = gen.resolution()
        max_width_px = max(1, int(SVG_MAX_WIDTH_MM * dpi / 25.4))
        scale = min(1.0, max_width_px / width)
        output_width = max(1, round(width * scale))
        output_height = max(1, round(total_height * scale))
        gen.setSize(QSize(output_width, output_height))
        gen.setViewBox(QRect(0, 0, width, total_height))
        
        painter = QPainter(gen)
        if not painter.isActive():
            raise OSError(f"Cannot write SVG to {path}")
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            painter.fillRect(QRectF(0, 0, width, header_height), QColor(COLORS["background"]))
            text = title
            font = AutoFitTitle.fitted_font(text, width, maximum=29)
            painter.setFont(font)
            painter.setPen(QColor(COLORS["text_primary"]))
            painter.drawText(QRectF(25, 7, width - 50, 55), Qt.AlignmentFlag.AlignCenter, text)
            view.scene().render(
                painter, QRectF(0, header_height, width, height), rect, Qt.AspectRatioMode.IgnoreAspectRatio
            )
        finally:
            painter.end()
    finally:
        view.pinned, view.hovered = pinned, hovered
        view.apply_focus()
