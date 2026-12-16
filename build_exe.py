"""Construit la version portable : un seul fichier dist/MP3 Editor.exe, sans installation.

Usage : python -m pip install pyinstaller
        python build_exe.py
"""
import os
from pathlib import Path

import PyInstaller.__main__

ROOT = Path(__file__).resolve().parent
ICON = ROOT / "assets" / "icon.ico"

PyInstaller.__main__.run([
    str(ROOT / "main.py"),
    "--name", "MP3 Editor",
    "--onefile",     # un seul .exe portable
    "--windowed",    # pas de console noire au lancement
    "--noconfirm",
    "--clean",
    "--icon", str(ICON),
    "--add-data", f"{ICON}{os.pathsep}assets",  # icône de la fenêtre, lue à l'exécution
    "--distpath", str(ROOT / "dist"),
    "--workpath", str(ROOT / "build"),
    "--specpath", str(ROOT / "build"),
    # Modules présents sur la machine mais inutiles à l'application (l'ancienne v2 utilisait Tkinter et Pillow)
    "--exclude-module", "tkinter",
    "--exclude-module", "PIL",
])
