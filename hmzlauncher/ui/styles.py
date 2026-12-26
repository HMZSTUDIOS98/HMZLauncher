"""Authentic Legacy Launcher smoked-glass QSS theme + HMZ Purple accents."""

from PyQt6.QtGui import QColor, QPalette


def build_dark_palette() -> QPalette:
    """Create a complete dark QPalette matching Legacy Launcher's Darcula/smoked gray palette."""
    p = QPalette()
    p.setColor(QPalette.ColorRole.Window, QColor("#26292c"))
    p.setColor(QPalette.ColorRole.WindowText, QColor("#e6eaee"))
    p.setColor(QPalette.ColorRole.Base, QColor("#1f2225"))
    p.setColor(QPalette.ColorRole.AlternateBase, QColor("#2c3034"))
    p.setColor(QPalette.ColorRole.ToolTipBase, QColor("#26292c"))
    p.setColor(QPalette.ColorRole.ToolTipText, QColor("#f0f3f6"))
    p.setColor(QPalette.ColorRole.Text, QColor("#e6eaee"))
    p.setColor(QPalette.ColorRole.Button, QColor("#4a4e52"))
    p.setColor(QPalette.ColorRole.ButtonText, QColor("#f0f3f6"))
    p.setColor(QPalette.ColorRole.BrightText, QColor("#ffffff"))
    p.setColor(QPalette.ColorRole.Link, QColor("#c084fc"))
    p.setColor(QPalette.ColorRole.Highlight, QColor("#9c27b0"))
    p.setColor(QPalette.ColorRole.HighlightedText, QColor("#ffffff"))
    p.setColor(QPalette.ColorRole.PlaceholderText, QColor("#9aa0a6"))

    p.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.WindowText, QColor("#7a8086"))
    p.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text, QColor("#7a8086"))
    p.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.ButtonText, QColor("#7a8086"))
    return p


