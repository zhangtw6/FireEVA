"""Central style, window sizing, table and diagram layout settings. Distances are Qt logical units."""

from __future__ import annotations

APP_VERSION = "1.0.1"
FONT_FAMILY = "Arial"
APP_FONT_SIZE = 10
HEADING_Y = 10
HEADING_TITLE_SIZE = 20
HEADING_COUNT_SIZE = 18
SVG_HEADER_HEIGHT = 70
SVG_MAX_WIDTH_MM = 159.0
SIDEBAR_WIDTH = 185
SIDEBAR_CONTAINER_WIDTH = 208
ACTION_HEIGHT = 33
STATUS_MESSAGE_MS = 3200
PICKER_HEIGHT = 375
PICKER_MIN_WIDTH = 440

OVERVIEW_LAYOUT = {
    "max_rows": 24,
    "group_x": 240,
    "group_column_step": 265,
    "group_row_step": 42,
    "sample_column_step": 42,
    "minimum_pitch": 40,
    "column_offset": 8,
    "minimum_span": 700,
    "top": 144,
    "bottom": 45,
    "right": 173,
    "group_sample_gap": 280,
    "sample_formation_gap": 300,
    "formation_hub_gap": 198,
    "hub_context_gap": 195,
    "context_step": 156,
}


# Observation is the spacing baseline. Only Sample and Specimen spacing
# is automatically scaled by node-radius ratio; Group and Method spacing
# remain fixed, while Formation Components inherit Sample positions.
DETAILED_LAYOUT = {
    "default_width": 110,
    "minimum_widths": {"state": 167, "c": 228, "f": 235},
    "column_gaps": {"group": 34, "record": 41, "state": 55, "f": 98},
    "default_gap": 19,
    "node_padding": 65,
    "radii": {
        "group": 22.0,
        "sample": 12.5,
        "specimen": 10.0,
        "formation": 12.5,
        "method": 12.5,
        "observation": 9.0,  # baseline radius
        "hub": 8.5,
        "state": 26.0,
        "context": 35.0,
    },
    "max_rows": {
        "group": 15,
        "sample": 20,
        "specimen": 25,
        "method": 15,
        "observation": 25,
    },
    # Observation pitch (centre-to-centre distance) defines the standard.
    "observation_baseline": {
        "column_step": 30.0,
        "row_step": 28.0,
    },
    # Fixed spacing: these are deliberately not scaled with node radius.
    "fixed_spacing": {
        "group": {"column_step": 230.0, "row_step": 60.0},
        "method": {"column_step": 34.0, "row_step": 34.0},
    },
    # Optional multipliers for the proportional Sample / Specimen spacing.
    "auto_spacing_scale": {
        "sample": {"column": 1.0, "row": 1.0},
        "specimen": {"column": 1.0, "row": 1.0},
    },
    # Vertical margins and the minimum occupied height.
    "canvas": {
        "top": 145.0,
        "minimum_span": 690.0,
        "vertical_padding": 150.0,
        "bottom_padding": 90.0,
    },
    "group_citation": {"width": 165.0, "gap": 6.0, "font_size": 12},
    "state_layout": {
        "offsets": {
            "T_N": -273.0,
            "T_C": -215.0,
            "D_E": -72.0,
            "D_R": -14.0,
            "D_P": 44.0,
            "H_N": 188.0,
            "H_H": 246.0,
        },
        "anchor": 27.0,
        "label_offset": 43.0,
    },
    "context_layout": {
        "row_step": 120.0,
        "anchor": 38.0,
        "label_offset": 45.0,
        "review_label_offset": -298.0,
    },
    "formation_layout": {"state_edge_padding": 2.0, "hub_edge_anchor": 3.0, "state_to_component_gap": 1.0},
    "separator_top": 112.0,
    "separator_bottom": 45.0,
}


