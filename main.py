"""Point d'entrée de l'éditeur de tags MP3 (v3).

Usage : python main.py [dossier]
"""
import sys
from pathlib import Path

from PySide6.QtWidgets import QApplication

from id3editor.main_window import APP_TITLE, MainWindow


def main() -> int:
    app = QApplication(sys.argv)
    app.setOrganizationName("ID3_editor")
    app.setApplicationName(APP_TITLE)
    window = MainWindow()
    window.show()
    if len(sys.argv) > 1:
        window.load_folder(Path(sys.argv[1]))
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
