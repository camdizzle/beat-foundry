"""Colour themes and the application style sheet.

`apply(name)` switches the whole application: it rebinds the module-level
colour names (read at paint time by the custom widgets) and rebuilds QSS.
"""

_COMMON_INST = {"snare": "#f2d36b", "sidestick": "#d9c08a", "hihat": "#7fd1c7", "openhat": "#59b8e0",
                "ride": "#8aa8f0", "crash": "#c79bf2", "tom1": "#f08a6c", "tom2": "#e8705f", "floortom": "#d85a5a"}

THEMES = {
    "Midnight Blue": dict(
        BG="#0a111e", PANEL="#101a2c", RAISED="#19263d", LINE="#263655", LINE_DIM="#1b2740",
        TEXT="#e6eefb", DIM="#8a9bb8", DISABLED="#4d5c78",
        ACCENT="#5db8ff", ACCENT_HI="#9bd4ff", ACCENT_DIM="#27425f", ON_ACCENT="#06121f",
        LANE_A="#0f192b", LANE_B="#122035", WAVE_BG="#0c1a36", WAVE="#8ccfff", WAVE_TINT=0,
        KEYS_BG="#0e1b2d", CHORD_BG="#12243a", KEYS_COLOR="#7ee0c0", KICK="#c9d6ff",
        SECTION_COLORS={"intro": "#7f8fb5", "verse": "#3fb5a8", "prechorus": "#8b93f5", "chorus": "#5db8ff",
                        "bridge": "#c78bf0", "solo": "#f0c75e", "break": "#34425e", "outro": "#7fa6c9"}),
    "Ember": dict(
        BG="#121110", PANEL="#1b1917", RAISED="#262320", LINE="#35302b", LINE_DIM="#2a2622",
        TEXT="#efe8de", DIM="#9b9085", DISABLED="#5d554d",
        ACCENT="#ff7a1a", ACCENT_HI="#ffa64d", ACCENT_DIM="#5a3a1e", ON_ACCENT="#1a0f05",
        LANE_A="#181614", LANE_B="#1c1a17", WAVE_BG="#171513", WAVE="", WAVE_TINT=20,
        KEYS_BG="#171a17", CHORD_BG="#1d2620", KEYS_COLOR="#74d99f", KICK="#ff7a1a",
        SECTION_COLORS={"intro": "#6f86a6", "verse": "#3fa7a3", "prechorus": "#9a82d6", "chorus": "#ff7a1a",
                        "bridge": "#e0607e", "solo": "#e3b63c", "break": "#4b4641", "outro": "#86a866"}),
    "Graphite": dict(
        BG="#121314", PANEL="#1a1c1e", RAISED="#25282b", LINE="#353a3f", LINE_DIM="#2a2e32",
        TEXT="#eceff1", DIM="#949ba3", DISABLED="#555b62",
        ACCENT="#38c6b4", ACCENT_HI="#7fe3d6", ACCENT_DIM="#1f4a45", ON_ACCENT="#04130f",
        LANE_A="#17191b", LANE_B="#1b1d20", WAVE_BG="#151719", WAVE="#c9d1d9", WAVE_TINT=0,
        KEYS_BG="#161a19", CHORD_BG="#1b2423", KEYS_COLOR="#7fe3d6", KICK="#e6e9ec",
        SECTION_COLORS={"intro": "#7b8794", "verse": "#38c6b4", "prechorus": "#8f9bf0", "chorus": "#f2b84b",
                        "bridge": "#e07a9a", "solo": "#c9d1d9", "break": "#3a3f45", "outro": "#8fb07a"}),
    "Violet Dusk": dict(
        BG="#120f1c", PANEL="#1a1628", RAISED="#261f39", LINE="#382e52", LINE_DIM="#2a2240",
        TEXT="#efeafb", DIM="#9c92b8", DISABLED="#5a5175",
        ACCENT="#b08cff", ACCENT_HI="#d2bdff", ACCENT_DIM="#3f3166", ON_ACCENT="#120a24",
        LANE_A="#171325", LANE_B="#1b172b", WAVE_BG="#18122c", WAVE="#cdb8ff", WAVE_TINT=0,
        KEYS_BG="#161a26", CHORD_BG="#1c2233", KEYS_COLOR="#7fd6e0", KICK="#f0b6e0",
        SECTION_COLORS={"intro": "#8a86b0", "verse": "#5fb7c9", "prechorus": "#8f93f5", "chorus": "#b08cff",
                        "bridge": "#f08ab4", "solo": "#f0c75e", "break": "#3b3354", "outro": "#86b09a"}),
}
DEFAULT_THEME = "Midnight Blue"
RECORD = "#e5484d"
ON_SECTION = "#0b0f16"        # text on the coloured section blocks
CURRENT = DEFAULT_THEME