# -----------------------------------------------------------------------------
# Diagram color configuration: all node borders and fills are managed here.
# Use HTML hex colors (#RRGGBB). Changing fill colors does not change inference.
# -----------------------------------------------------------------------------
COLORS = {
    # Canvas and text
    "background": "#FFFFFF",
    "text_primary": "#000000",
    "text_secondary": "#000080",
    # Columns 1–5: independent border and fill colors
    "group_border": "#7891B2",  # Study Groups — border
    "group_fill": "#D0DFEC",  # lavender
    "sample_border": "#7891B2",  # Samples — border
    "sample_fill": "#D0DFEC",  # soft peach
    "specimen_border": "#7891B2",  # Specimens — border
    "specimen_fill": "#D0DFEC",  # existing pale cyan-blue
    "method_border": "#7891B2",  # Methods — border
    "method_fill": "#D0DFEC",  # sage green
    "observation_border": "#7891B2",  # Observations — border
    "observation_fill": "#D0DFEC",  # existing blue-gray
    # Column 6: Formation Dimensions — preserve T/D/H color semantics
    "T_border": "#4E86B7",
    "T_fill": "#E0ECF8",
    "D_border": "#9C8A78",
    "D_fill": "#EEE7DF",
    "H_border": "#9367C3",
    "H_fill": "#EDE2F8",
    # Column 7: Sample-level Formation Components — determined by assessment.
    # Fill is the status color with the configured alpha (0–255).
    "F": "#3789B4",  # convergence hub
    "f_resolved": "#42947D",
    "f_resolved_fill": "#A1CABE",
    "f_unresolved": "#F28E2B",
    "f_unresolved_fill": "#F9C795",
    "f_review": "#FF0000",
    "f_review_fill": "#FF8080",
    "f_unassessed": "#B9C2CC",
    "f_unassessed_fill": "#DCE1E6",
    "formation_fill_alpha": 65,
    "formation_focus_alpha": 100,
    # Column 8: Context-level hypotheses — preserve assessment status colors.
    "positive": "#21876F",
    "context_established_fill": "#D5EBE4",
    "C": "#A87541",
    "context_compatible_fill": "#F2E5D6",
    "negative": "#B9C2CC",
    "context_excluded_fill": "#EDF0F3",
    # Review overrides and interaction
    "sample_review_fill": "#F3CBD0",
    "specimen_review_fill": "#F3CBD0",
    "warning": "#C16D2C",
    "warning_fill": "#FFF5EA",
    "focus": "#D64770",
    "line": "#8492A6",
    "provenance": "#748397",
    "heading": "#000000",
    "heading_summary": "#BD3232",
    "heading_line": "#000080",
    "overview_divider": "#D3DFEF",
    "detail_divider": "#DFE6EF",
    "overlay_border": "#D9E2EE",
    "picker_detail": "#62748B",
    "picker_label": "#1D364E",
}


SEVERITY_COLORS = {"Error": "#BD3232", "Warning": "#9F6207", "Information": "#396492"}


WINDOW_SIZES = {
    "study_group": (1090, 745),
    "sample": (720, 650),
    "specimen": (610, 430),
    "observation": (940, 850),
    "data_manager": (1360, 810),
    "evidence_browser": (1280, 700),
    "assessment_report": (1080, 710),
    "node_ordering": (650, 740),
    "definitions": (790, 680),
    "project_settings": (770, 700),
    "main_window": (1560, 900),
}

WINDOW_MARGINS = {
    "study_group": (30, 65),
    "sample": (30, 65),
    "observation": (40, 70),
    "data_manager": (36, 66),
    "evidence_browser": (30, 65),
    "assessment_report": (30, 65),
    "project_settings": (30, 65),
    "main_window": (40, 70),
}


TABLE_WIDTHS = {
    "Type": 112,
    "Count": 88,
    "Study group": 160,
    "Citation": 225,
    "Sample": 151,
    "Sample ID": 242,
    "Specimen": 112,
    "Specimen ID": 210,
    "T": 103,
    "D": 105,
    "H": 103,
    "Included": 83,
    "Method": 140,
    "Material": 165,
    "Assessment": 270,
    "Samples": 93,
    "Specimens": 100,
    "Observations": 122,
    "Methods": 98,
    "In context": 92,
    "Joint F": 160,
    "Study": 152,
    "Severity": 100,
    "Object": 275,
}


