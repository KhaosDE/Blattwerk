"""Seitenvorschau am Rand. Bilder entstehen erst, wenn sie sichtbar werden."""

from PySide6.QtCore import QAbstractListModel, QModelIndex, QSize, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPixmap
from PySide6.QtPdf import QPdfPageRenderer
from PySide6.QtWidgets import QListView

from blattwerk.ansicht import zeichenoptionen

BILD = QSize(120, 160)


class _Modell(QAbstractListModel):
    def __init__(self, dokument, parent):
        super().__init__(parent)
        self._dokument = dokument
        self._dichte = parent.devicePixelRatioF()
        self._bilder = {}
        self._laufend = {}
        self.zeichner = QPdfPageRenderer(self)
        self.zeichner.setRenderMode(QPdfPageRenderer.RenderMode.MultiThreaded)
        self.zeichner.setDocument(dokument)
        self.zeichner.pageRendered.connect(self._fertig)

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else self._dokument.pageCount()

    def data(self, index, rolle=Qt.ItemDataRole.DisplayRole):
        nr = index.row()
        if rolle == Qt.ItemDataRole.DisplayRole:
            return str(nr + 1)
        if rolle == Qt.ItemDataRole.DecorationRole:
            if nr not in self._bilder:
                self._bilder[nr] = self._leer(nr)
                groesse = self._bilder[nr].size()
                nummer = self.zeichner.requestPage(nr, groesse, zeichenoptionen())
                self._laufend[nummer] = nr
            return self._bilder[nr]
        return None

    def _leer(self, nr):
        groesse = self._dokument.pagePointSize(nr).toSize().expandedTo(QSize(1, 1))
        groesse = groesse.scaled(BILD * self._dichte, Qt.AspectRatioMode.KeepAspectRatio)
        bild = QPixmap(groesse.expandedTo(QSize(1, 1)))
        bild.setDevicePixelRatio(self._dichte)
        bild.fill(Qt.GlobalColor.white)
        return bild

    def _fertig(self, nr, groesse, bild, _optionen, nummer):
        if self._laufend.pop(nummer, None) is None or bild.isNull():
            return
        flaeche = QImage(groesse, QImage.Format.Format_RGB32)
        flaeche.fill(Qt.GlobalColor.white)
        maler = QPainter(flaeche)
        maler.drawImage(0, 0, bild)
        maler.end()
        fertig = QPixmap.fromImage(flaeche)
        fertig.setDevicePixelRatio(self._dichte)
        self._bilder[nr] = fertig
        self.dataChanged.emit(self.index(nr), self.index(nr), [Qt.ItemDataRole.DecorationRole])


class Vorschau(QListView):
    seite_gewaehlt = Signal(int)

    def __init__(self, dokument, parent=None):
        super().__init__(parent)
        self._modell = _Modell(dokument, self)
        self.setModel(self._modell)
        self.setViewMode(QListView.ViewMode.IconMode)
        self.setFlow(QListView.Flow.TopToBottom)
        self.setWrapping(False)
        self.setMovement(QListView.Movement.Static)
        self.setUniformItemSizes(True)
        self.setIconSize(BILD)
        self.setGridSize(QSize(BILD.width() + 30, BILD.height() + 34))
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setMinimumWidth(BILD.width() + 60)
        palette = self.palette()
        palette.setColor(palette.ColorRole.Base, QColor(232, 234, 237))
        palette.setColor(palette.ColorRole.Text, QColor(30, 30, 30))
        self.setPalette(palette)
        self.clicked.connect(lambda index: self.seite_gewaehlt.emit(index.row()))
        self.activated.connect(lambda index: self.seite_gewaehlt.emit(index.row()))

    def zeige_seite(self, nr):
        self.setCurrentIndex(self._modell.index(nr))

    def schliessen(self):
        self._modell.zeichner.setDocument(None)
        self.setModel(None)
        self._modell.deleteLater()
