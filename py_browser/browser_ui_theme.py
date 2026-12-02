from PySide6.QtGui import QColor, QPalette


BROWSER_STYLESHEET = """
            QMainWindow, QDialog {
                background: #0b1120;
                color: #e2e8f0;
                font-family: "Segoe UI";
                font-size: 10pt;
            }
            QDialog#proxySettingsDialog {
                background: #101827;
            }
            QLabel#settingsHeading {
                color: #f8fafc;
                font-size: 18pt;
                font-weight: 650;
                margin-bottom: 4px;
            }
            QMenuBar, QToolBar, QStatusBar, QDockWidget {
                background: #111827;
                color: #e2e8f0;
            }
            QMenuBar { border-bottom: 1px solid #263449; }
            QMenuBar::item {
                color: #cbd5e1;
                padding: 8px 12px;
                margin: 3px 2px;
                border-radius: 6px;
            }
            QMenuBar::item:selected, QMenu::item:selected {
                background: #263b5d;
                color: #f8fafc;
            }
            QMenu {
                background: #151f30;
                color: #e2e8f0;
                border: 1px solid #334155;
                padding: 5px;
            }
            QMenu::item { color: #e2e8f0; padding: 8px 28px 8px 14px; }
            QToolBar {
                border: 0;
                spacing: 6px;
                padding: 7px 10px;
            }
            QToolBar#navigationToolbar {
                min-height: 54px;
                border-bottom: 1px solid #263449;
            }
            QToolBar#bookmarksToolbar {
                min-height: 34px;
                border-bottom: 1px solid #263449;
            }
            QToolButton {
                color: #cbd5e1;
                background: transparent;
                padding: 7px 9px;
                border: 1px solid transparent;
                border-radius: 8px;
            }
            QToolButton:hover { background: #23314a; color: #f8fafc; }
            QToolButton:pressed { background: #1d4ed8; color: #ffffff; }
            QToolButton:disabled { color: #64748b; }
            QToolButton#newTabButton {
                background: #1b273a;
                border: 1px solid #334155;
                font-size: 14pt;
                font-weight: 600;
                min-width: 34px;
                max-width: 34px;
                min-height: 34px;
                max-height: 34px;
                padding: 0;
            }
            QToolButton#newTabButton:hover {
                background: #263b5d;
                border-color: #60a5fa;
            }
            QLineEdit, QComboBox, QPlainTextEdit {
                color: #e2e8f0;
                background: #0b1220;
                selection-color: #ffffff;
                selection-background-color: #2563eb;
                border: 1px solid #334155;
                border-radius: 9px;
                padding: 8px 11px;
            }
            QLineEdit:focus, QComboBox:focus, QPlainTextEdit:focus {
                border: 1px solid #60a5fa;
            }
            QLineEdit#addressBar {
                min-height: 34px;
                background: #151f30;
                border: 1px solid #334155;
                border-radius: 11px;
                padding: 7px 12px;
                font-size: 11pt;
            }
            QLineEdit#addressBar:focus {
                background: #19253a;
                border: 1px solid #60a5fa;
            }
            QLineEdit:disabled { color: #64748b; background: #111827; }
            QComboBox QAbstractItemView {
                color: #e2e8f0;
                background: #151f30;
                selection-background-color: #263b5d;
                border: 1px solid #334155;
            }
            QLabel#historyTitle {
                color: #f8fafc;
                font-size: 18pt;
                font-weight: 600;
            }
            QLabel#researchTitle {
                color: #f8fafc;
                font-size: 22pt;
                font-weight: 650;
            }
            QLabel#researchDescription, QLabel#researchNote,
            QLabel#researchFieldLabel {
                color: #94a3b8;
            }
            QLabel#researchNote { font-size: 9pt; }
            QLabel#researchSectionTitle {
                color: #cbd5e1;
                font-size: 11pt;
                font-weight: 600;
            }
            QLabel#researchFieldLabel { font-weight: 600; }
            QLabel#researchFieldValue { color: #e2e8f0; }
            QLabel#researchStatus { color: #93c5fd; }
            QFrame#researchCard {
                background: #111827;
                border: 1px solid #263449;
                border-radius: 12px;
            }
            QPushButton#researchPrimary {
                color: #ffffff;
                background: #2563eb;
                border-color: #3b82f6;
                font-weight: 600;
            }
            QPushButton#researchPrimary:hover {
                background: #1d4ed8;
                border-color: #60a5fa;
            }
            QListWidget#historyList {
                background: #0b1220;
                border: 1px solid #263449;
                border-radius: 10px;
                padding: 6px;
            }
            QListWidget#historyList::item {
                color: #e2e8f0;
                padding: 12px;
                border-bottom: 1px solid #1f2937;
                border-radius: 6px;
            }
            QListWidget#historyList::item:hover { background: #172338; }
            QListWidget#historyList::item:selected {
                background: #263b5d;
                color: #ffffff;
            }
            QListWidget#libraryList {
                background: #0b1220;
                border: 0;
                padding: 2px;
            }
            QListWidget#libraryList::item {
                color: #cbd5e1;
                padding: 10px 8px;
                border-bottom: 1px solid #1f2937;
                border-radius: 6px;
            }
            QListWidget#libraryList::item:hover { background: #1b273a; }
            QListWidget#libraryList::item:selected {
                color: #ffffff;
                background: #263b5d;
            }
            QTabWidget#libraryTabs::pane { border: 0; }
            QTabWidget::pane {
                border: 1px solid #1f2937;
                background: #0b1120;
            }
            QTabBar { color: #94a3b8; background: #111827; }
            QTabBar::tab {
                color: #94a3b8;
                background: #111827;
                padding: 10px 16px;
                margin-right: 4px;
                border-top-left-radius: 8px;
                border-top-right-radius: 8px;
            }
            QTabBar::tab:hover { color: #e2e8f0; background: #1b273a; }
            QTabBar::tab:selected {
                color: #f8fafc;
                background: #0b1120;
                border-bottom: 2px solid #60a5fa;
            }
            QTabBar::close-button {
                width: 14px;
                height: 14px;
                subcontrol-position: right;
                margin: 0 4px 0 8px;
                border-radius: 7px;
            }
            QTabBar::close-button:hover {
                background: #475569;
            }
            QLabel { color: #cbd5e1; }
            QLabel#proxyStatus {
                color: #94a3b8;
                background: #111827;
                border: 1px solid #263449;
                border-radius: 8px;
                padding: 4px 8px;
            }
            QPushButton {
                color: #e2e8f0;
                background: #1f2937;
                padding: 8px 14px;
                border: 1px solid #334155;
                border-radius: 8px;
            }
            QPushButton:hover { background: #29384f; border-color: #475569; }
            QPushButton:pressed { background: #1d4ed8; }
            QDockWidget::title {
                background: #111827;
                color: #cbd5e1;
                padding: 7px 10px;
            }
            QStatusBar { border-top: 1px solid #263449; }
            QProgressBar {
                color: #e2e8f0;
                background: #1f2937;
                border: 0;
                border-radius: 5px;
                text-align: center;
            }
            QProgressBar::chunk { background: #3b82f6; border-radius: 5px; }
            QScrollBar:vertical {
                width: 10px;
                background: #111827;
                margin: 0;
            }
            QScrollBar::handle:vertical {
                min-height: 24px;
                background: #475569;
                border-radius: 5px;
            }
            QScrollBar::handle:vertical:hover { background: #64748b; }
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
                height: 0;
            }
            QToolTip {
                color: #f8fafc;
                background: #1f2937;
                border: 1px solid #475569;
                padding: 5px 8px;
            }
"""


def create_browser_palette() -> QPalette:
    palette = QPalette()
    palette.setColor(QPalette.ColorRole.Window, QColor("#0b1120"))
    palette.setColor(QPalette.ColorRole.WindowText, QColor("#e2e8f0"))
    palette.setColor(QPalette.ColorRole.Base, QColor("#0b1220"))
    palette.setColor(QPalette.ColorRole.AlternateBase, QColor("#111827"))
    palette.setColor(QPalette.ColorRole.Text, QColor("#e2e8f0"))
    palette.setColor(QPalette.ColorRole.Button, QColor("#1f2937"))
    palette.setColor(QPalette.ColorRole.ButtonText, QColor("#e2e8f0"))
    palette.setColor(QPalette.ColorRole.Highlight, QColor("#3b82f6"))
    palette.setColor(QPalette.ColorRole.HighlightedText, QColor("#ffffff"))
    palette.setColor(QPalette.ColorRole.ToolTipBase, QColor("#1f2937"))
    palette.setColor(QPalette.ColorRole.ToolTipText, QColor("#f8fafc"))
    return palette
