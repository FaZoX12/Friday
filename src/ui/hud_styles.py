"""HUD Styles — Design System J.A.R.V.I.S.

Constantes centralisées : palette néon cyan/bleu, polices tech, QSS global.
Toute l'interface HUD pioche ici pour garantir la cohérence visuelle.
"""

# ========================== PALETTE ==========================

BG_BLACK = "#000000"
BG_DARK = "#050A10"
BG_PANEL = "#0A1018"
BG_PANEL_HOVER = "#0D1825"
BG_BUTTON = "#0A1520"
BG_BUTTON_HOVER = "#0D2030"

CYAN_NEON = "#00F0FF"
CYAN_BRIGHT = "#00DFEF"
CYAN_DIM = "#0A3A4A"
CYAN_BORDER = "#1A4A5A"
CYAN_GLOW = "#00F0FF"

BLUE_ACCENT = "#1E90FF"
BLUE_DIM = "#0A2040"

ORANGE_ACCENT = "#FF6B00"
ORANGE_BG = "#2A1500"

GREEN_ACCENT = "#00FF88"
GREEN_BG = "#002A15"

RED_ALERT = "#FF0040"
RED_BG = "#2A0010"

TEXT_PRIMARY = "#E0E8F0"
TEXT_SECONDARY = "#8090A0"
TEXT_DIM = "#405060"
TEXT_LIGHT = "#FFFFFF"

# ========================== FONTS ==========================

FONT_FAMILY_MONO = "Consolas"
FONT_FAMILY_UI = "Segoe UI"

FONT_SIZE_CLOCK = 42
FONT_SIZE_TITLE = 15
FONT_SIZE_SECTION = 11
FONT_SIZE_BUTTON = 11
FONT_SIZE_LABEL = 10
FONT_SIZE_STATUS = 13
FONT_SIZE_SMALL = 9

# ========================== QSS (Qt Style Sheets) ==========================

GLOBAL_QSS = f"""
QMainWindow, QWidget {{
    background-color: {BG_BLACK};
    color: {TEXT_PRIMARY};
    font-family: '{FONT_FAMILY_UI}';
    font-size: {FONT_SIZE_BUTTON}px;
}}

QLabel {{
    color: {TEXT_PRIMARY};
    background: transparent;
}}

QFrame {{
    background: transparent;
    border: none;
}}

QPushButton {{
    background-color: {BG_BUTTON};
    color: {TEXT_SECONDARY};
    border: 1px solid {CYAN_DIM};
    border-radius: 6px;
    padding: 8px 14px;
    text-align: left;
    font-size: {FONT_SIZE_BUTTON}px;
    font-family: '{FONT_FAMILY_UI}';
}}

QPushButton:hover {{
    background-color: {BG_BUTTON_HOVER};
    border-color: {CYAN_NEON};
    color: {CYAN_NEON};
}}

QPushButton:pressed {{
    background-color: {CYAN_DIM};
    border-color: {CYAN_BRIGHT};
}}

QScrollArea {{
    border: none;
    background: transparent;
}}

QScrollBar:vertical {{
    background: {BG_PANEL};
    width: 6px;
    border: none;
    border-radius: 3px;
}}

QScrollBar::handle:vertical {{
    background: {CYAN_DIM};
    border-radius: 3px;
    min-height: 30px;
}}

QScrollBar::handle:vertical:hover {{
    background: {CYAN_NEON};
}}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0px;
}}
"""

# ========================== BUTTON VARIANTS ==========================

BUTTON_ACTIVE_ORANGE = f"""
    QPushButton {{
        background-color: {ORANGE_BG};
        border: 1px solid {ORANGE_ACCENT};
        color: {ORANGE_ACCENT};
    }}
    QPushButton:hover {{
        background-color: #3A2000;
        border-color: #FF8800;
        color: #FF8800;
    }}
"""

BUTTON_ACTIVE_GREEN = f"""
    QPushButton {{
        background-color: {GREEN_BG};
        border: 1px solid {GREEN_ACCENT};
        color: {GREEN_ACCENT};
    }}
    QPushButton:hover {{
        background-color: #004020;
        border-color: #00FFaa;
        color: #00FFaa;
    }}
"""

BUTTON_DANGER = f"""
    QPushButton {{
        background-color: {RED_BG};
        border: 1px solid {RED_ALERT};
        color: {RED_ALERT};
    }}
    QPushButton:hover {{
        background-color: #3A0015;
        border-color: #FF3366;
        color: #FF3366;
    }}
"""

# ========================== COMPONENT-SPECIFIC STYLES ==========================

TELEMETRY_BOX = f"""
    QFrame {{
        background-color: rgba(5, 15, 25, 200);
        border: 1px solid {CYAN_DIM};
        border-radius: 8px;
    }}
"""

SIDE_PANEL_BG = f"""
    QFrame {{
        background-color: rgba(8, 14, 22, 230);
        border-right: 1px solid {CYAN_DIM};
    }}
"""

SECTION_LABEL = f"""
    QLabel {{
        color: {CYAN_NEON};
        font-size: {FONT_SIZE_SECTION}px;
        font-family: '{FONT_FAMILY_MONO}';
        font-weight: bold;
        padding: 4px 0px;
    }}
"""

STATUS_TEXT = f"""
    QLabel {{
        color: {CYAN_NEON};
        font-size: {FONT_SIZE_STATUS}px;
        font-family: '{FONT_FAMILY_MONO}';
    }}
"""

VERSION_LABEL = f"""
    QLabel {{
        color: {TEXT_DIM};
        font-size: {FONT_SIZE_SMALL}px;
        font-family: '{FONT_FAMILY_MONO}';
    }}
"""