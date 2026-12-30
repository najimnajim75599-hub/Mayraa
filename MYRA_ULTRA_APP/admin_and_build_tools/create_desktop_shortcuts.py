# -*- coding: utf-8 -*-
"""Create MYRA and MYRA Admin desktop and Start Menu shortcuts on Windows."""

import os
import sys
from pathlib import Path


BASE = Path(__file__).resolve().parent.parent
DIST = BASE / "dist_output"


def _create_shortcut(shell, target, link_path, icon):
    shortcut = shell.CreateShortcut(str(link_path))
    shortcut.TargetPath = str(target)
    shortcut.WorkingDirectory = str(target.parent)
    shortcut.IconLocation = str(icon)
    shortcut.Description = "MYRA " + ("Admin Dashboard" if "Admin" in target.name else "AI Assistant")
    shortcut.Save()


def main():
    if sys.platform != "win32":
        print("Desktop shortcuts require Windows.")
        return 1

    try:
        import win32com.client
    except ImportError:
        print("pywin32 is required. Run: pip install pywin32")
        return 1

    shell = win32com.client.Dispatch("WScript.Shell")
    desktop = Path(shell.SpecialFolders("Desktop"))
    start_menu = Path(shell.SpecialFolders("StartMenu")) / "Programs" / "MYRA"
    start_menu.mkdir(parents=True, exist_ok=True)

    apps = (
        (DIST / "MYRA_ULTRA.exe", "MYRA ULTRA", "Normal MYRA application"),
        (DIST / "MYRA_Admin.exe", "MYRA Admin", "Separate MYRA administrator application"),
    )
    icon = BASE / "aria_icon.ico"

    created = []
    for target, name, _description in apps:
        if not target.exists():
            print("Missing: " + str(target))
            continue
        desktop_link = desktop / (name + ".lnk")
        menu_link = start_menu / (name + ".lnk")
        _create_shortcut(shell, target, desktop_link, icon)
        _create_shortcut(shell, target, menu_link, icon)
        created.append(str(desktop_link))

    for link in created:
        print("Created: " + link)
    return 0 if created else 1


if __name__ == "__main__":
    raise SystemExit(main())
