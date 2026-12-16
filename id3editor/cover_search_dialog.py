"""Fenêtre de recherche de pochettes en ligne, résultats de toutes les sources réunis dans une grille."""
from __future__ import annotations

import json
import time

from PySide6.QtCore import QSettings, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QIcon, QImage, QPixmap
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QPushButton, QVBoxLayout, QWidget)

from .cover_sources import SOURCES, USER_AGENT, CoverResult, CoverSource
from .images import cover_from_bytes
from .tracks import Cover

THUMBNAIL_SIZE = 150
REQUEST_TIMEOUT_MS = 15000
MAX_ATTEMPTS = 3  # essais d'une recherche quand le service répond « saturé » (429 ou 503)
RETRY_DELAY_MS = 1500
# Taille maximale des pochettes téléchargées : (libellé, côté en pixels, 0 = taille d'origine)
MAX_SIZES = [("600 px", 600), ("800 px", 800), ("1000 px", 1000), ("1400 px", 1400), ("Originale", 0)]
DEFAULT_MAX_SIZE = 1000
_RESULT_ROLE = Qt.ItemDataRole.UserRole


class CoverSearchDialog(QDialog):
    """Après exec() accepté : `cover` contient l'image choisie, `apply_to_album` l'option cochée."""

    def __init__(self, query: str, album: str, other_album_files: int, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Rechercher une pochette en ligne")
        self.resize(900, 650)
        self.cover: Cover | None = None
        self.description = ""

        self._settings = QSettings()
        self._network = QNetworkAccessManager(self)
        self._replies: set[QNetworkReply] = set()
        self._generation = 0  # incrémenté à chaque recherche : les réponses d'une recherche précédente sont ignorées
        self._last_request: dict[str, float] = {}
        self._result_counts: dict[str, int] = {}

        layout = QVBoxLayout(self)

        search_row = QHBoxLayout()
        self._query = QLineEdit(query)
        self._query.setPlaceholderText("Album, artiste…")
        self._query.returnPressed.connect(self._search)
        search_row.addWidget(self._query, stretch=1)
        search_button = QPushButton("Rechercher")
        search_button.clicked.connect(self._search)
        search_row.addWidget(search_button)
        layout.addLayout(search_row)

        sources_row = QHBoxLayout()
        default_sources = ",".join(s.name for s in SOURCES if s.enabled_by_default)
        enabled = str(self._settings.value("cover_sources", default_sources)).split(",")
        self._source_boxes: dict[str, QCheckBox] = {}
        self._source_status: dict[str, QLabel] = {}
        for source in SOURCES:
            box = QCheckBox(source.name)
            box.setChecked(source.name in enabled)
            box.toggled.connect(self._save_enabled_sources)
            status = QLabel()
            status.setEnabled(False)  # texte grisé
            sources_row.addWidget(box)
            sources_row.addWidget(status)
            sources_row.addSpacing(16)
            self._source_boxes[source.name] = box
            self._source_status[source.name] = status
        sources_row.addStretch(1)
        layout.addLayout(sources_row)

        self._results = QListWidget()
        self._results.setViewMode(QListWidget.ViewMode.IconMode)
        self._results.setIconSize(QSize(THUMBNAIL_SIZE, THUMBNAIL_SIZE))
        self._results.setGridSize(QSize(THUMBNAIL_SIZE + 40, THUMBNAIL_SIZE + 90))
        self._results.setResizeMode(QListWidget.ResizeMode.Adjust)
        self._results.setMovement(QListWidget.Movement.Static)
        self._results.setUniformItemSizes(True)
        self._results.setWordWrap(True)
        self._results.itemActivated.connect(self._download)  # double-clic ou Entrée
        self._results.currentItemChanged.connect(lambda: self._use_button.setEnabled(
            self._results.currentItem() is not None))
        layout.addWidget(self._results, stretch=1)

        self._message = QLabel()
        layout.addWidget(self._message)

        bottom_row = QHBoxLayout()
        self._album_box = QCheckBox(f"Appliquer aussi aux {other_album_files} autre(s) fichier(s) "
                                    f"de l'album « {album} »")
        self._album_option = bool(album) and other_album_files > 0
        self._album_box.setVisible(self._album_option)
        bottom_row.addWidget(self._album_box)
        bottom_row.addStretch(1)
        bottom_row.addWidget(QLabel("Taille max :"))
        self._max_size = QComboBox()
        for label, size in MAX_SIZES:
            self._max_size.addItem(label, size)
        saved_size = int(self._settings.value("cover_max_size", DEFAULT_MAX_SIZE))  # pyright: ignore[reportArgumentType]
        self._max_size.setCurrentIndex(max(0, self._max_size.findData(saved_size)))
        self._max_size.currentIndexChanged.connect(
            lambda: self._settings.setValue("cover_max_size", self._max_size.currentData()))
        bottom_row.addWidget(self._max_size)
        self._use_button = QPushButton("Utiliser cette image")
        self._use_button.setEnabled(False)
        self._use_button.clicked.connect(lambda: self._download(self._results.currentItem()))
        bottom_row.addWidget(self._use_button)
        cancel_button = QPushButton("Annuler")
        cancel_button.clicked.connect(self.reject)
        bottom_row.addWidget(cancel_button)
        layout.addLayout(bottom_row)

        # Pas de bouton par défaut : Entrée sert à lancer la recherche ou à choisir une vignette
        for button in (search_button, self._use_button, cancel_button):
            button.setAutoDefault(False)

        self._placeholder = QPixmap(THUMBNAIL_SIZE, THUMBNAIL_SIZE)
        self._placeholder.fill(QColor(0, 0, 0, 25))

        if query.strip():
            QTimer.singleShot(0, self._search)

    @property
    def apply_to_album(self) -> bool:
        # Pas isVisible() : il renvoie False une fois la fenêtre fermée
        return self._album_option and self._album_box.isChecked()

    def done(self, result: int) -> None:
        self._cancel_requests()
        super().done(result)

    # --- Recherche ---

    def _search(self) -> None:
        self._cancel_requests()
        self._results.clear()
        self._message.clear()
        self._result_counts.clear()
        for status in self._source_status.values():
            status.clear()
        query = self._query.text().strip()
        if not query:
            return
        generation = self._generation
        for source in SOURCES:
            if not self._source_boxes[source.name].isChecked():
                continue
            self._source_status[source.name].setText("recherche…")
            # Respecte la limite de fréquence du service (MusicBrainz : une requête par seconde)
            elapsed_ms = (time.monotonic() - self._last_request.get(source.name, 0)) * 1000
            delay = max(0, int(source.min_interval_ms - elapsed_ms))
            QTimer.singleShot(delay, lambda s=source: self._send_search(s, query, generation))

    def _send_search(self, source: CoverSource, query: str, generation: int, attempt: int = 1) -> None:
        if generation != self._generation:
            return
        self._last_request[source.name] = time.monotonic()
        reply = self._get(source.search_url(query))
        reply.finished.connect(lambda: self._on_search_finished(source, query, reply, generation, attempt))

    def _on_search_finished(self, source: CoverSource, query: str, reply: QNetworkReply, generation: int,
                            attempt: int) -> None:
        data = self._take(reply)
        if generation != self._generation:
            return
        status = self._source_status[source.name]
        if reply.error() != QNetworkReply.NetworkError.NoError:
            http_status = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
            if http_status in (429, 503) and attempt < MAX_ATTEMPTS:
                # Service saturé ou limite de fréquence atteinte : nouvel essai un peu plus tard
                status.setText("service saturé, nouvel essai…")
                QTimer.singleShot(RETRY_DELAY_MS * attempt,
                                  lambda: self._send_search(source, query, generation, attempt + 1))
                return
            if http_status in (429, 503):
                status.setText("service saturé, réessayez plus tard")
            elif http_status:
                status.setText(f"erreur {http_status}")
            else:
                status.setText("erreur réseau")
            status.setToolTip(reply.errorString())
            return
        try:
            results = source.parse(json.loads(data))
        except (ValueError, KeyError, TypeError) as error:
            status.setText("réponse illisible")
            status.setToolTip(str(error))
            return
        self._result_counts[source.name] = len(results)
        self._update_count(source.name)
        for result in results:
            self._add_result(result, generation)

    def _add_result(self, result: CoverResult, generation: int) -> None:
        # Source en premier : un titre long sur deux lignes ferait couper la fin du texte
        item = QListWidgetItem(QIcon(self._placeholder), f"{result.source} · {result.size_label}\n"
                                                         f"{result.title}\n{result.artist}")
        item.setToolTip(f"{result.title}\n{result.artist}\nSource : {result.source}\nTaille : {result.size_label}")
        item.setData(_RESULT_ROLE, result)
        self._results.addItem(item)
        reply = self._get(result.thumbnail_url)
        reply.finished.connect(lambda: self._on_thumbnail_finished(item, result, reply, generation))

    def _on_thumbnail_finished(self, item: QListWidgetItem, result: CoverResult, reply: QNetworkReply,
                               generation: int) -> None:
        data = self._take(reply)
        if generation != self._generation:
            return
        image = QImage.fromData(data) if reply.error() == QNetworkReply.NetworkError.NoError else QImage()
        if image.isNull():
            # Pas d'image (ex. album MusicBrainz sans pochette) : le résultat est retiré
            self._results.takeItem(self._results.row(item))
            self._result_counts[result.source] -= 1
            self._update_count(result.source)
            return
        item.setIcon(QIcon(QPixmap.fromImage(image)))

    def _update_count(self, source_name: str) -> None:
        count = self._result_counts[source_name]
        self._source_status[source_name].setText(f"{count} résultat{'s' if count > 1 else ''}")
        self._source_status[source_name].setToolTip("")

    # --- Téléchargement de l'image choisie ---

    def _download(self, item: QListWidgetItem | None) -> None:
        if item is None:
            return
        result: CoverResult = item.data(_RESULT_ROLE)
        self._set_busy(True)
        self._message.setText(f"Téléchargement de l'image ({result.source})…")
        self._download_from(result, 0)

    def _download_from(self, result: CoverResult, url_index: int) -> None:
        generation = self._generation
        reply = self._get(result.image_urls[url_index])
        reply.finished.connect(lambda: self._on_download_finished(result, url_index, reply, generation))

    def _on_download_finished(self, result: CoverResult, url_index: int, reply: QNetworkReply,
                              generation: int) -> None:
        data = self._take(reply)
        if generation != self._generation:
            return
        if reply.error() != QNetworkReply.NetworkError.NoError:
            if url_index + 1 < len(result.image_urls):
                self._download_from(result, url_index + 1)  # adresse suivante
                return
            self._fail(f"Téléchargement impossible : {reply.errorString()}")
            return
        image = QImage.fromData(data)
        try:
            self.cover = cover_from_bytes(data, self._max_size.currentData())
        except ValueError as error:
            self._fail(f"Image illisible : {error}")
            return
        self.description = f"{result.source}, {image.width()}×{image.height()}"
        self.accept()

    def _fail(self, message: str) -> None:
        self._set_busy(False)
        self._message.setText(message)

    def _set_busy(self, busy: bool) -> None:
        self._results.setEnabled(not busy)
        self._use_button.setEnabled(not busy and self._results.currentItem() is not None)

    # --- Réseau ---

    def _get(self, url: str) -> QNetworkReply:
        request = QNetworkRequest(QUrl(url))
        request.setRawHeader(b"User-Agent", USER_AGENT)
        request.setTransferTimeout(REQUEST_TIMEOUT_MS)
        reply = self._network.get(request)
        self._replies.add(reply)
        return reply

    def _take(self, reply: QNetworkReply) -> bytes:
        """Lit une réponse terminée et la libère."""
        self._replies.discard(reply)
        reply.deleteLater()
        return bytes(reply.readAll().data())

    def _cancel_requests(self) -> None:
        self._generation += 1
        for reply in list(self._replies):
            reply.abort()  # émet finished : la réponse est ignorée grâce au numéro de génération
        self._replies.clear()
        self._set_busy(False)

    def _save_enabled_sources(self) -> None:
        enabled = [name for name, box in self._source_boxes.items() if box.isChecked()]
        self._settings.setValue("cover_sources", ",".join(enabled))
