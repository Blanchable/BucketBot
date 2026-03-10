"""Dark theme stylesheet for the application."""

DARK_STYLESHEET = """
QMainWindow, QDialog {
    background-color: #1a1a2e;
}

QWidget {
    background-color: #1a1a2e;
    color: #e0e0e0;
    font-family: "Segoe UI", "Consolas", monospace;
    font-size: 13px;
}

QTabWidget::pane {
    border: 1px solid #16213e;
    background-color: #1a1a2e;
}

QTabBar::tab {
    background-color: #16213e;
    color: #a0a0b0;
    padding: 8px 20px;
    margin-right: 2px;
    border-top-left-radius: 4px;
    border-top-right-radius: 4px;
}

QTabBar::tab:selected {
    background-color: #0f3460;
    color: #e94560;
    font-weight: bold;
}

QTabBar::tab:hover {
    background-color: #0f3460;
    color: #ffffff;
}

QTableWidget {
    background-color: #16213e;
    alternate-background-color: #1a1a3e;
    gridline-color: #2a2a4e;
    border: 1px solid #2a2a4e;
    selection-background-color: #0f3460;
    selection-color: #ffffff;
}

QTableWidget::item {
    padding: 4px 8px;
}

QHeaderView::section {
    background-color: #0f3460;
    color: #e0e0e0;
    padding: 6px 8px;
    border: 1px solid #2a2a4e;
    font-weight: bold;
}

QPushButton {
    background-color: #0f3460;
    color: #e0e0e0;
    border: 1px solid #2a2a4e;
    padding: 6px 16px;
    border-radius: 4px;
    min-height: 24px;
}

QPushButton:hover {
    background-color: #e94560;
    color: #ffffff;
}

QPushButton:pressed {
    background-color: #c73e54;
}

QPushButton:disabled {
    background-color: #2a2a4e;
    color: #606080;
}

QPushButton#killSwitch {
    background-color: #b30000;
    color: #ffffff;
    font-weight: bold;
    font-size: 14px;
    padding: 10px 24px;
}

QPushButton#killSwitch:hover {
    background-color: #ff0000;
}

QLineEdit, QTextEdit, QPlainTextEdit, QSpinBox, QDoubleSpinBox, QComboBox {
    background-color: #16213e;
    color: #e0e0e0;
    border: 1px solid #2a2a4e;
    padding: 4px 8px;
    border-radius: 3px;
}

QLineEdit:focus, QTextEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus {
    border: 1px solid #e94560;
}

QComboBox::drop-down {
    border: none;
    background: #0f3460;
}

QLabel {
    color: #e0e0e0;
}

QLabel#headerLabel {
    font-size: 18px;
    font-weight: bold;
    color: #e94560;
}

QLabel#statusLabel {
    font-size: 14px;
    font-weight: bold;
}

QLabel#warningBanner {
    background-color: #b30000;
    color: #ffffff;
    font-size: 14px;
    font-weight: bold;
    padding: 8px;
    border-radius: 4px;
}

QGroupBox {
    border: 1px solid #2a2a4e;
    border-radius: 4px;
    margin-top: 12px;
    padding-top: 16px;
    font-weight: bold;
    color: #a0a0b0;
}

QGroupBox::title {
    subcontrol-origin: margin;
    left: 10px;
    padding: 0 5px;
}

QScrollBar:vertical {
    background-color: #16213e;
    width: 12px;
    border: none;
}

QScrollBar::handle:vertical {
    background-color: #2a2a4e;
    min-height: 20px;
    border-radius: 6px;
}

QScrollBar::handle:vertical:hover {
    background-color: #0f3460;
}

QCheckBox {
    spacing: 8px;
}

QCheckBox::indicator {
    width: 16px;
    height: 16px;
    border: 1px solid #2a2a4e;
    border-radius: 3px;
    background-color: #16213e;
}

QCheckBox::indicator:checked {
    background-color: #e94560;
    border-color: #e94560;
}

QStatusBar {
    background-color: #16213e;
    color: #a0a0b0;
    border-top: 1px solid #2a2a4e;
}

QToolTip {
    background-color: #0f3460;
    color: #e0e0e0;
    border: 1px solid #e94560;
    padding: 4px;
}
"""
