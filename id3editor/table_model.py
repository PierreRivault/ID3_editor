"""Modèle Qt qui expose la liste des pistes au tableau."""
from __future__ import annotations

from collections import OrderedDict

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QPersistentModelIndex, Qt
from PySide6.QtGui import QFont, QImage, QPixmap

from .tracks import TAG_KEYS, Cover, Track

HEADERS = ["Nom du fichier", "Titre", "Genre", "Album", "Date", "Compositeur", "Interprète", "Opus", "Image"]
FILENAME_COLUMN = 0
COVER_COLUMN = len(TAG_KEYS) + 1

# Rôle utilisé par CoverDelegate pour récupérer la pochette (QPixmap ou None)
COVER_ROLE = Qt.ItemDataRole.UserRole + 1

_CACHED_COVER_SIZE = 256  # Les pochettes sont gardées en mémoire à cette taille au plus
_COVER_CACHE_ENTRIES = 400

_Index = QModelIndex | QPersistentModelIndex


def column_of(key: str) -> int:
    return TAG_KEYS.index(key) + 1


def _key_of(column: int) -> str | None:
    return TAG_KEYS[column - 1] if 1 <= column <= len(TAG_KEYS) else None


class TrackTableModel(QAbstractTableModel):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._tracks: list[Track] = []
        # Pochettes décodées à la demande, seulement pour les lignes affichées
        self._covers: OrderedDict[Track, QPixmap | None] = OrderedDict()
        self._bold = QFont()
        self._bold.setBold(True)

    # --- Accès aux pistes ---

    @property
    def tracks(self) -> list[Track]:
        return self._tracks

    def set_tracks(self, tracks: list[Track]) -> None:
        self.beginResetModel()
        self._tracks = list(tracks)
        self._covers.clear()
        self.endResetModel()

    def modified_tracks(self) -> list[Track]:
        return [track for track in self._tracks if track.is_modified]

    def set_tag_for_all(self, key: str, value: str) -> int:
        """Applique une valeur à toutes les pistes. Renvoie le nombre de pistes modifiées."""
        changed = sum(track.set_tag(key, value) for track in self._tracks)
        if changed:
            column = column_of(key)
            self._emit_changed(0, len(self._tracks) - 1, column, column)
        return changed

    def set_cover(self, rows: list[int], cover: Cover | None) -> None:
        for row in rows:
            track = self._tracks[row]
            track.set_cover(cover)
            self._covers.pop(track, None)
            self._emit_changed(row, row, COVER_COLUMN, COVER_COLUMN)

    def clear(self, indexes: list[QModelIndex]) -> int:
        """Vide les cellules données (texte ou pochette). Renvoie le nombre de cellules modifiées."""
        cleared = 0
        for index in indexes:
            track = self._tracks[index.row()]
            key = _key_of(index.column())
            if key:
                changed = track.set_tag(key, "")
            elif index.column() == COVER_COLUMN and track.cover is not None:
                track.set_cover(None)
                self._covers.pop(track, None)
                changed = True
            else:
                changed = False  # nom de fichier : non modifiable
            if changed:
                cleared += 1
                self._emit_changed(index.row(), index.row(), index.column(), index.column())
        return cleared

    def refresh(self) -> None:
        """À appeler après un enregistrement : noms de fichiers et marqueurs de modification changent."""
        if self._tracks:
            self._emit_changed(0, len(self._tracks) - 1, 0, len(HEADERS) - 1)

    # --- Interface QAbstractTableModel ---

    def rowCount(self, parent: _Index = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self._tracks)

    def columnCount(self, parent: _Index = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(HEADERS)

    def data(self, index: _Index, role: int = Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        track = self._tracks[index.row()]
        column = index.column()
        key = _key_of(column)

        if role in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.EditRole):
            if column == FILENAME_COLUMN:
                return track.filename
            return track.tags[key] if key else None
        if role == Qt.ItemDataRole.FontRole and key and track.is_tag_modified(key):
            return self._bold
        if role == Qt.ItemDataRole.ToolTipRole and column == FILENAME_COLUMN:
            return str(track.path)
        if role == COVER_ROLE and column == COVER_COLUMN:
            return self._cover_pixmap(track)
        return None

    def setData(self, index: _Index, value, role: int = Qt.ItemDataRole.EditRole) -> bool:
        key = _key_of(index.column())
        if not index.isValid() or key is None or role != Qt.ItemDataRole.EditRole:
            return False
        if self._tracks[index.row()].set_tag(key, str(value)):
            self._emit_changed(index.row(), index.row(), index.column(), index.column())
        return True

    def flags(self, index: _Index) -> Qt.ItemFlag:
        flags = Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable
        if _key_of(index.column()):
            flags |= Qt.ItemFlag.ItemIsEditable
        return flags

    def headerData(self, section: int, orientation: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole):
        if orientation == Qt.Orientation.Horizontal:
            return HEADERS[section] if role == Qt.ItemDataRole.DisplayRole else None
        # En-tête de ligne : numéro, avec un astérisque si la piste n'est pas enregistrée
        if not 0 <= section < len(self._tracks):
            return None
        modified = self._tracks[section].is_modified
        if role == Qt.ItemDataRole.DisplayRole:
            return f"{section + 1} *" if modified else str(section + 1)
        if role == Qt.ItemDataRole.FontRole and modified:
            return self._bold
        if role == Qt.ItemDataRole.ToolTipRole and modified:
            return "Modifications non enregistrées"
        return None

    # --- Interne ---

    def _emit_changed(self, first_row: int, last_row: int, first_column: int, last_column: int) -> None:
        self.dataChanged.emit(self.index(first_row, first_column), self.index(last_row, last_column))
        self.headerDataChanged.emit(Qt.Orientation.Vertical, first_row, last_row)

    def _cover_pixmap(self, track: Track) -> QPixmap | None:
        if track in self._covers:
            self._covers.move_to_end(track)
            return self._covers[track]
        pixmap = None
        if track.cover:
            image = QImage.fromData(track.cover.data)
            if not image.isNull():
                if max(image.width(), image.height()) > _CACHED_COVER_SIZE:
                    image = image.scaled(_CACHED_COVER_SIZE, _CACHED_COVER_SIZE,
                                         Qt.AspectRatioMode.KeepAspectRatio,
                                         Qt.TransformationMode.SmoothTransformation)
                pixmap = QPixmap.fromImage(image)
        self._covers[track] = pixmap
        if len(self._covers) > _COVER_CACHE_ENTRIES:
            self._covers.popitem(last=False)
        return pixmap
