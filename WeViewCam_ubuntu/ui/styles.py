# -*- coding: utf-8 -*-
"""
Modern Dark VMS Theme (Stitch Surveillance Command System QSS).
Tokens:
- Canvas: #0B111E
- Surface / Panel / Card: #131C2E
- Elevated / Hover: #1A253D
- Border: #1E293B
- Primary Accent: #3B82F6 (Hover: #2563EB)
- Status: Online #22C55E | Warning #F59E0B | Error/REC #EF4444
"""

from ui.icons import ensure_indicator_assets

_CHEVRON_URL, _CALENDAR_URL = ensure_indicator_assets()

DARK_THEME_QSS = """
/* Global Application Styles */
QWidget {
    background-color: #0B111E;
    color: #F8FAFC;
    font-family: "Inter", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "PingFang SC", "Microsoft YaHei", sans-serif;
    font-size: 13px;
    selection-background-color: #3B82F6;
    selection-color: #FFFFFF;
}

/* Main Window & Dialogs */
QMainWindow, QDialog {
    background-color: #0B111E;
}

/* Top Navigation Bar */
QFrame#topNavBar {
    background-color: #131C2E;
    border-bottom: 1px solid #1E293B;
    min-height: 54px;
    max-height: 54px;
}

QLabel#appLogo {
    font-size: 16px;
    font-weight: 700;
    color: #F8FAFC;
    padding-left: 12px;
    letter-spacing: 0.3px;
}

QPushButton.navBtn {
    background-color: transparent;
    color: #94A3B8;
    border: none;
    border-bottom: 2px solid transparent;
    border-radius: 0px;
    font-size: 13px;
    font-weight: 600;
    padding: 0 14px;
    min-height: 46px;
}

QPushButton.navBtn:hover {
    color: #F8FAFC;
    background-color: rgba(59, 130, 246, 0.08);
}

QPushButton.navBtn:checked {
    color: #3B82F6;
    border-bottom: 2px solid #3B82F6;
    background-color: rgba(59, 130, 246, 0.10);
}

/* Sidebar & Cards */
QFrame.sidePanel {
    background-color: #131C2E;
    border-right: 1px solid #1E293B;
}

QFrame.commandCard {
    background-color: #131C2E;
    border: 1px solid #1E293B;
    border-radius: 8px;
}

QGroupBox {
    background-color: #131C2E;
    border: 1px solid #1E293B;
    border-radius: 8px;
    margin-top: 14px;
    padding: 14px 10px 10px 10px;
    font-weight: 600;
    color: #CBD5E1;
}

QGroupBox::title {
    subcontrol-origin: margin;
    subcontrol-position: top left;
    left: 10px;
    padding: 0 6px;
    color: #60A5FA;
    background-color: #0B111E;
    border-radius: 4px;
}

/* Push Buttons */
QPushButton {
    background-color: #1A253D;
    color: #E2E8F0;
    border: 1px solid #2A3852;
    border-radius: 6px;
    padding: 4px 10px;
    font-weight: 500;
}

QPushButton:hover {
    background-color: #233252;
    border-color: #3B82F6;
    color: #FFFFFF;
}

QPushButton:pressed {
    background-color: #152038;
}

QPushButton:focus {
    border-color: #60A5FA;
}

QPushButton:disabled {
    background-color: #111827;
    color: #475569;
    border-color: #1E293B;
}

/* Ghost & Compact Icon Buttons (Tier 3) */
QPushButton.ghostBtn {
    background-color: transparent;
    color: #CBD5E1;
    border: 1px solid transparent;
    border-radius: 6px;
    padding: 4px 8px;
    font-weight: 500;
}

QPushButton.ghostBtn:hover {
    background-color: #1A253D;
    border-color: #2A3852;
    color: #F8FAFC;
}

QPushButton.iconBtn {
    background-color: #1A253D;
    color: #E2E8F0;
    border: 1px solid #2A3852;
    border-radius: 6px;
    padding: 0px;
}

QPushButton.iconBtn:hover {
    background-color: #233252;
    border-color: #3B82F6;
    color: #FFFFFF;
}

/* Tabular Monospace Metadata */
QLabel.monoText {
    font-family: "JetBrains Mono", "Cascadia Mono", "Consolas", monospace;
    color: #94A3B8;
}

/* Split Screen Pill Buttons */
QPushButton.splitPill {
    background-color: #0B111E;
    color: #94A3B8;
    border: 1px solid #1E293B;
    border-radius: 6px;
    padding: 2px 8px;
    font-family: "JetBrains Mono", "Consolas", monospace;
    font-size: 12px;
    font-weight: 600;
}

QPushButton.splitPill:hover {
    color: #F8FAFC;
    border-color: #3B82F6;
}

QPushButton.splitPill:checked {
    background-color: #3B82F6;
    color: #FFFFFF;
    border-color: #3B82F6;
}

/* Primary Action Buttons */
QPushButton.primaryBtn {
    background-color: #3B82F6;
    color: #FFFFFF;
    border: 1px solid #3B82F6;
    border-radius: 6px;
    font-weight: 600;
}

QPushButton.primaryBtn:hover {
    background-color: #2563EB;
    border-color: #2563EB;
}

QPushButton.primaryBtn:pressed {
    background-color: #1D4ED8;
}

/* Danger Buttons */
QPushButton.dangerBtn {
    background-color: rgba(239, 68, 68, 0.16);
    color: #F87171;
    border: 1px solid rgba(239, 68, 68, 0.45);
    border-radius: 6px;
    font-weight: 600;
}

QPushButton.dangerBtn:hover {
    background-color: #EF4444;
    color: #FFFFFF;
    border-color: #EF4444;
}

/* Tree, List & Table Views */
QTreeView, QListView, QTableView, QTreeWidget, QTableWidget {
    background-color: #0F172A;
    alternate-background-color: #131C2E;
    border: 1px solid #1E293B;
    border-radius: 8px;
    color: #E2E8F0;
    gridline-color: #1E293B;
    show-decoration-selected: 1;
}

QTreeView::item, QListView::item, QTreeWidget::item {
    padding: 6px 6px;
    border-radius: 4px;
}

QTreeView::item:hover, QListView::item:hover, QTreeWidget::item:hover {
    background-color: #1A253D;
}

QTreeView::item:selected, QListView::item:selected, QTreeWidget::item:selected {
    background-color: rgba(59, 130, 246, 0.22);
    color: #FFFFFF;
}

QHeaderView::section {
    background-color: #131C2E;
    color: #94A3B8;
    padding: 6px 8px;
    border: none;
    border-bottom: 1px solid #1E293B;
    border-right: 1px solid #1E293B;
    font-size: 12px;
    font-weight: 600;
}

/* Inputs, Combos & Monospace Logs */
QLineEdit, QSpinBox, QDateTimeEdit, QComboBox {
    background-color: #0B111E;
    border: 1px solid #1E293B;
    border-radius: 6px;
    padding: 3px 8px;
    color: #F8FAFC;
    min-height: 18px;
}

QLineEdit:focus, QSpinBox:focus, QDateTimeEdit:focus, QComboBox:focus {
    border: 1px solid #3B82F6;
}

QComboBox::drop-down, QDateTimeEdit::drop-down {
    subcontrol-origin: padding;
    subcontrol-position: top right;
    width: 24px;
    border: none;
    border-left: 1px solid #1E293B;
    background: #131C2E;
    border-top-right-radius: 5px;
    border-bottom-right-radius: 5px;
}

QComboBox::drop-down:hover, QDateTimeEdit::drop-down:hover {
    background: #1A253D;
}

QComboBox::down-arrow {
    image: url("__CHEVRON_URL__");
    width: 12px;
    height: 12px;
}

QDateTimeEdit::down-arrow {
    image: url("__CALENDAR_URL__");
    width: 13px;
    height: 13px;
}

/* Calendar Popup */
QCalendarWidget {
    background-color: #131C2E;
    border: 1px solid #2A3852;
    border-radius: 8px;
}

QCalendarWidget QWidget#qt_calendar_navigationbar {
    background-color: #131C2E;
    border-bottom: 1px solid #1E293B;
    padding: 4px;
}

QCalendarWidget QToolButton {
    color: #F8FAFC;
    background-color: #1A253D;
    border: 1px solid #2A3852;
    border-radius: 4px;
    padding: 3px 8px;
    font-weight: 600;
}

QCalendarWidget QToolButton:hover {
    border-color: #3B82F6;
    background-color: #233252;
}

QCalendarWidget QAbstractItemView:enabled {
    background-color: #0B111E;
    color: #E2E8F0;
    selection-background-color: #3B82F6;
    selection-color: #FFFFFF;
    border: none;
}

QPlainTextEdit, QTextEdit {
    background-color: #090E1A;
    border: 1px solid #1E293B;
    border-radius: 8px;
    color: #94A3B8;
    font-family: "JetBrains Mono", "Consolas", monospace;
    font-size: 12px;
    padding: 6px;
}

/* Scrollbars */
QScrollBar:vertical {
    background: #0B111E;
    width: 8px;
    margin: 0px;
}

QScrollBar::handle:vertical {
    background: #2A3852;
    min-height: 24px;
    border-radius: 4px;
}

QScrollBar::handle:vertical:hover {
    background: #3B82F6;
}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
}

QScrollBar:horizontal {
    background: #0B111E;
    height: 8px;
    margin: 0px;
}

QScrollBar::handle:horizontal {
    background: #2A3852;
    min-width: 24px;
    border-radius: 4px;
}

QScrollBar::handle:horizontal:hover {
    background: #3B82F6;
}

/* Video Tile Widget (Keep inner viewport clean for HWND/X11 hardware rendering) */
QFrame.videoSlot {
    background-color: #060911;
    border: 1px solid #162033;
    border-radius: 4px;
}

QFrame.videoSlot[selected="true"] {
    border: 2px solid #3B82F6;
}

/* Menus & Tooltips */
QMenu {
    background-color: #131C2E;
    color: #E2E8F0;
    border: 1px solid #2A3852;
    border-radius: 8px;
    padding: 4px;
}

QMenu::item {
    padding: 6px 18px 6px 10px;
    border-radius: 4px;
}

QMenu::item:selected {
    background-color: rgba(59, 130, 246, 0.22);
    color: #FFFFFF;
}

QMenu::separator {
    height: 1px;
    background: #1E293B;
    margin: 4px 8px;
}

QToolTip {
    background-color: #131C2E;
    color: #F8FAFC;
    border: 1px solid #2A3852;
    border-radius: 6px;
    padding: 4px 8px;
    font-size: 12px;
}

/* PTZ Directional Buttons */
QPushButton.ptzBtn {
    background-color: #1A253D;
    border: 1px solid #2A3852;
    border-radius: 8px;
    font-size: 13px;
    font-weight: 700;
    padding: 2px 6px;
    min-width: 34px;
    min-height: 30px;
    color: #CBD5E1;
}

QPushButton.ptzBtn:hover {
    background-color: #233252;
    border-color: #3B82F6;
    color: #60A5FA;
}

QPushButton.ptzBtn:pressed {
    background-color: #3B82F6;
    color: #FFFFFF;
}

/* Splitter Handles */
QSplitter::handle {
    background-color: #1E293B;
}

QSplitter::handle:hover {
    background-color: #3B82F6;
}

/* Status Bar */
QStatusBar {
    background-color: #131C2E;
    color: #94A3B8;
    border-top: 1px solid #1E293B;
    font-size: 12px;
}

QStatusBar::item {
    border: none;
}
""".replace("__CHEVRON_URL__", _CHEVRON_URL).replace("__CALENDAR_URL__", _CALENDAR_URL)
