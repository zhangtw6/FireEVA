"""Launch FireEVA 5.1 with an optional JSON project path."""

from __future__ import annotations

import sys

from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication, QMessageBox

from ui.config import APP_FONT_SIZE, FONT_FAMILY
from ui.main_window import MainWindow


def main():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setFont(QFont(FONT_FAMILY, APP_FONT_SIZE))
    try:
        window = MainWindow(sys.argv[1] if len(sys.argv) > 1 else None)
    except Exception as exc:
        QMessageBox.critical(None, "FireEVA start-up failed", str(exc))
        return 1
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
