"""Génère assets/icon.ico (note de musique sur fond orange arrondi). À relancer seulement pour changer l'icône."""
import sys
from pathlib import Path

from PySide6.QtCore import QBuffer, QIODevice, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QImage, QLinearGradient, QPainter
from PySide6.QtWidgets import QApplication

SIZES = [16, 24, 32, 48, 64, 128, 256]
OUTPUT = Path(__file__).resolve().parent.parent / "assets" / "icon.ico"


def render(size: int) -> QImage:
    image = QImage(size, size, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    gradient = QLinearGradient(0, 0, 0, size)
    gradient.setColorAt(0, QColor("#f5b841"))
    gradient.setColorAt(1, QColor("#d9822b"))
    painter.setBrush(gradient)
    painter.setPen(Qt.PenStyle.NoPen)
    margin = size * 0.04
    painter.drawRoundedRect(QRectF(margin, margin, size - 2 * margin, size - 2 * margin), size * 0.2, size * 0.2)
    font = QFont("Segoe UI Symbol")
    font.setPixelSize(int(size * 0.72))
    painter.setFont(font)
    painter.setPen(QColor("white"))
    painter.drawText(QRectF(0, -size * 0.03, size, size), Qt.AlignmentFlag.AlignCenter, "♫")
    painter.end()
    return image


def png_bytes(image: QImage) -> bytes:
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, "PNG")
    return bytes(buffer.data().data())


def write_ico(images: list[QImage], path: Path) -> None:
    """Fichier ICO multi-tailles, chaque taille stockée en PNG (format accepté depuis Windows Vista)."""
    entries = [png_bytes(image) for image in images]
    header = (0).to_bytes(2, "little") + (1).to_bytes(2, "little") + len(entries).to_bytes(2, "little")
    offset = 6 + 16 * len(entries)
    directory = b""
    for image, data in zip(images, entries):
        side = image.width() if image.width() < 256 else 0  # 0 signifie 256
        directory += bytes([side, side, 0, 0]) + (1).to_bytes(2, "little") + (32).to_bytes(2, "little")
        directory += len(data).to_bytes(4, "little") + offset.to_bytes(4, "little")
        offset += len(data)
    path.parent.mkdir(exist_ok=True)
    path.write_bytes(header + directory + b"".join(entries))


if __name__ == "__main__":
    app = QApplication(sys.argv)
    write_ico([render(size) for size in SIZES], OUTPUT)
    print(f"Icône écrite : {OUTPUT}")
