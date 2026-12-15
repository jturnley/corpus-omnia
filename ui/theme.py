"""Colours and the style sheet. Light or dark follows Windows' app mode."""
import tempfile
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QPalette
from PySide6.QtWidgets import QApplication

# Imperial crimson and gold, after the logo. accent: crimson, for filled controls (buttons, toggles, chosen
# segments); accent_ink: an accent for text and links that stays readable (crimson on parchment, gold on the dark
# background); gold: rules, underlines, focus and the progress bar.
LIGHT = {
    "bg": "#f6f1e6", "side": "#ece3cf", "card": "#fffcf5", "border": "#dccdae", "text": "#2a1b17",
    "muted": "#6e5c50", "accent": "#9b1b1f", "accent_hover": "#7e1317", "accent_text": "#fff8ea",
    "accent_ink": "#8e1a1e", "gold": "#b08a2e",
    "ok": "#2e7d4a", "warn": "#a35f00", "bad": "#c4362b", "field": "#fffdf8", "hover": "#e7dbc0",
    "selected": "#f1dcd4", "track": "#cbbb98", "banner_bad": "#fbe2dc", "banner_info": "#f5ebcf",
    "log": "#fbf7ee",
}
DARK = {
    "bg": "#1a1214", "side": "#130d0e", "card": "#241a1c", "border": "#40302c", "text": "#f2e7d5",
    "muted": "#b29f8b", "accent": "#a8232a", "accent_hover": "#c02d34", "accent_text": "#fff3dc",
    "accent_ink": "#d9b45a", "gold": "#c9a347",
    "ok": "#5cc98a", "warn": "#e9b44c", "bad": "#ff7a6e", "field": "#1e1517", "hover": "#33252a",
    "selected": "#3b1e23", "track": "#4f3e39", "banner_bad": "#3e1d20", "banner_info": "#33291a",
    "log": "#1e1517",
}

C = dict(LIGHT)      # the active colours; widgets read this


def is_dark(app):
    try:
        return app.styleHints().colorScheme() == Qt.ColorScheme.Dark
    except AttributeError:          # Qt before 6.5
        return False


def apply(app: QApplication):
    C.clear()
    C.update(DARK if is_dark(app) else LIGHT)
    app.setStyle("Fusion")
    pal = QPalette()
    for role, key in ((QPalette.Window, "bg"), (QPalette.Base, "field"), (QPalette.AlternateBase, "card"),
                      (QPalette.Text, "text"), (QPalette.WindowText, "text"), (QPalette.Button, "card"),
                      (QPalette.ButtonText, "text"), (QPalette.Highlight, "accent"),
                      (QPalette.HighlightedText, "accent_text"), (QPalette.ToolTipBase, "card"),
                      (QPalette.ToolTipText, "text"), (QPalette.PlaceholderText, "muted"),
                      (QPalette.Link, "accent_ink")):
        pal.setColor(role, QColor(C[key]))
    pal.setColor(QPalette.Disabled, QPalette.Text, QColor(C["muted"]))
    pal.setColor(QPalette.Disabled, QPalette.WindowText, QColor(C["muted"]))
    pal.setColor(QPalette.Disabled, QPalette.ButtonText, QColor(C["muted"]))
    app.setPalette(pal)
    f = QFont()
    f.setFamilies(["Segoe UI Variable Text", "Segoe UI", "Arial"])
    f.setPointSizeF(10)
    app.setFont(f)
    app.setStyleSheet(QSS.format(**C, check=_check_mark(C["accent_text"])))


def _check_mark(colour):
    """A check mark in `colour` as an SVG file, for ticked check boxes (a style sheet takes images by path)."""
    path = Path(tempfile.gettempdir()) / f"corpus_omnia_check_{colour.lstrip('#')}.svg"
    if not path.is_file():
        path.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="14" height="14" viewBox="0 0 14 14">'
                        f'<path d="M3 7.2l2.6 2.6L11 4.4" fill="none" stroke="{colour}" stroke-width="2" '
                        'stroke-linecap="round" stroke-linejoin="round"/></svg>', encoding="utf-8")
    return path.as_posix()