_QSS = """
* {{ color: {TEXT}; font-size: 13px; }}
QMainWindow, QDialog {{ background: {BG}; }}
QWidget#panel {{ background: {PANEL}; border: 1px solid {LINE}; border-radius: 10px; }}
QWidget#topbar {{ background: {PANEL}; border-bottom: 1px solid {LINE}; }}
QLabel#brand {{ font-size: 17px; font-weight: 800; letter-spacing: 3px; color: {TEXT}; }}
QLabel#brand2 {{ font-size: 17px; font-weight: 800; letter-spacing: 3px; color: {ACCENT}; }}
QLabel#h {{ font-size: 11px; font-weight: 700; letter-spacing: 2px; color: {DIM}; }}
QLabel#dim {{ color: {DIM}; font-size: 12px; }}
QLabel#big {{ font-size: 20px; font-weight: 700; font-family: Consolas, Menlo, monospace; }}
QLabel#val {{ color: {ACCENT_HI}; font-size: 12px; }}
QPushButton {{ background: {RAISED}; border: 1px solid {LINE}; border-radius: 7px;
               padding: 7px 13px; font-weight: 600; }}
QPushButton:hover {{ border-color: {ACCENT}; }}
QPushButton:pressed {{ background: {LINE}; }}
QPushButton:disabled {{ color: {DISABLED}; border-color: {LINE_DIM}; }}
QPushButton#primary {{ background: {ACCENT}; color: {ON_ACCENT}; border: none; }}
QPushButton#primary:hover {{ background: {ACCENT_HI}; }}
QPushButton#primary:disabled {{ background: {ACCENT_DIM}; color: {ON_ACCENT}; }}
QPushButton#round {{ border-radius: 19px; padding: 0; min-width: 38px; min-height: 38px; }}
QPushButton#play {{ border-radius: 23px; padding: 0; min-width: 46px; min-height: 46px;
                    background: {ACCENT}; border: none; }}
QPushButton#play:hover {{ background: {ACCENT_HI}; }}
QPushButton#play:disabled {{ background: {ACCENT_DIM}; }}
QPushButton#tiny, QPushButton#solo {{ padding: 3px 0; min-width: 24px; font-size: 11px; border-radius: 5px; }}
QPushButton#tiny:checked {{ background: {ACCENT}; color: {ON_ACCENT}; border-color: {ACCENT}; }}
QPushButton#solo:checked {{ background: #f2d36b; color: #1a1505; border-color: #f2d36b; }}
QComboBox {{ background: {RAISED}; border: 1px solid {LINE}; border-radius: 7px; padding: 6px 10px; }}
QComboBox:hover {{ border-color: {ACCENT}; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox QAbstractItemView {{ background: {RAISED}; border: 1px solid {LINE};
                               selection-background-color: {ACCENT}; selection-color: {ON_ACCENT}; outline: none; }}
QSlider::groove:horizontal {{ height: 4px; background: {LINE}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {ACCENT}; border-radius: 2px; }}
QSlider::handle:horizontal {{ width: 14px; height: 14px; margin: -6px 0; border-radius: 7px; background: {TEXT}; }}
QSlider::handle:horizontal:hover {{ background: {ACCENT_HI}; }}
QSlider::groove:vertical {{ width: 4px; background: {LINE}; border-radius: 2px; }}
QSlider::add-page:vertical {{ background: {ACCENT}; border-radius: 2px; }}
QSlider::handle:vertical {{ height: 22px; width: 16px; margin: 0 -7px; border-radius: 4px;
                            background: {TEXT}; border: 1px solid #000; }}
QCheckBox {{ spacing: 8px; }}
QCheckBox::indicator {{ width: 16px; height: 16px; border-radius: 4px; border: 1px solid {LINE}; background: {RAISED}; }}
QCheckBox::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; }}
QMenu {{ background: {RAISED}; border: 1px solid {LINE}; padding: 5px; }}
QMenu::item {{ padding: 6px 22px; border-radius: 5px; }}
QMenu::item:selected {{ background: {ACCENT}; color: {ON_ACCENT}; }}
QMenu::separator {{ height: 1px; background: {LINE}; margin: 5px 8px; }}
QScrollBar:horizontal {{ height: 12px; background: {BG}; }}
QScrollBar::handle:horizontal {{ background: {LINE}; border-radius: 5px; min-width: 40px; margin: 2px; }}
QScrollBar::handle:horizontal:hover {{ background: {DIM}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar:vertical {{ width: 10px; background: transparent; }}
QScrollBar::handle:vertical {{ background: {LINE}; border-radius: 4px; min-height: 30px; margin: 2px; }}
QProgressBar {{ background: {RAISED}; border: none; border-radius: 4px; height: 8px; text-align: center; color: transparent; }}
QProgressBar::chunk {{ background: {ACCENT}; border-radius: 4px; }}
QToolTip {{ background: {RAISED}; color: {TEXT}; border: 1px solid {LINE}; padding: 5px; }}
QStatusBar {{ background: {PANEL}; color: {DIM}; border-top: 1px solid {LINE}; }}
QStatusBar QLabel {{ color: {DIM}; font-size: 12px; }}
QLineEdit {{ background: {RAISED}; border: 1px solid {LINE}; border-radius: 7px; padding: 6px 9px; }}
QScrollArea {{ border: none; background: transparent; }}
QSlider#pan::sub-page:horizontal {{ background: {LINE}; }}
QFrame#sep {{ background: {LINE}; }}
QComboBox#mini {{ padding: 3px 9px; font-size: 12px; }}
QPushButton#sechead {{ background: transparent; border: none; border-bottom: 1px solid {LINE}; border-radius: 0;
                       padding: 6px 0 7px 0; text-align: left; font-size: 11px; font-weight: 700;
                       letter-spacing: 1px; color: {DIM}; }}
QPushButton#sechead:hover {{ color: {ACCENT_HI}; border-bottom-color: {ACCENT}; }}
QPushButton#mini {{ padding: 2px 10px; font-size: 11px; border-radius: 5px; }}
"""


def apply(name: str = DEFAULT_THEME) -> str:
    """Make `name` the active theme. Returns the theme actually applied."""
    global CURRENT, QSS, INST_COLORS
    if name not in THEMES:
        name = DEFAULT_THEME
    pal = THEMES[name]
    g = globals()
    for k, v in pal.items():
        g[k] = v
    INST_COLORS = {"kick": pal["KICK"], **_COMMON_INST}
    QSS = _QSS.format(**{k: v for k, v in pal.items() if isinstance(v, str)})
    CURRENT = name
    return name


apply(DEFAULT_THEME)
