# -*- coding: utf-8 -*-
"""Dedicated MYRA Admin desktop application entry point."""

import sys

from PyQt5.QtWidgets import QApplication
from PyQt5.QtCore import Qt


ADMIN_EMAIL = "najimnajim75599@gmail.com"


def main():
    try:
        QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
        QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)
    except Exception:
        pass

    app = QApplication(sys.argv)
    app.setApplicationName("MYRA Admin")
    app.setQuitOnLastWindowClosed(True)

    from aria_modules.cloud_ui import open_admin
    open_admin(default_email=ADMIN_EMAIL)
    return app.exec_()


if __name__ == "__main__":
    raise SystemExit(main())
