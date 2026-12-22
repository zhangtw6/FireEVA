"""State codes and scientific terminology shared by inference, validation and display."""

from __future__ import annotations

STATES = {"T": ("T_N", "T_C"), "D": ("D_E", "D_R", "D_P"), "H": ("H_N", "H_H")}
F_CODES = ("F_N", "F_E", "F_L", "F_H")
C_CODES = ("C_N", "C_E", "C_L", "C_H")
STATE_NAMES = {
    "T_N": "The sample did not experience combustion-related heating.",
    "T_C": "The sample experienced heating caused directly or indirectly by combustion.",
    "D_E": "The sample experienced combustion-related heating outside the defined context and was subsequently moved into it.",
    "D_R": "The sample experienced combustion-related heating within the defined context and was subsequently displaced or reworked within it.",
    "D_P": "The sample experienced combustion-related heating at or immediately adjacent to its recovery position.",
    "H_N": "Hominin activity made no causal contribution to the local combustion event.",
    "H_H": "Hominin activity contributed causally to the local combustion event.",
}
F_NAMES = {
    "F_N": "The sample does not record combustion-related heating.",
    "F_E": "The sample records combustion-related heating outside the defined context and subsequent movement into it.",
    "F_L": "The sample experienced combustion-related heating within the defined context, without causal hominin involvement in the local combustion.",
    "F_H": "The sample experienced combustion-related heating within the defined context, with causal hominin involvement in the local combustion.",
}
C_NAMES = {
    "C_N": "The defined context contains no components recording combustion-related heating.",
    "C_E": "The defined context contains at least one component heated by combustion outside it and subsequently moved into it, but no components recording local combustion-related heating.",
    "C_L": "The defined context contains at least one component recording local combustion-related heating without causal hominin involvement, but no components recording hominin-involved local combustion.",
    "C_H": "The defined context contains at least one component recording local combustion-related heating to which hominin activity contributed causally.",
}


COVERAGE = {
    "F_E": "External input",
    "F_L": "Local fire without hominin involvement",
    "F_H": "Local fire with hominin involvement",
}


PROVENIENCE = {
    "sublayer": "Sublayer",
    "excavation_unit": "Excavation unit",
    "depth_elevation": "Depth / elevation",
    "feature_id": "Feature ID",
    "provenience_notes": "Provenience notes",
    "event_id": "Secure local fire ID",
}
ROLES = {
    "original": "Original observation",
    "negative": "Negative result",
    "reuse": "Reused observation",
    "reinterpretation": "Reinterpretation",
    "missing": "Missing evidence",
}
UNASSESSED = "Not assessed"
NA = "Not applicable"
WAIT = "Pending prerequisite"
REVIEW = "Review required"
FIXED = "Determined"
OPEN = "Unresolved"
LIMITED = "Restricted unresolved"


STATE_LABELS = dict(
    T_N="No combustion heating",
    T_C="Combustion heating",
    D_E="External input",
    D_R="Locally displaced",
    D_P="Primary position",
    H_N="No hominin involvement",
    H_H="Hominin involvement",
)


# Sample reporting scale. Counts describe material, never inferential weights.
SAMPLE_TYPES = {
    "individual": "Individual sample",
    "subset": "Sample subset",
    "assemblage": "Sample assemblage",
}
SAMPLE_COUNTS = {
    "sample_count": "Total count",
    "subset_count": "Subset count",
    "examined_count": "Examined count",
    "positive_count": "Positive count",
}
