"""Design system, palette tokens, and QSS builder for tonytak Control Center v2."""

from __future__ import annotations

from PyQt5.QtGui import QColor, QFont, QPalette
from PyQt5.QtWidgets import QApplication, QWidget

from tonytak_cc.core.interfaces import DARK_PALETTE, LIGHT_PALETTE

FONT_FAMILIES: tuple[str, ...] = (
    "Inter",
    "Segoe UI",
    "Ubuntu",
    "Noto Sans",
    "DejaVu Sans",
)
MONO_FONT_FAMILY = '"JetBrains Mono", "Fira Code", "Ubuntu Mono", "DejaVu Sans Mono", monospace'


def normalize_mode(mode: str | None) -> str:
    """Normalize a theme mode string to 'dark' or 'light'."""
    return "light" if (mode or "").strip().lower() == "light" else "dark"


def get_palette(mode: str = "dark") -> dict[str, str]:
    """Return a copy of the semantic color palette for dark or light mode."""
    source = LIGHT_PALETTE if normalize_mode(mode) == "light" else DARK_PALETTE
    return dict(source)


def hex_to_rgba(color_hex: str, alpha: float) -> str:
    """Convert a #RRGGBB hex string into a CSS rgba(...) string."""
    raw = (color_hex or "#38bdf8").strip().lstrip("#")
    if len(raw) == 3:
        raw = "".join(ch * 2 for ch in raw)
    if len(raw) != 6:
        raw = "38bdf8"
    try:
        r = int(raw[0:2], 16)
        g = int(raw[2:4], 16)
        b = int(raw[4:6], 16)
    except ValueError:
        r, g, b = 56, 189, 248
    clamped = max(0.0, min(1.0, float(alpha)))
    return f"rgba({r}, {g}, {b}, {clamped:.2f})"


def repolish(widget: QWidget) -> None:
    """Force Qt to re-evaluate QSS rules after dynamic property changes."""
    style = widget.style()
    if style is not None:
        style.unpolish(widget)
        style.polish(widget)
    widget.update()


def role_badge_style(color_hex: str, mode: str = "dark") -> str:
    """Return QSS styling for a role pill badge tinted softly with color_hex."""
    is_light = normalize_mode(mode) == "light"
    bg_alpha = 0.14 if is_light else 0.18
    border_alpha = 0.42 if is_light else 0.45
    fg = color_hex if not is_light else QColor(color_hex).darker(125).name()
    bg = hex_to_rgba(color_hex, bg_alpha)
    border = hex_to_rgba(color_hex, border_alpha)
    return (
        f"background-color: {bg};"
        f" color: {fg};"
        f" border: 1px solid {border};"
        " border-radius: 9px;"
        " padding: 2px 8px;"
        " font-size: 11px;"
        " font-weight: 600;"
    )


def status_pill_colors(state: str, mode: str = "dark") -> tuple[str, str, str]:
    """Return (fg, bg, border) colors for an account state pill."""
    p = get_palette(mode)
    is_light = normalize_mode(mode) == "light"
    key = (state or "not_checked").strip().lower()
    if key == "active":
        fg = "#047857" if is_light else "#34d399"
        return (fg, p["success_soft"], p["success"])
    if key == "needs_verification":
        fg = "#b45309" if is_light else "#fbbf24"
        return (fg, p["warning_soft"], p["warning"])
    if key == "not_signed_in":
        fg = "#b91c1c" if is_light else "#f87171"
        return (fg, p["danger_soft"], p["danger"])
    if key == "unlinked_chrome":
        fg = "#0369a1" if is_light else "#38bdf8"
        return (fg, p["accent_soft"], p["accent"])
    if key == "error":
        fg = "#b91c1c" if is_light else "#fca5a5"
        return (fg, p["danger_soft"], p["danger"])
    return (p["text_secondary"], p["bg_elevated"], p["border_strong"])


