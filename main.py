"""Entry point for HMZLauncher (Alpha)."""

from __future__ import annotations

import sys

from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import QApplication

from hmzlauncher import APP_NAME, APP_VERSION
from hmzlauncher.ui.icons import get_asset_path
from hmzlauncher.ui.main_window import MainWindow
from hmzlauncher.ui.styles import DARK_STYLESHEET, build_dark_palette


def main() -> int:
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setPalette(build_dark_palette())
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(APP_VERSION)
    logo_path = get_asset_path("logo.png")
    if logo_path.exists():
        app.setWindowIcon(QIcon(str(logo_path)))
    app.setStyleSheet(DARK_STYLESHEET)

    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
