"""Fenêtre principale : valeurs globales, tableau des pistes, ouverture et enregistrement."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QBuffer, QIODevice, QPoint, QSettings, Qt
from PySide6.QtGui import QAction, QCloseEvent, QImage, QKeySequence, QPixmap
from PySide6.QtWidgets import (QAbstractItemDelegate, QAbstractItemView,QApplication, QComboBox, QFileDialog, QGridLayout, QGroupBox,
                               QHeaderView, QLabel, QLineEdit, QMainWindow, QMenu, QMessageBox, QPushButton,
                               QSlider, QStyle, QTableView, QVBoxLayout, QWidget)

from .delegates import CoverDelegate, GenreDelegate
from .table_model import COVER_COLUMN, FILENAME_COLUMN, TrackTableModel, column_of
from .tracks import Cover, read_folder, save_track

APP_TITLE = "MP3 Editor"
GENRES = ["Classique", "Video game Soundtrack", "Film Soundtrack", "Anime Soundtrack",
          "Song", "Epic Music", "Jazz", "National Anthem"]
# Champs du panneau "Valeurs globales" : (tag, libellé)
GLOBAL_FIELDS = [("genre", "Genre"), ("album", "Album"), ("date", "Date"),
                 ("composer", "Compositeur"), ("artist", "Interprète")]
DEFAULT_COVER_DIR = Path("D:/Musique/Icones")
IMAGE_FILTER = "Images (*.jpg *.jpeg *.png *.bmp *.gif *.webp);;Tous les fichiers (*)"
DEFAULT_THUMBNAIL_SIZE = 64
GLOBAL_PREVIEW_SIZE = 64


def load_cover_file(path: Path) -> Cover:
    """Lit une image. JPEG et PNG sont gardés tels quels, les autres formats convertis en PNG."""
    data = path.read_bytes()
    if data.startswith(b"\xff\xd8\xff"):
        return Cover(data, "image/jpeg")
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return Cover(data, "image/png")
    image = QImage.fromData(data)
    if image.isNull():
        raise ValueError("format d'image non reconnu")
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, "PNG")
    return Cover(bytes(buffer.data().data()), "image/png")


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self._settings = QSettings()
        self._folder: Path | None = None
        self._global_cover: Cover | None = None
        self._global_inputs: dict[str, QLineEdit | QComboBox] = {}
        self._model = TrackTableModel(self)

        self.resize(1280, 720)
        self._build_actions()
        self._build_toolbar()
        self._build_central_widget()
        self._modified_label = QLabel()
        self.statusBar().addPermanentWidget(self._modified_label)

        self._model.dataChanged.connect(self._update_modified_state)
        self._model.modelReset.connect(self._update_modified_state)
        self._set_thumbnail_size(int(self._settings.value("thumbnail_size", DEFAULT_THUMBNAIL_SIZE)))  # pyright: ignore[reportArgumentType]
        self._update_title()
        self._update_modified_state()

    # --- Construction de l'interface ---

    def _build_actions(self) -> None:
        style = self.style()
        self._open_action = QAction(style.standardIcon(QStyle.StandardPixmap.SP_DirOpenIcon),
                                    "Ouvrir un dossier…", self)
        self._open_action.setShortcut(QKeySequence.StandardKey.Open)
        self._open_action.triggered.connect(self._open_folder)

        self._save_action = QAction(style.standardIcon(QStyle.StandardPixmap.SP_DialogSaveButton),
                                    "Enregistrer", self)
        self._save_action.setShortcut(QKeySequence.StandardKey.Save)
        self._save_action.triggered.connect(lambda: self._save(ask=True))

        quit_action = QAction("Quitter", self)
        quit_action.setShortcut(QKeySequence("Ctrl+Q"))
        quit_action.triggered.connect(self.close)

        file_menu = self.menuBar().addMenu("&Fichier")
        file_menu.addAction(self._open_action)
        file_menu.addAction(self._save_action)
        file_menu.addSeparator()
        file_menu.addAction(quit_action)

    def _build_toolbar(self) -> None:
        toolbar = self.addToolBar("Principal")
        toolbar.setMovable(False)
        toolbar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        toolbar.addAction(self._open_action)
        toolbar.addAction(self._save_action)
        toolbar.addSeparator()
        toolbar.addWidget(QLabel(" Taille des pochettes "))
        self._thumbnail_slider = QSlider(Qt.Orientation.Horizontal)
        self._thumbnail_slider.setRange(32, 200)
        self._thumbnail_slider.setMaximumWidth(160)
        self._thumbnail_slider.valueChanged.connect(self._set_thumbnail_size)
        toolbar.addWidget(self._thumbnail_slider)

    def _build_central_widget(self) -> None:
        central = QWidget()
        layout = QVBoxLayout(central)
        layout.addWidget(self._build_global_panel())
        layout.addWidget(self._build_table(), stretch=1)
        self.setCentralWidget(central)

    def _build_global_panel(self) -> QGroupBox:
        group = QGroupBox("Valeurs globales (appliquées à tous les fichiers)")
        grid = QGridLayout(group)

        for column, (key, label) in enumerate(GLOBAL_FIELDS):
            grid.addWidget(QLabel(label), 0, column)
            if key == "genre":
                combo = QComboBox()
                combo.setEditable(True)
                combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
                combo.addItems(GENRES)
                field: QLineEdit | QComboBox = combo
                line_edit = combo.lineEdit()
            else:
                field = line_edit = QLineEdit()
            grid.addWidget(field, 1, column)
            grid.setColumnStretch(column, 1)
            button = QPushButton("Appliquer à tous")
            button.clicked.connect(lambda _=False, k=key, l=label: self._apply_global_tag(k, l))
            line_edit.returnPressed.connect(lambda k=key, l=label: self._apply_global_tag(k, l))
            grid.addWidget(button, 2, column)
            self._global_inputs[key] = field

        image_column = len(GLOBAL_FIELDS)
        grid.addWidget(QLabel("Image"), 0, image_column)
        self._global_cover_preview = QLabel("—")
        self._global_cover_preview.setFixedSize(GLOBAL_PREVIEW_SIZE, GLOBAL_PREVIEW_SIZE)
        self._global_cover_preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._global_cover_preview.setFrameShape(QLabel.Shape.StyledPanel)
        grid.addWidget(self._global_cover_preview, 1, image_column, 2, 1)
        choose_button = QPushButton("Choisir…")
        choose_button.clicked.connect(self._choose_global_cover)
        grid.addWidget(choose_button, 1, image_column + 1)
        apply_button = QPushButton("Appliquer à tous")
        apply_button.clicked.connect(self._apply_global_cover)
        grid.addWidget(apply_button, 2, image_column + 1)
        return group

    def _build_table(self) -> QTableView:
        view = QTableView()
        view.setModel(self._model)
        view.setItemDelegateForColumn(COVER_COLUMN, CoverDelegate(view))
        view.setItemDelegateForColumn(column_of("genre"), GenreDelegate(GENRES, view))
        view.setAlternatingRowColors(True)
        view.setWordWrap(False)
        view.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectItems)
        view.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        view.setEditTriggers(QAbstractItemView.EditTrigger.DoubleClicked
                             | QAbstractItemView.EditTrigger.EditKeyPressed
                             | QAbstractItemView.EditTrigger.AnyKeyPressed
                             | QAbstractItemView.EditTrigger.SelectedClicked)
        view.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        view.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        view.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        view.verticalHeader().setMinimumSectionSize(20)

        header = view.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        for key, width in (("genre", 160), ("date", 70), ("tracknumber", 60)):
            header.setSectionResizeMode(column_of(key), QHeaderView.ResizeMode.Interactive)
            view.setColumnWidth(column_of(key), width)
        header.setSectionResizeMode(COVER_COLUMN, QHeaderView.ResizeMode.Fixed)

        # Suppr vide les cellules sélectionnées. WidgetShortcut : seulement quand le tableau a le focus,
        # pas pendant l'édition d'une cellule (Suppr y efface alors un caractère).
        self._clear_action = QAction("Effacer le contenu", view)
        self._clear_action.setShortcut(QKeySequence.StandardKey.Delete)
        self._clear_action.setShortcutContext(Qt.ShortcutContext.WidgetShortcut)
        self._clear_action.triggered.connect(self._clear_selected_cells)
        view.addAction(self._clear_action)

        view.doubleClicked.connect(self._on_double_click)
        view.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        view.customContextMenuRequested.connect(self._show_context_menu)
        self._view = view
        return view

    # --- Dossier et enregistrement ---

    def _open_folder(self) -> None:
        if not self._confirm_discard_changes():
            return
        start = str(self._settings.value("last_folder", ""))
        folder = QFileDialog.getExistingDirectory(self, "Ouvrir un dossier", start)
        if folder:
            self.load_folder(Path(folder))

    def load_folder(self, folder: Path) -> None:
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            tracks, errors = read_folder(folder)
        finally:
            QApplication.restoreOverrideCursor()
        self._model.set_tracks(tracks)
        self._folder = folder
        self._settings.setValue("last_folder", str(folder))
        self._update_title()
        self.statusBar().showMessage(f"{len(tracks)} fichier(s) chargé(s)", 5000)
        if errors:
            self._show_errors("Certains fichiers n'ont pas pu être lus.", errors)
        elif not tracks:
            QMessageBox.information(self, "Aucun fichier MP3", "Aucun fichier MP3 n'a été trouvé dans ce dossier.")

    def _save(self, ask: bool) -> bool:
        """Enregistre les pistes modifiées. Renvoie True si tout a été enregistré."""
        self._commit_current_edit()
        modified = self._model.modified_tracks()
        if not modified:
            self.statusBar().showMessage("Aucune modification à enregistrer", 5000)
            return True
        if ask and not self._ask(
                "Enregistrer", f"Enregistrer les modifications de {len(modified)} fichier(s) ?"):
            return False

        errors = []
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            for track in modified:
                try:
                    save_track(track)
                except Exception as error:  # un échec ne doit pas empêcher d'enregistrer les autres
                    errors.append(f"{track.filename} : {error}")
        finally:
            QApplication.restoreOverrideCursor()
        self._model.refresh()

        if errors:
            self._show_errors("Certains fichiers n'ont pas pu être enregistrés.", errors)
            return False
        self.statusBar().showMessage(f"{len(modified)} fichier(s) enregistré(s)", 5000)
        return True

    def _confirm_discard_changes(self) -> bool:
        """Avant de quitter ou d'ouvrir un autre dossier. Renvoie False si l'utilisateur annule."""
        self._commit_current_edit()
        count = len(self._model.modified_tracks())
        if not count:
            return True
        answer = QMessageBox.question(
            self, "Modifications non enregistrées",
            f"{count} fichier(s) ont des modifications non enregistrées. Voulez-vous les enregistrer ?",
            QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard
            | QMessageBox.StandardButton.Cancel)
        if answer == QMessageBox.StandardButton.Save:
            return self._save(ask=False)
        return answer == QMessageBox.StandardButton.Discard

    def closeEvent(self, event: QCloseEvent) -> None:
        if self._confirm_discard_changes():
            event.accept()
        else:
            event.ignore()

    # --- Valeurs globales ---

    def _apply_global_tag(self, key: str, label: str) -> None:
        field = self._global_inputs[key]
        value = (field.currentText() if isinstance(field, QComboBox) else field.text()).strip()
        if not value or not self._require_tracks():
            return
        if not self._ask(f"Définir {label.lower()} global",
                         f"Définir le champ « {label} » de tous les fichiers sur « {value} » ?"):
            return
        self._commit_current_edit()
        changed = self._model.set_tag_for_all(key, value)
        self.statusBar().showMessage(f"{label} : {changed} fichier(s) modifié(s)", 5000)

    def _choose_global_cover(self) -> None:
        cover = self._ask_cover()
        if cover is None:
            return
        self._global_cover = cover
        pixmap = QPixmap()
        pixmap.loadFromData(cover.data)
        self._global_cover_preview.setPixmap(pixmap.scaled(
            GLOBAL_PREVIEW_SIZE, GLOBAL_PREVIEW_SIZE, Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation))

    def _apply_global_cover(self) -> None:
        if self._global_cover is None:
            QMessageBox.information(self, "Aucune image globale", "Choisissez d'abord une image globale.")
            return
        if not self._require_tracks():
            return
        if self._ask("Définir l'image globale", "Remplacer la pochette de tous les fichiers ?"):
            self._model.set_cover(list(range(self._model.rowCount())), self._global_cover)

    # --- Pochettes par fichier ---

    def _on_double_click(self, index) -> None:
        if index.column() == COVER_COLUMN:
            self._change_cover([index.row()])

    def _show_context_menu(self, position: QPoint) -> None:
        clicked = self._view.indexAt(position)
        if not clicked.isValid():
            return
        rows = sorted({index.row() for index in self._view.selectionModel().selectedIndexes()})
        if clicked.row() not in rows:
            rows = [clicked.row()]
        count = f" ({len(rows)} fichiers)" if len(rows) > 1 else ""

        menu = QMenu(self)
        menu.addAction(self._clear_action)
        menu.addSeparator()
        menu.addAction(f"Changer l'image{count}…", lambda: self._change_cover(rows))
        if self._global_cover is not None:
            menu.addAction(f"Appliquer l'image globale{count}",
                           lambda: self._model.set_cover(rows, self._global_cover))
        menu.addAction(f"Supprimer l'image{count}", lambda: self._model.set_cover(rows, None))
        menu.exec(self._view.viewport().mapToGlobal(position))

    def _clear_selected_cells(self) -> None:
        indexes = self._view.selectionModel().selectedIndexes()
        if not indexes and self._view.currentIndex().isValid():
            indexes = [self._view.currentIndex()]
        cleared = self._model.clear(indexes)
        if cleared:
            self.statusBar().showMessage(f"{cleared} cellule(s) effacée(s)", 5000)

    def _change_cover(self, rows: list[int]) -> None:
        cover = self._ask_cover()
        if cover is not None:
            self._model.set_cover(rows, cover)

    def _ask_cover(self) -> Cover | None:
        start = str(self._settings.value("cover_folder", ""))
        if not start and DEFAULT_COVER_DIR.is_dir():
            start = str(DEFAULT_COVER_DIR)
        path, _ = QFileDialog.getOpenFileName(self, "Choisir une image", start, IMAGE_FILTER)
        if not path:
            return None
        self._settings.setValue("cover_folder", str(Path(path).parent))
        try:
            return load_cover_file(Path(path))
        except (OSError, ValueError) as error:
            QMessageBox.critical(self, "Image illisible", f"L'image n'a pas pu être chargée : {error}")
            return None

    # --- Divers ---

    def _set_thumbnail_size(self, size: int) -> None:
        if self._thumbnail_slider.value() != size:
            self._thumbnail_slider.setValue(size)  # rappelle cette méthode via valueChanged
            return
        self._view.verticalHeader().setDefaultSectionSize(size + 4)
        self._view.setColumnWidth(COVER_COLUMN, size + 8)
        self._settings.setValue("thumbnail_size", size)

    def _commit_current_edit(self) -> None:
        """Valide la cellule en cours d'édition, pour ne pas perdre la dernière saisie."""
        editor = self._view.indexWidget(self._view.currentIndex())
        if editor is not None:
            self._view.commitData(editor)
            self._view.closeEditor(editor, QAbstractItemDelegate.EndEditHint.NoHint)

    def _update_modified_state(self) -> None:
        count = len(self._model.modified_tracks())
        self.setWindowModified(count > 0)
        self._modified_label.setText(f"{count} fichier(s) modifié(s)" if count else "")

    def _update_title(self) -> None:
        folder = f" — {self._folder}" if self._folder else ""
        self.setWindowTitle(f"{APP_TITLE}{folder}[*]")

    def _require_tracks(self) -> bool:
        if self._model.rowCount():
            return True
        QMessageBox.information(self, "Aucun dossier ouvert", "Ouvrez un dossier avant de définir une valeur globale.")
        return False

    def _ask(self, title: str, text: str) -> bool:
        return QMessageBox.question(self, title, text) == QMessageBox.StandardButton.Yes

    def _show_errors(self, text: str, errors: list[str]) -> None:
        box = QMessageBox(QMessageBox.Icon.Warning, "Erreurs", text, parent=self)
        box.setDetailedText("\n".join(errors))
        box.exec()