def tier_badge_colors(tier: str, mode: str = "dark") -> tuple[str, str, str]:
    """Return (fg, bg, border) colors for a subscription tier pill."""
    p = get_palette(mode)
    is_light = normalize_mode(mode) == "light"
    low = (tier or "").lower()
    if any(tok in low for tok in ("paid", "pro", "ultra")):
        fg = "#6d28d9" if is_light else "#c4b5fd"
        return (fg, p["purple_soft"], p["purple"])
    if any(tok in low for tok in ("free", "plus")):
        fg = "#0369a1" if is_light else "#7dd3fc"
        return (fg, p["accent_soft"], p["accent"])
    return (p["text_secondary"], p["bg_elevated"], p["border"])


def squad_accent_color(squad: str, mode: str = "dark") -> str:
    """Return cohesive accent color hex for a squad section."""
    is_light = normalize_mode(mode) == "light"
    low = (squad or "").lower()
    if "commander" in low or "supreme" in low:
        return "#059669" if is_light else "#10b981"
    if "squad 1" in low or "arch" in low:
        return "#0284c7" if is_light else "#38bdf8"
    if "squad 2" in low or "eng" in low:
        return "#7c3aed" if is_light else "#a78bfa"
    if "squad 3" in low or "media" in low:
        return "#d97706" if is_light else "#fbbf24"
    return "#64748b" if is_light else "#94a3b8"


def pill_qss(fg: str, bg: str, border: str, radius: int = 9, pad_v: int = 2, pad_h: int = 8) -> str:
    """Build inline QSS for a crisp pill badge."""
    return (
        f"color: {fg};"
        f" background-color: {bg};"
        f" border: 1px solid {border};"
        f" border-radius: {radius}px;"
        f" padding: {pad_v}px {pad_h}px;"
        " font-size: 11px;"
        " font-weight: 600;"
    )


