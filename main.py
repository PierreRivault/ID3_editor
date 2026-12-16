"""Point d'entrée de l'éditeur de tags MP3 (v3).

Usage : python main.py [dossier]
Version portable (.exe) : voir build_exe.py.
"""
import sys
from pathlib import Path

from PySide6.QtCore import QSettings
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from id3editor.main_window import APP_TITLE, MainWindow

FROZEN = getattr(sys, "frozen", False)  # True dans l'exécutable produit par PyInstaller
# Fichiers embarqués : dossier temporaire de l'exécutable, ou dossier du projet
RESOURCES = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))


def main() -> int:
    if FROZEN:
        # Version portable : réglages dans un fichier .ini à côté de l'exécutable, pas dans le registre
        QSettings.setDefaultFormat(QSettings.Format.IniFormat)
        QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope,
                          str(Path(sys.executable).resolve().parent))
    app = QApplication(sys.argv)
    app.setOrganizationName("ID3_editor")
    app.setApplicationName(APP_TITLE)
    app.setWindowIcon(QIcon(str(RESOURCES / "assets" / "icon.ico")))
    window = MainWindow()
    window.show()
    if len(sys.argv) > 1:
        window.load_folder(Path(sys.argv[1]))
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
