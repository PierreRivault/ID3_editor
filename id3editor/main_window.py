"""Fenêtre principale : valeurs globales, tableau des pistes, ouverture et enregistrement."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QEvent, QMimeData, QModelIndex, QObject, QPoint, QSettings, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtGui import QAction, QCloseEvent, QImage, QKeySequence, QPixmap
from PySide6.QtWidgets import (QAbstractItemDelegate, QAbstractItemView, QApplication, QComboBox, QDialog,QFileDialog, QGridLayout, QGroupBox,
                               QHeaderView, QLabel, QLineEdit, QMainWindow, QMenu, QMessageBox, QPushButton,
                               QSlider, QStyle, QTableView, QVBoxLayout, QWidget)

from .cover_search_dialog import CoverSearchDialog
from .delegates import COVER_MARGIN, CoverDelegate, GenreDelegate, TextDelegate
from .images import cover_from_image, load_cover_file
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
# Format interne du presse-papiers : pochette d'origine, recollée sans réencodage
COVER_MIME_TYPE = "application/x-id3editor-cover"


def copy_cover_to_clipboard(cover: Cover) -> bool:
    """Copie une pochette : en image pour les autres logiciels, et en données brutes pour un collage sans perte ici."""
    image = QImage.fromData(cover.data)
    if image.isNull():
        return False
    mime = QMimeData()
    mime.setImageData(image)
    mime.setData(COVER_MIME_TYPE, cover.mime.encode() + b"\n" + cover.data)
    QApplication.clipboard().setMimeData(mime)
    return True


def clipboard_cover() -> Cover | None:
    """Image du presse-papiers : pochette copiée dans l'application, image copiée (navigateur, logiciel
    de dessin) ou fichier image copié dans l'explorateur."""
    mime = QApplication.clipboard().mimeData()
    if mime is None:
        return None
    if mime.hasFormat(COVER_MIME_TYPE):
        mime_type, _, data = bytes(mime.data(COVER_MIME_TYPE).data()).partition(b"\n")
        return Cover(data, mime_type.decode())
    if mime.hasImage():
        image = QImage(mime.imageData())
        if not image.isNull():
            return cover_from_image(image)
    for url in mime.urls():
        if url.isLocalFile():
            try:
                return load_cover_file(Path(url.toLocalFile()))
            except (OSError, ValueError):
                continue
    return None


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
                assert line_edit is not None  # toujours présent sur une liste modifiable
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
        view.setItemDelegate(TextDelegate(view))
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

        # Ctrl+C copie le texte des cellules sélectionnées, ou l'image si seules des pochettes sont sélectionnées
        self._copy_action = QAction("Copier", view)
        self._copy_action.setShortcut(QKeySequence.StandardKey.Copy)
        self._copy_action.setShortcutContext(Qt.ShortcutContext.WidgetShortcut)
        self._copy_action.triggered.connect(self._copy_selected_cells)
        view.addAction(self._copy_action)

        # Suppr vide les cellules sélectionnées. WidgetShortcut : seulement quand le tableau a le focus,
        # pas pendant l'édition d'une cellule (Suppr y efface alors un caractère).
        self._clear_action = QAction("Effacer le contenu", view)
        self._clear_action.setShortcut(QKeySequence.StandardKey.Delete)
        self._clear_action.setShortcutContext(Qt.ShortcutContext.WidgetShortcut)
        self._clear_action.triggered.connect(self._clear_selected_cells)
        view.addAction(self._clear_action)

        # Ctrl+V colle l'image du presse-papiers comme pochette des lignes sélectionnées
        self._paste_cover_action = QAction("Coller l'image", view)
        self._paste_cover_action.setShortcut(QKeySequence.StandardKey.Paste)
        self._paste_cover_action.setShortcutContext(Qt.ShortcutContext.WidgetShortcut)
        # lambda : triggered transmet un booléen qui serait pris pour le paramètre rows
        self._paste_cover_action.triggered.connect(lambda: self._paste_cover())
        view.addAction(self._paste_cover_action)

        view.installEventFilter(self)  # Entrée et Échap, voir eventFilter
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

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        """Touches du tableau hors édition (pendant l'édition, c'est l'éditeur qui les reçoit) :
        Entrée édite la cellule sélectionnée ou change sa pochette, Échap vide la sélection."""
        if (watched is self._view and isinstance(event, QKeyEvent)
                and event.type() == QEvent.Type.KeyPress
                # Entrée validant une saisie remonte de l'éditeur au tableau : ne pas rouvrir l'édition
                and self._view.state() != QAbstractItemView.State.EditingState
                # Seule la touche, sans Ctrl/Maj/Alt (KeypadModifier : Entrée du pavé numérique)
                and not event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier):
            if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                self._activate_selected_cell()
                return True
            if event.key() == Qt.Key.Key_Escape:
                self._view.clearSelection()
                return True
        return super().eventFilter(watched, event)

    def _activate_selected_cell(self) -> None:
        """Entrée : sans effet si plusieurs cellules (ou aucune) sont sélectionnées."""
        indexes = self._view.selectionModel().selectedIndexes()
        if len(indexes) != 1:
            return
        index = indexes[0]
        if index.column() == COVER_COLUMN:
            self._change_cover([index.row()])
        elif index.flags() & Qt.ItemFlag.ItemIsEditable:
            self._view.setCurrentIndex(index)
            self._view.edit(index)

    def _on_double_click(self, index) -> None:
        if index.column() == COVER_COLUMN:
            self._change_cover([index.row()])
        elif index.column() == FILENAME_COLUMN:
            name = self._model.tracks[index.row()].filename
            QApplication.clipboard().setText(name)
            self.statusBar().showMessage(f"Nom copié : {name}", 5000)

    def _show_context_menu(self, position: QPoint) -> None:
        clicked = self._view.indexAt(position)
        if not clicked.isValid():
            return
        rows = sorted({index.row() for index in self._view.selectionModel().selectedIndexes()})
        if clicked.row() not in rows:
            rows = [clicked.row()]
        count = f" ({len(rows)} fichiers)" if len(rows) > 1 else ""

        menu = QMenu(self)
        menu.addAction(self._copy_action)
        menu.addAction(self._clear_action)
        menu.addSeparator()
        menu.addAction(f"Changer l'image{count}…", lambda: self._change_cover(rows))
        menu.addAction(f"Rechercher une pochette en ligne{count}…", lambda: self._search_cover_online(rows))
        # Raccourci affiché en texte (après \t) : un vrai raccourci ferait doublon avec celui du tableau
        shortcut = self._paste_cover_action.shortcut().toString(QKeySequence.SequenceFormat.NativeText)
        paste = menu.addAction(f"Coller l'image{count}\t{shortcut}", lambda: self._paste_cover(rows))
        paste.setEnabled(clipboard_cover() is not None)
        if self._global_cover is not None:
            menu.addAction(f"Appliquer l'image globale{count}",
                           lambda: self._model.set_cover(rows, self._global_cover))
        menu.addAction(f"Supprimer l'image{count}", lambda: self._model.set_cover(rows, None))
        menu.exec(self._view.viewport().mapToGlobal(position))
        menu.deleteLater()

    def _selected_indexes(self) -> list[QModelIndex]:
        """Cellules sélectionnées, ou à défaut la cellule courante."""
        indexes = self._view.selectionModel().selectedIndexes()
        if not indexes and self._view.currentIndex().isValid():
            indexes = [self._view.currentIndex()]
        return indexes

    def _copy_selected_cells(self) -> None:
        indexes = self._selected_indexes()
        if not indexes:
            return
        if all(index.column() == COVER_COLUMN for index in indexes):
            # Pochette : celle de la cellule courante si elle est sélectionnée, sinon la première
            current = self._view.currentIndex()
            index = current if current in indexes else min(indexes, key=lambda i: i.row())
            cover = self._model.tracks[index.row()].cover
            if cover is not None and copy_cover_to_clipboard(cover):
                self.statusBar().showMessage("Image copiée", 5000)
            else:
                self.statusBar().showMessage("Ce fichier n'a pas de pochette", 5000)
            return
        # Texte : une ligne par fichier, cellules séparées par des tabulations (collable dans un tableur)
        rows: dict[int, list[QModelIndex]] = {}
        for index in indexes:
            if index.column() != COVER_COLUMN:
                rows.setdefault(index.row(), []).append(index)
        QApplication.clipboard().setText("\n".join(
            "\t".join(str(self._model.data(index) or "") for index in sorted(cells, key=lambda i: i.column()))
            for _, cells in sorted(rows.items())))
        count = sum(len(cells) for cells in rows.values())
        self.statusBar().showMessage(f"{count} cellule(s) copiée(s)", 5000)

    def _clear_selected_cells(self) -> None:
        indexes = self._selected_indexes()
        cleared = self._model.clear(indexes)
        if cleared:
            self.statusBar().showMessage(f"{cleared} cellule(s) effacée(s)", 5000)

    def _paste_cover(self, rows: list[int] | None = None) -> None:
        if rows is None:  # raccourci clavier : lignes de la sélection
            rows = sorted({index.row() for index in self._selected_indexes()})
        if not rows:
            return
        cover = clipboard_cover()
        if cover is None:
            self.statusBar().showMessage("Le presse-papiers ne contient pas d'image", 5000)
            return
        self._model.set_cover(rows, cover)
        self.statusBar().showMessage(f"Image collée sur {len(rows)} fichier(s)", 5000)

    def _search_cover_online(self, rows: list[int]) -> None:
        tags = self._model.tracks[rows[0]].tags
        album = tags["album"].strip()
        # Recherche par défaut : album et interprète (ou compositeur), à défaut le titre
        artist = tags["artist"].strip() or tags["composer"].strip()
        query = " ".join(part for part in (album or tags["title"].strip(), artist) if part)
        others = [row for row, track in enumerate(self._model.tracks)
                  if album and row not in rows and track.tags["album"].strip() == album]

        dialog = CoverSearchDialog(query, album, len(others), self)
        if dialog.exec() != QDialog.DialogCode.Accepted or dialog.cover is None:
            return
        targets = sorted(rows + others) if dialog.apply_to_album else rows
        self._model.set_cover(targets, dialog.cover)
        self.statusBar().showMessage(
            f"Pochette ({dialog.description}) appliquée à {len(targets)} fichier(s)", 8000)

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
        # La pochette garde la taille choisie, la marge s'ajoute autour (voir COVER_MARGIN)
        self._view.verticalHeader().setDefaultSectionSize(size + 2 * COVER_MARGIN)
        self._view.setColumnWidth(COVER_COLUMN, size + 2 * COVER_MARGIN + 4)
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