def build_stylesheet(mode: str = "dark") -> str:
    """Generate the complete application QSS stylesheet for dark or light mode."""
    norm = normalize_mode(mode)
    p = get_palette(norm)
    is_light = norm == "light"

    card_shadow_border = p["border"]
    input_bg = p["bg_surface"] if is_light else "#0e1628"
    code_fg = "#e2e8f0"
    scroll_handle = "#cbd5e1" if is_light else "#334155"
    scroll_hover = "#94a3b8" if is_light else "#475569"
    primary_text = "#ffffff" if is_light else "#06111f"
    selected_card_bg = "#f0f9ff" if is_light else "#132238"
    danger_btn_fg = "#b91c1c" if is_light else "#fca5a5"
    warn_btn_fg = "#92400e" if is_light else "#fde68a"
    success_fg = "#047857" if is_light else "#34d399"
    warn_fg = "#b45309" if is_light else "#fbbf24"
    danger_fg = "#b91c1c" if is_light else "#f87171"
    chip_bg = p["bg_elevated"]
    chip_fg = p["text_secondary"]
    groove_bg = "#e2e8f0" if is_light else "#1f2c42"
    arrow_color = p["text_secondary"]
    font_stack = ", ".join(f'"{f}"' for f in FONT_FAMILIES)

    return f"""
/* --------------------------------------------------------------------------
 * Base Typography & Surfaces
 * -------------------------------------------------------------------------- */
QMainWindow, QDialog {{
    background-color: {p["bg_base"]};
    color: {p["text_primary"]};
    font-family: {font_stack};
    font-size: 13px;
}}

QWidget {{
    color: {p["text_primary"]};
    font-family: {font_stack};
    font-size: 13px;
}}

QWidget#PageRoot, QWidget#ScrollContent {{
    background-color: {p["bg_base"]};
}}

QFrame#HeaderBar {{
    background-color: {p["bg_surface"]};
    border-bottom: 1px solid {p["border"]};
}}

QFrame#NavRail {{
    background-color: {p["bg_surface"]};
    border-right: 1px solid {p["border"]};
}}

QFrame#SubtleDivider {{
    background-color: {p["border"]};
    max-height: 1px;
    min-height: 1px;
    border: none;
}}

/* --------------------------------------------------------------------------
 * Navigation Rail Buttons
 * -------------------------------------------------------------------------- */
QPushButton#NavButton {{
    background-color: transparent;
    color: {p["text_secondary"]};
    border: 1px solid transparent;
    border-radius: 9px;
    padding: 9px 12px;
    text-align: left;
    font-size: 13px;
    font-weight: 500;
}}

QPushButton#NavButton:hover {{
    background-color: {p["bg_elevated"]};
    color: {p["text_primary"]};
}}

QPushButton#NavButton[active="true"] {{
    background-color: {p["accent_soft"]};
    color: {p["accent"]};
    border: 1px solid {hex_to_rgba(p["accent"], 0.35)};
    font-weight: 700;
}}

/* --------------------------------------------------------------------------
 * Labels & Headings
 * -------------------------------------------------------------------------- */
QLabel {{
    background-color: transparent;
}}

QLabel#AppTitle {{
    font-size: 17px;
    font-weight: 700;
    color: {p["text_primary"]};
}}

QLabel#AppSubtitle {{
    font-size: 12px;
    color: {p["text_secondary"]};
}}

QLabel#PageTitle {{
    font-size: 20px;
    font-weight: 700;
    color: {p["text_primary"]};
    letter-spacing: -0.2px;
}}

QLabel#PageSubtitle {{
    font-size: 12px;
    color: {p["text_secondary"]};
}}

QLabel#SectionTitle {{
    font-size: 12px;
    font-weight: 700;
    color: {p["text_primary"]};
    letter-spacing: 0.4px;
}}

QLabel#CardTitle {{
    font-size: 14px;
    font-weight: 700;
    color: {p["text_primary"]};
}}

QLabel#FieldLabel {{
    font-size: 11px;
    font-weight: 700;
    color: {p["text_secondary"]};
    letter-spacing: 0.4px;
}}

QLabel#MutedLabel {{
    font-size: 12px;
    color: {p["text_secondary"]};
}}

QLabel#HintLabel {{
    font-size: 11px;
    color: {p["text_muted"]};
}}

QLabel#WarnHint {{
    font-size: 11px;
    font-weight: 600;
    color: {warn_fg};
}}

QLabel#KpiCaption {{
    font-size: 10px;
    font-weight: 700;
    color: {p["text_muted"]};
    letter-spacing: 0.6px;
}}

QLabel#KpiValue {{
    font-size: 22px;
    font-weight: 800;
    color: {p["text_primary"]};
}}

QLabel#KpiSub {{
    font-size: 11px;
    color: {p["text_secondary"]};
}}

QLabel#QuotaLabel {{
    font-size: 11px;
    font-weight: 600;
    color: {p["text_secondary"]};
}}

QLabel#QuotaValue {{
    font-size: 11px;
    font-weight: 600;
    color: {p["text_primary"]};
}}

QLabel#ChipLabel {{
    background-color: {chip_bg};
    color: {chip_fg};
    border: 1px solid {p["border"]};
    border-radius: 6px;
    padding: 2px 7px;
    font-size: 10px;
    font-weight: 600;
}}

QLabel#BadgePill {{
    border-radius: 9px;
    padding: 2px 9px;
    font-size: 11px;
    font-weight: 600;
    background-color: {p["bg_elevated"]};
    color: {p["text_secondary"]};
    border: 1px solid {p["border"]};
}}

QLabel#BadgePill[tone="info"] {{
    background-color: {p["accent_soft"]};
    color: {p["accent"]};
    border: 1px solid {hex_to_rgba(p["accent"], 0.45)};
}}

QLabel#BadgePill[tone="success"] {{
    background-color: {p["success_soft"]};
    color: {success_fg};
    border: 1px solid {hex_to_rgba(p["success"], 0.45)};
}}

QLabel#BadgePill[tone="warning"] {{
    background-color: {p["warning_soft"]};
    color: {warn_fg};
    border: 1px solid {hex_to_rgba(p["warning"], 0.50)};
}}

QLabel#BadgePill[tone="danger"] {{
    background-color: {p["danger_soft"]};
    color: {danger_fg};
    border: 1px solid {hex_to_rgba(p["danger"], 0.50)};
}}

QLabel#WorkerPill {{
    border-radius: 11px;
    padding: 4px 11px;
    font-size: 11px;
    font-weight: 700;
}}

QLabel#WorkerPill[busy="false"] {{
    background-color: {p["success_soft"]};
    color: {success_fg};
    border: 1px solid {hex_to_rgba(p["success"], 0.5)};
}}

QLabel#WorkerPill[busy="true"] {{
    background-color: {p["warning_soft"]};
    color: {warn_fg};
    border: 1px solid {hex_to_rgba(p["warning"], 0.55)};
}}

/* --------------------------------------------------------------------------
 * Cards & Banners
 * -------------------------------------------------------------------------- */
QFrame#SurfaceCard, QFrame#ToolbarCard, QFrame#SettingsCard, QFrame#WizardCard, QFrame#FooterBar {{
    background-color: {p["bg_surface"]};
    border: 1px solid {card_shadow_border};
    border-radius: 12px;
}}

QFrame#KpiCard {{
    background-color: {p["bg_surface"]};
    border: 1px solid {card_shadow_border};
    border-radius: 11px;
}}

QFrame#KpiCard:hover {{
    border: 1px solid {p["border_strong"]};
}}

QFrame#AccountCard {{
    background-color: {p["bg_surface"]};
    border: 1px solid {card_shadow_border};
    border-radius: 12px;
}}

QFrame#AccountCard:hover {{
    border: 1px solid {p["border_strong"]};
    background-color: {p["bg_hover"] if is_light else "#141e31"};
}}

QFrame#AccountCard[selected="true"] {{
    border: 1.5px solid {p["accent"]};
    background-color: {selected_card_bg};
}}

QFrame#UnlinkedCard {{
    background-color: {p["bg_surface"]};
    border: 1px dashed {hex_to_rgba(p["accent"], 0.55)};
    border-radius: 11px;
}}

QFrame#UnlinkedCard:hover {{
    border: 1px solid {p["accent"]};
    background-color: {p["accent_soft"] if is_light else "#102033"};
}}

QFrame#ModelRowCard {{
    background-color: {p["bg_surface"]};
    border: 1px solid {card_shadow_border};
    border-radius: 11px;
}}

QFrame#ModelRowCard[dirty="true"] {{
    border: 1px solid {hex_to_rgba(p["warning"], 0.65)};
    background-color: {p["warning_soft"] if is_light else "#1b1a14"};
}}

QFrame#ModelRowCard:hover {{
    border: 1px solid {p["border_strong"]};
}}

QFrame#EmptyCard {{
    background-color: {p["bg_surface"]};
    border: 1px dashed {p["border_strong"]};
    border-radius: 12px;
}}

QFrame#SquadHeader {{
    background-color: transparent;
    border: none;
}}

QFrame#VerifyBanner {{
    background-color: {p["warning_soft"]};
    border: 1.5px solid {p["warning"]};
    border-radius: 12px;
}}

QFrame#StatusBanner {{
    border-radius: 9px;
    border: 1px solid {p["border"]};
    background-color: {p["bg_elevated"]};
}}

QFrame#StatusBanner[tone="info"] {{
    background-color: {p["accent_soft"]};
    border: 1px solid {hex_to_rgba(p["accent"], 0.45)};
}}

QFrame#StatusBanner[tone="success"] {{
    background-color: {p["success_soft"]};
    border: 1px solid {hex_to_rgba(p["success"], 0.45)};
}}

QFrame#StatusBanner[tone="warning"] {{
    background-color: {p["warning_soft"]};
    border: 1px solid {hex_to_rgba(p["warning"], 0.55)};
}}

QFrame#StatusBanner[tone="error"] {{
    background-color: {p["danger_soft"]};
    border: 1px solid {hex_to_rgba(p["danger"], 0.55)};
}}

/* --------------------------------------------------------------------------
 * Buttons
 * -------------------------------------------------------------------------- */
QPushButton {{
    background-color: {p["bg_elevated"]};
    color: {p["text_primary"]};
    border: 1px solid {p["border_strong"]};
    border-radius: 8px;
    padding: 7px 14px;
    font-size: 12px;
    font-weight: 600;
}}

QPushButton:hover {{
    background-color: {p["bg_hover"]};
    border: 1px solid {p["accent"]};
}}

QPushButton:pressed {{
    background-color: {p["accent_soft"]};
}}

QPushButton:disabled {{
    background-color: {p["bg_elevated"]};
    color: {p["text_muted"]};
    border: 1px solid {p["border"]};
}}

QPushButton[size="compact"] {{
    padding: 4px 10px;
    font-size: 11px;
    border-radius: 7px;
}}

QPushButton[variant="primary"] {{
    background-color: {p["accent"]};
    color: {primary_text};
    border: 1px solid {p["accent"]};
    font-weight: 700;
}}

QPushButton[variant="primary"]:hover {{
    background-color: {p["accent_hover"]};
    border: 1px solid {p["accent_hover"]};
}}

QPushButton[variant="primary"]:disabled {{
    background-color: {p["bg_elevated"]};
    color: {p["text_muted"]};
    border: 1px solid {p["border"]};
}}

QPushButton[variant="danger"] {{
    background-color: {p["danger_soft"]};
    color: {danger_btn_fg};
    border: 1px solid {hex_to_rgba(p["danger"], 0.6)};
}}

QPushButton[variant="danger"]:hover {{
    background-color: {p["danger"]};
    color: #ffffff;
    border: 1px solid {p["danger"]};
}}

QPushButton[variant="danger"]:disabled {{
    background-color: {p["bg_elevated"]};
    color: {p["text_muted"]};
    border: 1px solid {p["border"]};
}}

QPushButton[variant="warning"] {{
    background-color: {p["warning_soft"]};
    color: {warn_btn_fg};
    border: 1px solid {p["warning"]};
    font-weight: 700;
}}

QPushButton[variant="warning"]:hover {{
    background-color: {p["warning"]};
    color: #0b1120;
}}

QPushButton[variant="ghost"] {{
    background-color: transparent;
    color: {p["text_secondary"]};
    border: 1px solid transparent;
}}

QPushButton[variant="ghost"]:hover {{
    background-color: {p["bg_elevated"]};
    color: {p["text_primary"]};
    border: 1px solid {p["border"]};
}}

QPushButton#SegmentBtn {{
    background-color: {p["bg_elevated"]};
    color: {p["text_secondary"]};
    border: 1px solid {p["border"]};
    border-radius: 8px;
    padding: 7px 16px;
    font-weight: 600;
}}

QPushButton#SegmentBtn:hover {{
    color: {p["text_primary"]};
    border: 1px solid {p["border_strong"]};
}}

QPushButton#SegmentBtn:checked {{
    background-color: {p["accent_soft"]};
    color: {p["accent"]};
    border: 1.5px solid {p["accent"]};
    font-weight: 700;
}}

/* --------------------------------------------------------------------------
 * Progress Bars
 * -------------------------------------------------------------------------- */
QProgressBar#QuotaBar {{
    background-color: {groove_bg};
    border: none;
    border-radius: 3px;
    min-height: 6px;
    max-height: 6px;
    text-align: center;
}}

QProgressBar#QuotaBar::chunk {{
    border-radius: 3px;
    background-color: {p["accent"]};
}}

QProgressBar#QuotaBar[level="high"]::chunk {{
    background-color: {p["success"]};
}}

QProgressBar#QuotaBar[level="mid"]::chunk {{
    background-color: {p["warning"]};
}}

QProgressBar#QuotaBar[level="low"]::chunk {{
    background-color: {p["danger"]};
}}

QProgressBar#QuotaBar[level="muted"]::chunk,
QProgressBar#QuotaBar[level="disabled"]::chunk {{
    background-color: {p["border_strong"]};
}}

QProgressBar#InlineBusyBar {{
    background-color: {groove_bg};
    border: none;
    border-radius: 2px;
    min-height: 4px;
    max-height: 4px;
}}

QProgressBar#InlineBusyBar::chunk {{
    background-color: {p["accent"]};
    border-radius: 2px;
}}

/* --------------------------------------------------------------------------
 * Inputs, ComboBoxes, Lists, Sliders, Checkboxes
 * -------------------------------------------------------------------------- */
QLineEdit, QSpinBox, QTextEdit, QPlainTextEdit {{
    background-color: {input_bg};
    color: {p["text_primary"]};
    border: 1px solid {p["border_strong"]};
    border-radius: 8px;
    padding: 6px 10px;
    selection-background-color: {p["accent"]};
    selection-color: {primary_text};
}}

QLineEdit:hover, QSpinBox:hover, QTextEdit:hover, QPlainTextEdit:hover {{
    border: 1px solid {p["text_muted"]};
}}

QLineEdit:focus, QSpinBox:focus, QTextEdit:focus, QPlainTextEdit:focus {{
    border: 1.5px solid {p["accent"]};
}}

QLineEdit:disabled, QSpinBox:disabled {{
    background-color: {p["bg_elevated"]};
    color: {p["text_muted"]};
    border: 1px solid {p["border"]};
}}

QLineEdit[readonly="true"] {{
    background-color: {p["bg_elevated"]};
    color: {p["text_secondary"]};
    border: 1px solid {p["border"]};
}}

QPlainTextEdit#MonoLog {{
    background-color: {p["code_bg"]};
    color: {code_fg};
    border: 1px solid {p["border"]};
    border-radius: 9px;
    padding: 10px;
    font-family: {MONO_FONT_FAMILY};
    font-size: 12px;
}}

QComboBox {{
    background-color: {input_bg};
    color: {p["text_primary"]};
    border: 1px solid {p["border_strong"]};
    border-radius: 8px;
    padding: 6px 28px 6px 10px;
    min-height: 20px;
}}

QComboBox:hover {{
    border: 1px solid {p["text_muted"]};
}}

QComboBox:focus, QComboBox:on {{
    border: 1.5px solid {p["accent"]};
}}

QComboBox:disabled {{
    background-color: {p["bg_elevated"]};
    color: {p["text_muted"]};
    border: 1px solid {p["border"]};
}}

QComboBox::drop-down {{
    subcontrol-origin: padding;
    subcontrol-position: top right;
    width: 24px;
    border-left: none;
    background-color: transparent;
}}

QComboBox::down-arrow {{
    width: 0px;
    height: 0px;
    border-left: 4px solid transparent;
    border-right: 4px solid transparent;
    border-top: 5px solid {arrow_color};
    margin-right: 6px;
}}

QComboBox QAbstractItemView {{
    background-color: {p["bg_surface"]};
    color: {p["text_primary"]};
    border: 1px solid {p["border_strong"]};
    border-radius: 8px;
    padding: 4px;
    selection-background-color: {p["accent_soft"]};
    selection-color: {p["accent"]};
    outline: 0;
}}

QListWidget {{
    background-color: {input_bg};
    color: {p["text_primary"]};
    border: 1px solid {p["border"]};
    border-radius: 9px;
    padding: 4px;
    outline: 0;
}}

QListWidget::item {{
    padding: 7px 10px;
    border-radius: 7px;
    margin: 1px 0;
}}

QListWidget::item:hover {{
    background-color: {p["bg_elevated"]};
}}

QListWidget::item:selected {{
    background-color: {p["accent_soft"]};
    color: {p["accent"]};
    border: 1px solid {hex_to_rgba(p["accent"], 0.4)};
}}

QCheckBox {{
    color: {p["text_secondary"]};
    spacing: 8px;
    font-size: 12px;
}}

QCheckBox::indicator {{
    width: 16px;
    height: 16px;
    border-radius: 4px;
    border: 1px solid {p["border_strong"]};
    background-color: {input_bg};
}}

QCheckBox::indicator:hover {{
    border: 1px solid {p["accent"]};
}}

QCheckBox::indicator:checked {{
    background-color: {p["accent"]};
    border: 1px solid {p["accent"]};
}}

QSlider::groove:horizontal {{
    height: 5px;
    border-radius: 2px;
    background-color: {groove_bg};
}}

QSlider::sub-page:horizontal {{
    height: 5px;
    border-radius: 2px;
    background-color: {p["accent"]};
}}

QSlider::handle:horizontal {{
    width: 16px;
    height: 16px;
    margin: -6px 0;
    border-radius: 8px;
    background-color: {p["bg_surface"]};
    border: 2px solid {p["accent"]};
}}

QSlider::handle:horizontal:hover {{
    background-color: {p["accent"]};
}}

/* --------------------------------------------------------------------------
 * Tabs, ScrollAreas, ScrollBars, Tooltips
 * -------------------------------------------------------------------------- */
QTabWidget::pane {{
    border: 1px solid {p["border"]};
    border-radius: 10px;
    background-color: {p["bg_base"]};
}}

QTabBar::tab {{
    background-color: {p["bg_surface"]};
    color: {p["text_secondary"]};
    border: 1px solid {p["border"]};
    border-bottom: none;
    border-top-left-radius: 8px;
    border-top-right-radius: 8px;
    padding: 8px 16px;
    margin-right: 4px;
    font-weight: 600;
}}

QTabBar::tab:selected {{
    background-color: {p["bg_elevated"]};
    color: {p["accent"]};
    border-bottom: 2px solid {p["accent"]};
}}

QScrollArea {{
    border: none;
    background-color: transparent;
}}

QScrollBar:vertical {{
    background-color: transparent;
    width: 8px;
    margin: 2px 0;
}}

QScrollBar::handle:vertical {{
    background-color: {scroll_handle};
    border-radius: 4px;
    min-height: 28px;
}}

QScrollBar::handle:vertical:hover {{
    background-color: {scroll_hover};
}}

QScrollBar:horizontal {{
    background-color: transparent;
    height: 8px;
    margin: 0 2px;
}}

QScrollBar::handle:horizontal {{
    background-color: {scroll_handle};
    border-radius: 4px;
    min-width: 28px;
}}

QScrollBar::handle:horizontal:hover {{
    background-color: {scroll_hover};
}}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical,
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical,
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal,
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {{
    width: 0px;
    height: 0px;
    background: none;
}}

QToolTip {{
    background-color: {p["bg_elevated"]};
    color: {p["text_primary"]};
    border: 1px solid {p["border_strong"]};
    border-radius: 6px;
    padding: 5px 8px;
    font-size: 11px;
}}

QMessageBox {{
    background-color: {p["bg_surface"]};
}}
"""


