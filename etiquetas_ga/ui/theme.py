"""Tema visual (naranja) de la aplicación."""

STYLE = """
QMainWindow, QWidget#root { background: #F7F8FA; }
QGroupBox {
    font-size: 11px; font-weight: 600; color: #444;
    border: 1.5px solid #DDE1E8; border-radius: 6px;
    margin-top: 10px; padding-top: 6px; background: #FFFFFF;
}
QGroupBox::title { subcontrol-origin: margin; subcontrol-position: top left; padding: 0 6px; left: 10px; }
QLabel { color: #333; font-size: 12px; }
QLineEdit, QTextEdit, QSpinBox, QComboBox, QTableWidget {
    background: #FFFFFF; border: 1.5px solid #DDE1E8; border-radius: 5px;
    padding: 4px 8px; font-size: 12px; color: #222;
    selection-background-color: #F29C2E;
}
QLineEdit:focus, QTextEdit:focus, QSpinBox:focus, QComboBox:focus, QTableWidget:focus { border-color: #F08800; }
QComboBox::drop-down { border: none; }
QComboBox::down-arrow { image: none; width: 0; }
QPushButton#primary {
    background: #F08800; color: #fff; border: none; border-radius: 6px;
    font-size: 13px; font-weight: 700; padding: 9px 24px;
}
QPushButton#primary:hover { background: #D97A00; }
QPushButton#primary:pressed { background: #B36500; }
QPushButton#secondary {
    background: #EAECF2; color: #444; border: none; border-radius: 6px;
    font-size: 12px; padding: 9px 18px;
}
QPushButton#secondary:hover { background: #D5D9E4; }
QPushButton#danger {
    background: #FEF4E6; color: #B36500; border: 1.5px solid #F7C483;
    border-radius: 6px; font-size: 12px; padding: 9px 16px;
}
QPushButton#danger:hover { background: #FCE6CA; }
QRadioButton, QCheckBox { font-size: 12px; color: #333; spacing: 6px; }
QRadioButton::indicator, QCheckBox::indicator { width: 15px; height: 15px; }
QStatusBar { background: #EAECF2; color: #666; font-size: 11px; border-top: 1px solid #DDE1E8; }
"""