QSS = """
QCheckBox::indicator, QListView::indicator {{ width: 14px; height: 14px; border: 1px solid {muted};
    border-radius: 3px; background: {field}; }}
QCheckBox::indicator:hover, QListView::indicator:hover {{ border-color: {gold}; }}
QCheckBox::indicator:checked, QListView::indicator:checked {{ background: {accent}; border-color: {accent};
    image: url("{check}"); }}
QCheckBox::indicator:disabled {{ border-color: {border}; background: transparent; }}
QWidget {{ color: {text}; }}
QMainWindow, #content {{ background: {bg}; }}
#sidebar {{ background: {side}; border-right: 1px solid {border}; }}
QTabWidget#tabs::pane {{ border: none; }}
QTabWidget#tabs > QTabBar {{ background: {side}; border-bottom: 1px solid {gold}; }}
QTabWidget#tabs > QTabBar::tab {{
    background: {side}; color: {muted}; border: none; border-bottom: 2px solid transparent;
    padding: 10px 22px; font-size: 10.5pt; font-weight: 600;
}}
QTabWidget#tabs > QTabBar::tab:hover {{ color: {text}; background: {hover}; }}
QTabWidget#tabs > QTabBar::tab:selected {{ color: {accent_ink}; border-bottom: 3px solid {gold}; background: {bg}; }}
#appName {{ font-size: 15pt; font-weight: 600; color: {accent_ink}; }}
#appVersion, .muted, QLabel[muted="true"] {{ color: {muted}; }}
#pageTitle {{ font-size: 20pt; font-weight: 600; color: {accent_ink}; }}
#pageSubtitle {{ color: {muted}; font-size: 10.5pt; }}

QPushButton#nav {{
    text-align: left; padding: 9px 14px 9px 11px; border: none; border-left: 3px solid transparent; border-radius: 8px;
    font-size: 10.5pt; background: transparent;
}}
QPushButton#nav:hover {{ background: {hover}; }}
QPushButton#nav:checked {{ background: {selected}; color: {accent_ink}; font-weight: 600; border-left: 3px solid {gold};
    border-top-left-radius: 0; border-bottom-left-radius: 0; }}

QFrame#card {{ background: {card}; border: 1px solid {border}; border-radius: 12px; }}
#cardTitle {{ font-size: 12pt; font-weight: 600; }}
#rowTitle {{ font-weight: 600; }}
#rowNote {{ color: {warn}; }}

QFrame#bannerBad {{ background: {banner_bad}; border: 1px solid {bad}; border-radius: 10px; }}
QFrame#bannerInfo {{ background: {banner_info}; border: 1px solid {gold}; border-radius: 10px; }}

QLineEdit, QComboBox, QSpinBox {{
    background: {field}; border: 1px solid {border}; border-radius: 7px; padding: 6px 9px; min-height: 20px;
    selection-background-color: {accent}; selection-color: {accent_text};
}}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus {{ border: 1px solid {gold}; }}
QLineEdit:disabled, QComboBox:disabled {{ color: {muted}; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox QAbstractItemView {{ background: {card}; border: 1px solid {border}; selection-background-color: {selected};
    selection-color: {text}; outline: none; }}

QPushButton {{
    background: {card}; border: 1px solid {border}; border-radius: 7px; padding: 7px 14px;
}}
QPushButton:hover {{ background: {hover}; }}
QPushButton:disabled {{ color: {muted}; }}
QPushButton#primary {{
    background: {accent}; color: {accent_text}; border: 1px solid {gold}; font-weight: 600; padding: 10px 26px;
    font-size: 11pt;
}}
QPushButton#primary:hover {{ background: {accent_hover}; }}
QPushButton#primary:disabled {{ background: {track}; color: {muted}; border-color: {track}; }}
QPushButton#link {{ border: none; background: transparent; color: {accent_ink}; padding: 2px 4px; }}
QPushButton#link:hover {{ text-decoration: underline; }}
QPushButton#segment {{ border-radius: 0; padding: 7px 16px; border-left: none; }}
QPushButton#segment:checked {{ background: {accent}; color: {accent_text}; border-color: {gold}; }}
QPushButton#segmentLeft {{ border-top-right-radius: 0; border-bottom-right-radius: 0; padding: 7px 16px; }}
QPushButton#segmentRight {{ border-top-left-radius: 0; border-bottom-left-radius: 0; padding: 7px 16px;
    border-left: none; }}
QPushButton#segmentLeft:checked, QPushButton#segmentRight:checked {{
    background: {accent}; color: {accent_text}; border-color: {gold}; }}

QPlainTextEdit#log {{
    background: {log}; border: 1px solid {border}; border-radius: 8px; padding: 6px;
    font-family: "Cascadia Mono", Consolas, monospace; font-size: 9pt;
}}
QProgressBar {{ background: {track}; border: none; border-radius: 3px; max-height: 6px; min-height: 6px; }}
QProgressBar::chunk {{ background: qlineargradient(x1: 0, y1: 0, x2: 1, y2: 0, stop: 0 {accent}, stop: 1 {gold});
    border-radius: 3px; }}

QScrollArea {{ border: none; background: transparent; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {track}; border-radius: 4px; min-height: 30px; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QToolTip {{ background: {card}; color: {text}; border: 1px solid {gold}; padding: 5px; }}
"""