DARK_STYLESHEET = """
QMainWindow, QDialog, QMessageBox {
    background-color: #23272a;
    color: #e6eaee;
    font-family: "Segoe UI", sans-serif;
    font-size: 13px;
}

QWidget {
    color: #e6eaee;
    font-family: "Segoe UI", sans-serif;
}

QStackedWidget, QScrollArea, QScrollArea > QWidget > QWidget {
    background: transparent;
    border: none;
}

QLabel {
    background-color: transparent;
}

QToolTip {
    background-color: #26292c;
    color: #f0f3f6;
    border: 1px solid #6c7074;
    padding: 4px 8px;
    border-radius: 3px;
}

/* Iconic Legacy Launcher Smoked-Glass Panels */
QFrame#LegacyRightPanel {
    background-color: rgba(43, 47, 51, 0.86);
    border: 1px solid rgba(118, 124, 130, 0.42);
    border-radius: 4px;
}

QFrame[class="LegacyPanel"] {
    background-color: rgba(43, 47, 51, 0.84);
    border: 1px solid rgba(118, 124, 130, 0.40);
    border-radius: 4px;
}

QFrame[class="NoticeItem"] {
    background-color: rgba(31, 34, 38, 0.72);
    border-left: 3px solid #9c27b0;
    border-top: 1px solid rgba(118, 124, 130, 0.25);
    border-right: 1px solid rgba(118, 124, 130, 0.25);
    border-bottom: 1px solid rgba(118, 124, 130, 0.25);
    border-radius: 3px;
}

/* Brand & Badges */
#BrandTitle {
    font-size: 20px;
    font-weight: 800;
    color: #ffffff;
}

#RightPanelTitle {
    font-size: 16px;
    font-weight: 700;
    color: #f0f3f6;
}

#AlphaBadge {
    background-color: rgba(156, 39, 176, 0.35);
    color: #e9d5ff;
    border: 1px solid rgba(192, 132, 252, 0.65);
    border-radius: 3px;
    padding: 1px 7px;
    font-size: 10px;
    font-weight: 700;
    letter-spacing: 0.8px;
}

QLabel[class="PanelHeading"] {
    font-size: 18px;
    font-weight: 700;
    color: #cfd5db;
}

QLabel[class="CardTitle"] {
    font-size: 13px;
    font-weight: 700;
    color: #f0f3f6;
}

QLabel[class="MutedText"] {
    color: #aeb5bc;
    font-size: 12px;
}

QLabel[class="FieldCaption"] {
    color: #c2c8ce;
    font-size: 11px;
    font-weight: 600;
}

/* Primary Launch Button (Legacy Green) */
QPushButton#PlayButton {
    background-color: #368f48;
    color: #ffffff;
    border: 1px solid #52b365;
    border-radius: 3px;
    padding: 10px 18px;
    font-size: 15px;
    font-weight: 700;
}

QPushButton#PlayButton:hover {
    background-color: #3fa353;
    border-color: #72cf84;
}

QPushButton#PlayButton:pressed {
    background-color: #2b753a;
}

QPushButton#PlayButton:disabled {
    background-color: rgba(68, 72, 76, 0.85);
    border-color: rgba(110, 115, 120, 0.45);
    color: #9aa0a6;
}

/* HMZ Action Button */
QPushButton[class="PrimaryBtn"] {
    background-color: #8e24aa;
    color: #ffffff;
    border: 1px solid #ba68c8;
    border-radius: 3px;
    padding: 8px 14px;
    font-weight: 700;
}

QPushButton[class="PrimaryBtn"]:hover {
    background-color: #9c27b0;
    border-color: #ce93d8;
}

QPushButton[class="PrimaryBtn"]:pressed {
    background-color: #7b1fa2;
}

QPushButton[class="PrimaryBtn"]:disabled {
    background-color: rgba(68, 72, 76, 0.85);
    border-color: rgba(110, 115, 120, 0.45);
    color: #9aa0a6;
}

/* Authentic Legacy Flat Smoked Gray Buttons */
QPushButton[class="SecondaryBtn"],
QPushButton[class="IconToolBtn"] {
    background-color: rgba(78, 82, 86, 0.86);
    color: #eef1f4;
    border: 1px solid rgba(136, 142, 148, 0.60);
    border-radius: 3px;
    padding: 6px 12px;
    font-weight: 600;
}

QPushButton[class="IconToolBtn"] {
    padding: 0px;
}

QPushButton[class="SecondaryBtn"]:hover,
QPushButton[class="IconToolBtn"]:hover {
    background-color: rgba(98, 103, 108, 0.94);
    border-color: rgba(185, 192, 198, 0.85);
}

QPushButton[class="SecondaryBtn"]:pressed,
QPushButton[class="IconToolBtn"]:pressed {
    background-color: rgba(58, 62, 66, 0.95);
}

QPushButton[class="IconToolBtn"][active="true"] {
    background-color: rgba(156, 39, 176, 0.42);
    border-color: #ce93d8;
}

QPushButton[class="DangerBtn"] {
    background-color: rgba(153, 45, 45, 0.72);
    color: #fecaca;
    border: 1px solid rgba(239, 68, 68, 0.60);
    border-radius: 3px;
    padding: 6px 12px;
    font-weight: 600;
}

QPushButton[class="DangerBtn"]:hover {
    background-color: rgba(185, 55, 55, 0.88);
}

/* Exact Legacy 'Hesap ekle' Flat Option Rows */
QPushButton[class="AuthOptionBtn"] {
    background-color: rgba(78, 82, 86, 0.88);
    color: #e6eaee;
    border: 1px solid rgba(136, 142, 148, 0.62);
    border-radius: 3px;
    padding: 8px 12px;
    text-align: left;
    font-size: 13.5px;
    font-weight: 500;
}

QPushButton[class="AuthOptionBtn"]:hover {
    background-color: rgba(98, 103, 108, 0.95);
    border-color: rgba(195, 200, 206, 0.90);
}

QPushButton[class="AuthOptionBtn"]:pressed {
    background-color: rgba(60, 64, 68, 0.96);
}

/* MessageBox default buttons */
QMessageBox QPushButton {
    background-color: #4a4e52;
    color: #f0f3f6;
    border: 1px solid #787d82;
    border-radius: 3px;
    padding: 6px 16px;
    min-width: 72px;
    font-weight: 600;
}

QMessageBox QPushButton:hover {
    background-color: #5c6166;
    border-color: #b0b6bc;
}

/* Inputs & Combos (Legacy flat style) */
QLineEdit, QComboBox, QSpinBox {
    background-color: rgba(33, 36, 40, 0.92);
    color: #f0f3f6;
    border: 1px solid rgba(128, 134, 140, 0.62);
    border-radius: 3px;
    padding: 6px 10px;
    selection-background-color: #9c27b0;
    selection-color: #ffffff;
}

QLineEdit:focus, QComboBox:focus, QSpinBox:focus {
    border-color: #c084fc;
}

QComboBox::drop-down {
    border: none;
    width: 24px;
}

QComboBox QAbstractItemView {
    background-color: #2b2f33;
    color: #f0f3f6;
    border: 1px solid #6c7074;
    selection-background-color: #8e24aa;
    selection-color: #ffffff;
    outline: none;
}

QSpinBox::up-button, QSpinBox::down-button {
    background-color: #4a4e52;
    border: none;
    width: 18px;
}

QSpinBox::up-button:hover, QSpinBox::down-button:hover {
    background-color: #5e6368;
}

/* Checkboxes */
QCheckBox {
    background-color: transparent;
    spacing: 7px;
    color: #dcdfe3;
    font-size: 12.5px;
}

QCheckBox::indicator {
    width: 15px;
    height: 15px;
    border-radius: 2px;
    border: 1px solid #8a9096;
    background-color: rgba(30, 33, 36, 0.9);
}

QCheckBox::indicator:checked {
    background-color: #9c27b0;
    border-color: #d8b4fe;
}

/* Sliders */
QSlider {
    background-color: transparent;
}

QSlider::groove:horizontal {
    height: 5px;
    background: rgba(30, 33, 36, 0.95);
    border: 1px solid rgba(110, 115, 120, 0.45);
    border-radius: 2px;
}

QSlider::sub-page:horizontal {
    background: #9c27b0;
    border-radius: 2px;
}

QSlider::handle:horizontal {
    background: #f0f3f6;
    border: 1px solid #9c27b0;
    width: 14px;
    height: 14px;
    margin: -5px 0;
    border-radius: 7px;
}

/* Progress Bar */
QProgressBar {
    background-color: rgba(28, 31, 34, 0.92);
    border: 1px solid rgba(110, 115, 120, 0.40);
    border-radius: 2px;
    height: 8px;
    text-align: center;
    color: transparent;
}

QProgressBar::chunk {
    background-color: #368f48;
    border-radius: 1px;
}

/* Lists & Console */
QListWidget, QPlainTextEdit {
    background-color: rgba(26, 29, 32, 0.88);
    color: #e6eaee;
    border: 1px solid rgba(118, 124, 130, 0.45);
    border-radius: 3px;
    padding: 4px;
    outline: none;
}

QListWidget::item {
    padding: 7px 10px;
    border-radius: 2px;
    margin: 1px 0;
}

QListWidget::item:hover {
    background-color: rgba(78, 82, 86, 0.55);
}

QListWidget::item:selected {
    background-color: rgba(156, 39, 176, 0.36);
    color: #f3e8ff;
    border: 1px solid rgba(192, 132, 252, 0.55);
}

QPlainTextEdit#ConsoleOutput {
    font-family: "Cascadia Code", "Consolas", monospace;
    font-size: 12px;
    color: #d4d8dd;
}

/* Scrollbars */
QScrollBar:vertical {
    background: transparent;
    width: 8px;
    margin: 2px;
}

QScrollBar::handle:vertical {
    background: rgba(120, 126, 132, 0.65);
    border-radius: 3px;
    min-height: 24px;
}

QScrollBar::handle:vertical:hover {
    background: rgba(160, 166, 172, 0.85);
}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
}

QScrollBar:horizontal {
    background: transparent;
    height: 8px;
    margin: 2px;
}

QScrollBar::handle:horizontal {
    background: rgba(120, 126, 132, 0.65);
    border-radius: 3px;
    min-width: 24px;
}

QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {
    width: 0px;
}
"""