def _build_qpalette(mode: str) -> QPalette:
    """Create a matching Qt QPalette so native popups and dialogs honor the theme."""
    p = get_palette(mode)
    pal = QPalette()
    pal.setColor(QPalette.Window, QColor(p["bg_base"]))
    pal.setColor(QPalette.WindowText, QColor(p["text_primary"]))
    pal.setColor(QPalette.Base, QColor(p["bg_surface"]))
    pal.setColor(QPalette.AlternateBase, QColor(p["bg_elevated"]))
    pal.setColor(QPalette.ToolTipBase, QColor(p["bg_elevated"]))
    pal.setColor(QPalette.ToolTipText, QColor(p["text_primary"]))
    pal.setColor(QPalette.Text, QColor(p["text_primary"]))
    pal.setColor(QPalette.Button, QColor(p["bg_elevated"]))
    pal.setColor(QPalette.ButtonText, QColor(p["text_primary"]))
    pal.setColor(QPalette.BrightText, QColor(p["danger"]))
    pal.setColor(QPalette.Highlight, QColor(p["accent"]))
    pal.setColor(
        QPalette.HighlightedText,
        QColor("#ffffff" if normalize_mode(mode) == "light" else "#06111f"),
    )
    pal.setColor(QPalette.Disabled, QPalette.Text, QColor(p["text_muted"]))
    pal.setColor(QPalette.Disabled, QPalette.ButtonText, QColor(p["text_muted"]))
    pal.setColor(QPalette.Disabled, QPalette.WindowText, QColor(p["text_muted"]))
    return pal


def apply_theme(app: QApplication, mode: str = "dark") -> None:
    """Apply font family, QPalette, and QSS stylesheet to the QApplication."""
    norm = normalize_mode(mode)
    font = QFont(FONT_FAMILIES[0])
    font.setFamilies(list(FONT_FAMILIES))
    font.setPointSize(10)
    app.setFont(font)
    app.setPalette(_build_qpalette(norm))
    app.setStyleSheet(build_stylesheet(norm))
