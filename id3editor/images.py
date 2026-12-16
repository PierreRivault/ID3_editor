"""Conversion des images (fichier, presse-papiers, téléchargement) en pochettes."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QBuffer, QIODevice, Qt
from PySide6.QtGui import QImage

from .tracks import Cover

_JPEG_SIGNATURE = b"\xff\xd8\xff"
_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def load_cover_file(path: Path) -> Cover:
    return cover_from_bytes(path.read_bytes())


def cover_from_bytes(data: bytes, max_size: int = 0) -> Cover:
    """Pochette à partir d'un fichier image en mémoire.

    JPEG et PNG sont gardés tels quels, les autres formats convertis. Si max_size est donné et que
    l'image le dépasse, elle est réduite (et donc réencodée).
    """
    image = QImage.fromData(data)
    if image.isNull():
        raise ValueError("format d'image non reconnu")
    if max_size and max(image.width(), image.height()) > max_size:
        return cover_from_image(image.scaled(max_size, max_size, Qt.AspectRatioMode.KeepAspectRatio,
                                             Qt.TransformationMode.SmoothTransformation))
    if data.startswith(_JPEG_SIGNATURE):
        return Cover(data, "image/jpeg")
    if data.startswith(_PNG_SIGNATURE):
        return Cover(data, "image/png")
    return cover_from_image(image)


def cover_from_image(image: QImage) -> Cover:
    """Encode une image : PNG si elle a de la transparence, JPEG sinon (bien plus léger pour une photo)."""
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    if image.hasAlphaChannel():
        image.save(buffer, "PNG")
        return Cover(bytes(buffer.data().data()), "image/png")
    image.save(buffer, "JPEG", 92)
    return Cover(bytes(buffer.data().data()), "image/jpeg")
