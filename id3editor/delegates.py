"""Délégués du tableau : affichage des pochettes et édition du genre."""
from __future__ import annotations

from PySide6.QtCore import QAbstractItemModel, QModelIndex, QPersistentModelIndex, QRect, Qt
from PySide6.QtGui import QPainter, QPalette
from PySide6.QtWidgets import QApplication, QComboBox, QStyle, QStyledItemDelegate, QStyleOptionViewItem, QWidget

from .table_model import COVER_ROLE

_Index = QModelIndex | QPersistentModelIndex

COVER_MARGIN = 6  # espace entre la pochette et le bord de la cellule, où apparaît la sélection


class CoverDelegate(QStyledItemDelegate):
    """Dessine la pochette à la taille de la cellule, en gardant ses proportions."""

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: _Index) -> None:
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        style = opt.widget.style() if opt.widget else QApplication.style()
        # Fond de la cellule (sélection, couleur alternée), dessiné comme une cellule texte vide :
        # avec le style Windows 11, PE_PanelItemViewItem seul ne dessine pas le fond de sélection
        opt.text = ""
        style.drawControl(QStyle.ControlElement.CE_ItemViewItem, opt, painter, opt.widget)

        # Marge : la sélection reste visible tout autour de l'image
        rect: QRect = opt.rect.adjusted(COVER_MARGIN, COVER_MARGIN, -COVER_MARGIN, -COVER_MARGIN)
        if rect.isEmpty():
            return
        pixmap = index.data(COVER_ROLE)
        if pixmap is None:
            painter.save()
            painter.setPen(opt.palette.color(QPalette.ColorRole.PlaceholderText))
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, "—")
            painter.restore()
            return

        ratio = painter.device().devicePixelRatioF()
        scaled = pixmap.scaled(rect.size() * ratio, Qt.AspectRatioMode.KeepAspectRatio,
                               Qt.TransformationMode.SmoothTransformation)
        scaled.setDevicePixelRatio(ratio)
        size = scaled.deviceIndependentSize().toSize()
        x = rect.x() + (rect.width() - size.width()) // 2
        y = rect.y() + (rect.height() - size.height()) // 2
        painter.drawPixmap(x, y, scaled)


class GenreDelegate(QStyledItemDelegate):
    """Éditeur du genre : liste de genres proposés, saisie libre possible."""

    def __init__(self, genres: list[str], parent=None) -> None:
        super().__init__(parent)
        self._genres = genres

    def createEditor(self, parent: QWidget, option: QStyleOptionViewItem, index: _Index) -> QWidget:
        combo = QComboBox(parent)
        combo.setEditable(True)
        combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        combo.addItems(self._genres)
        return combo

    def setEditorData(self, editor: QWidget, index: _Index) -> None:
        assert isinstance(editor, QComboBox)
        editor.setCurrentText(index.data(Qt.ItemDataRole.EditRole) or "")

    def setModelData(self, editor: QWidget, model: QAbstractItemModel, index: _Index) -> None:
        assert isinstance(editor, QComboBox)
        model.setData(index, editor.currentText(), Qt.ItemDataRole.EditRole)