STYLES = {
    "picker":"""
        QFrame#lookup{
            background:white;
            border:1px solid #A9BBD0;
        }
        QListWidget{
            border:0;
            background:white;
            color:#1D364E;
            selection-background-color:#335D99;
            selection-color:white;
        }
        
        QLineEdit{padding:5px}
    """,

    "form_section": """
        QGroupBox{
            font-weight:600;
            color:#294969;
            border:1px solid #D5DFEB;
            border-radius:6px;
            margin-top:10px;
            padding:9px 5px 4px
        }
        QGroupBox::title{
            subcontrol-origin:margin;
            left:10px;
            padding:0 5px
        }
    """,

    "specimen_readout": "color:#46617F",

    "prerequisite": "color:#86530b;padding:4px;",

    "canvas": "border:1px solid #DCE5F0;border-radius:8px;",

    "table": """
        QTableWidget{
            background:white;
            alternate-background-color:#F3F7FB;
            color:#223950;
            selection-background-color:#365E97;
            selection-color:white;
            border:1px solid #D8E0EC
        }
        QHeaderView::section{
            padding:6px 3px;
            background:#E5EDF6;
            color:#324B69;
            border:none;
            border-right:1px solid white;
            font-weight:600
        }
    """,

    "evidence_header": """
        font-size:13px;
        font-weight:600;
        color:#294360;
        padding:7px;
    """,

    "sample_label": """
        font-weight:600;
        color:#344C68;
        padding-top:6px;
    """,

    "order_help": """
        background:#F1F6FC;
        color:#405875;
        padding:10px;
        border-radius:5px;
    """,

    "order_caption": "color:#66798E;",

    "project_title": """
        color:#24364B;
        background:transparent;
        border:none;
    """,

    "tab_label": "background:transparent",

    "rail": "QWidget{background:#F2F6FC;}",

    "rail_heading": """
        font-size:10px;
        font-weight:700;
        color:#000000;
        padding:8px 5px 2px;
    """,

    "rail_button": """
        QPushButton{
            background:white;
            color:#000000;
            border:1px solid #D4DFED;
            border-radius:6px;
            text-align:left;
            padding-left:11px;
        }
        QPushButton:hover{
            background:#E6F0FF;
            border-color:#A2BCE5;
        }
        QPushButton:pressed{
            background:#D6E5FB;
        }
        QPushButton:disabled{
            color:#98A9BD;
            background:#F7F9FD;
        }
    """,

    "start_page": """
        background:#F8FAFE;
        color:#000000;
    """,

    "brand": """
        font-size:40px;
        font-weight:700;
        color:#000000;
    """,

    "tagline": """
        font-size:16px;
        color:#000000;
    """,

    "start_heading": """
        font-weight:600;
        font-size:19px;
    """,

    "start_prompt": """
        font-size:14px;
        color:#000000;
    """,

    "start_primary": """
        QPushButton{
            padding:10px 22px;
            border:1px solid #AEC3DE;
            border-radius:6px;
            background:#365F97;
            color:white;
        }
        QPushButton:hover{
            background:#4878B6;
            color:white
        }
    """,

    "start_secondary": """
        QPushButton{
            padding:10px 22px;
            border:1px solid #AEC3DE;
            border-radius:6px;
            background:white;
            color:black;
        }
        QPushButton:hover{
            background:#4878B6;
            color:white
        }
    """,

    "chart_page": "background:#F8FAFD",

    "view_button": """
        QPushButton{
            font-size:13px;
            font-weight:600;
            padding:0 14px;
            border:1px solid #C1D0E2;
            border-top-SIDE-radius:6px;
            border-bottom-SIDE-radius:6px;
            background:white;
            color:#395775;
        }
        QPushButton:hover{background:#E7EFF9;}
        QPushButton:checked{
            background:#365F97;
            color:white;
            border-color:#365F97;
        }
    """,
}
