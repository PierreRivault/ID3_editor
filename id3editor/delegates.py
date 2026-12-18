"""Délégués du tableau : affichage des pochettes et édition du genre."""
from __future__ import annotations

from PySide6.QtCore import QAbstractItemModel, QEvent, QModelIndex, QObject, QPersistentModelIndex, QRect, Qt
from PySide6.QtGui import QKeyEvent, QPainter, QPalette
from PySide6.QtWidgets import (QApplication, QComboBox, QLineEdit, QStyle, QStyledItemDelegate,
                               QStyleOptionViewItem, QWidget)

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


class _SelectionArrowFilter(QObject):
    """Flèches gauche/droite façon Windows : avec du texte sélectionné, ← place le curseur
    au début de la sélection et → à sa fin (Qt, lui, part de la position du curseur)."""

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() == QEvent.Type.KeyPress:
            # Une liste déroulante éditable garde le focus et transmet les touches à son champ texte
            line_edit = watched.lineEdit() if isinstance(watched, QComboBox) else watched
            if isinstance(line_edit, QLineEdit) and line_edit.hasSelectedText():
                assert isinstance(event, QKeyEvent)
                modifiers = event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier
                if (modifiers == Qt.KeyboardModifier.NoModifier
                        and event.key() in (Qt.Key.Key_Left, Qt.Key.Key_Right)):
                    start = line_edit.selectionStart()
                    end = start + len(line_edit.selectedText())
                    line_edit.deselect()
                    line_edit.setCursorPosition(start if event.key() == Qt.Key.Key_Left else end)
                    return True
        return super().eventFilter(watched, event)


class TextDelegate(QStyledItemDelegate):
    """Éditeur texte par défaut, avec le comportement Windows des flèches sur une sélection."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._arrow_filter = _SelectionArrowFilter(self)

    def install_arrow_filter(self, editor: QWidget | None) -> None:
        if editor is not None:
            editor.installEventFilter(self._arrow_filter)

    def createEditor(self, parent: QWidget, option: QStyleOptionViewItem, index: _Index) -> QWidget:
        editor = super().createEditor(parent, option, index)
        if isinstance(editor, QLineEdit):
            self.install_arrow_filter(editor)
        return editor


class GenreDelegate(TextDelegate):
    """Éditeur du genre : liste de genres proposés, saisie libre possible."""

    def __init__(self, genres: list[str], parent=None) -> None:
        super().__init__(parent)
        self._genres = genres

    def createEditor(self, parent: QWidget, option: QStyleOptionViewItem, index: _Index) -> QWidget:
        combo = QComboBox(parent)
        combo.setEditable(True)
        combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        combo.addItems(self._genres)
        self.install_arrow_filter(combo)
        self.install_arrow_filter(combo.lineEdit())
        return combo

    def setEditorData(self, editor: QWidget, index: _Index) -> None:
        assert isinstance(editor, QComboBox)
        editor.setCurrentText(index.data(Qt.ItemDataRole.EditRole) or "")

    def setModelData(self, editor: QWidget, model: QAbstractItemModel, index: _Index) -> None:
        assert isinstance(editor, QComboBox)
        model.setData(index, editor.currentText(), Qt.ItemDataRole.EditRole)
