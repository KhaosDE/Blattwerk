"""Seitenvorschau am Rand: springen, auswählen, Seiten mit der Maus verschieben.

Bilder entstehen erst, wenn sie sichtbar werden.
"""

from PySide6.QtCore import (QAbstractListModel, QItemSelection, QItemSelectionModel, QMimeData,
                            QModelIndex, QPoint, QRect, QSize, Qt, QTimer, Signal)
from PySide6.QtGui import QColor, QDrag, QKeySequence, QPainter, QPen, QPixmap
from PySide6.QtPdf import QPdfPageRenderer
from PySide6.QtWidgets import QAbstractItemView, QListView

from blattwerk.ansicht import zeichenoptionen

BILD = QSize(120, 160)
SEITEN = "application/x-blattwerk-seiten"
ROLLZONE = 40


class _Modell(QAbstractListModel):
    """Die Bilder hängen am Schlüssel einer Seite, nicht an ihrem Platz. So müssen sie nach
    dem Verschieben nicht neu gezeichnet werden."""

    def __init__(self, dokument, schluessel, parent):
        super().__init__(parent)
        self._dichte = parent.devicePixelRatioF()
        self._bilder = {}
        self._laufend = {}
        self._dokument = dokument
        self._schluessel = schluessel
        self.zeichner = QPdfPageRenderer(self)
        self.zeichner.setRenderMode(QPdfPageRenderer.RenderMode.MultiThreaded)
        self.zeichner.setDocument(dokument)
        self.zeichner.pageRendered.connect(self._fertig)

    def setze_dokument(self, dokument, schluessel):
        self.beginResetModel()
        for unfertig in self._laufend.values():
            self._bilder.pop(unfertig, None)
        self._laufend.clear()
        self._dokument = dokument
        self._schluessel = schluessel
        self.zeichner.setDocument(dokument)
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self._schluessel)

    def data(self, index, rolle=Qt.ItemDataRole.DisplayRole):
        nr = index.row()
        if rolle == Qt.ItemDataRole.DisplayRole:
            return str(nr + 1)
        if rolle == Qt.ItemDataRole.DecorationRole:
            schluessel = self._schluessel[nr]
            if schluessel not in self._bilder:
                groesse = self._groesse(nr)
                self._bilder[schluessel] = self._auf_flaeche(groesse)
                nummer = self.zeichner.requestPage(nr, groesse, zeichenoptionen())
                self._laufend[nummer] = schluessel
            return self._bilder[schluessel]
        return None

    def _groesse(self, nr):
        groesse = self._dokument.pagePointSize(nr).toSize().expandedTo(QSize(1, 1))
        return groesse.scaled(BILD * self._dichte,
                              Qt.AspectRatioMode.KeepAspectRatio).expandedTo(QSize(1, 1))

    def _auf_flaeche(self, groesse, bild=None):
        """Weiße Seite mitten auf einer für alle Seiten gleich großen Fläche."""
        flaeche = QPixmap(BILD * self._dichte)
        flaeche.fill(Qt.GlobalColor.transparent)
        ort = QRect(QPoint((flaeche.width() - groesse.width()) // 2,
                           (flaeche.height() - groesse.height()) // 2), groesse)
        maler = QPainter(flaeche)
        maler.fillRect(ort, Qt.GlobalColor.white)
        if bild is not None:
            maler.drawImage(ort, bild)
        maler.end()
        flaeche.setDevicePixelRatio(self._dichte)
        return flaeche

    def _fertig(self, nr, groesse, bild, _optionen, nummer):
        schluessel = self._laufend.pop(nummer, None)
        if schluessel is None or bild.isNull():
            return
        self._bilder[schluessel] = self._auf_flaeche(groesse, bild)
        self.dataChanged.emit(self.index(nr), self.index(nr), [Qt.ItemDataRole.DecorationRole])


class Vorschau(QListView):
    seite_gewaehlt = Signal(int)
    verschoben = Signal(list, int)
    loeschen = Signal()

    def __init__(self, dokument, schluessel, parent=None):
        super().__init__(parent)
        self._modell = _Modell(dokument, schluessel, self)
        self._klickt = False
        self._einfuegen_vor = None
        self._zieht_bei = None
        self._rolltakt = QTimer(self)
        self._rolltakt.setInterval(30)
        self._rolltakt.timeout.connect(self._rolle_am_rand)
        self.setModel(self._modell)
        self.setViewMode(QListView.ViewMode.IconMode)
        self.setFlow(QListView.Flow.TopToBottom)
        self.setWrapping(False)
        self.setMovement(QListView.Movement.Static)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setSelectionRectVisible(False)
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.viewport().setAcceptDrops(True)
        self.setUniformItemSizes(True)
        self.setIconSize(BILD)
        self.setGridSize(QSize(BILD.width() + 30, BILD.height() + 34))
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setMinimumWidth(BILD.width() + 60)
        palette = self.palette()
        palette.setColor(palette.ColorRole.Base, QColor(232, 234, 237))
        palette.setColor(palette.ColorRole.Text, QColor(30, 30, 30))
        self.setPalette(palette)
        self.clicked.connect(self._geklickt)
        self.activated.connect(self._geklickt)

    def _geklickt(self, index):
        self._klickt = True  # die Auswahl hat der Klick schon gesetzt
        try:
            self.seite_gewaehlt.emit(index.row())
        finally:
            self._klickt = False

    def zeige_seite(self, nr):
        """Folgt der Seitenansicht. Eine Auswahl mehrerer Seiten bleibt dabei bestehen."""
        index = self._modell.index(nr)
        flagge = QItemSelectionModel.SelectionFlag
        mehrere = self._klickt or len(self.auswahl()) > 1
        # nicht self.setCurrentIndex: das wertet Strg und Umschalt aus, auch bei Strg+R
        self.selectionModel().setCurrentIndex(
            index, flagge.NoUpdate if mehrere else flagge.ClearAndSelect)
        self.scrollTo(index)

    def auswahl(self):
        return sorted(i.row() for i in self.selectionModel().selectedIndexes())

    def setze_dokument(self, dokument, schluessel, auswahl):
        self._modell.setze_dokument(dokument, schluessel)
        gewaehlt = QItemSelection()
        for nr in auswahl:
            gewaehlt.select(self._modell.index(nr), self._modell.index(nr))
        self.selectionModel().select(gewaehlt, QItemSelectionModel.SelectionFlag.ClearAndSelect)

    def keyPressEvent(self, ereignis):
        if ereignis.matches(QKeySequence.StandardKey.Delete):
            self.loeschen.emit()
        else:
            super().keyPressEvent(ereignis)

    # --- Seiten ziehen. Dateien von außen gehen weiter an das Hauptfenster. -------

    def startDrag(self, _aktionen):
        seiten = self.auswahl()
        if not seiten:
            return
        daten = QMimeData()
        daten.setData(SEITEN, b"")
        zug = QDrag(self)
        zug.setMimeData(daten)
        bild = self._modell.data(self._modell.index(seiten[0]), Qt.ItemDataRole.DecorationRole)
        zug.setPixmap(bild.scaledToHeight(bild.height() // 2,
                                          Qt.TransformationMode.SmoothTransformation))
        zug.exec(Qt.DropAction.MoveAction)
        self._ziehen_beendet()

    def _eigene_seiten(self, ereignis):
        return ereignis.source() is self and ereignis.mimeData().hasFormat(SEITEN)

    def _platz(self, punkt):
        oben = self.visualRect(self._modell.index(0)).top()
        nr = round((punkt.y() - oben) / self.gridSize().height())
        return min(self._modell.rowCount(), max(0, nr))

    def dragEnterEvent(self, ereignis):
        if self._eigene_seiten(ereignis):
            ereignis.acceptProposedAction()
        else:
            ereignis.ignore()

    def dragMoveEvent(self, ereignis):
        if not self._eigene_seiten(ereignis):
            ereignis.ignore()
            return
        self._zieht_bei = ereignis.position().toPoint()
        self._einfuegen_vor = self._platz(self._zieht_bei)
        self._rolltakt.start()
        self.viewport().update()
        ereignis.acceptProposedAction()

    def dragLeaveEvent(self, _ereignis):
        self._ziehen_beendet()

    def dropEvent(self, ereignis):
        if not self._eigene_seiten(ereignis):
            ereignis.ignore()
            return
        vor = self._platz(ereignis.position().toPoint())
        ereignis.acceptProposedAction()
        self._ziehen_beendet()
        seiten = self.auswahl()
        # erst nach dem Ziehen umbauen, der Vorgang braucht die Liste noch
        QTimer.singleShot(0, self, lambda: self.verschoben.emit(seiten, vor))

    def _ziehen_beendet(self):
        self._rolltakt.stop()
        self._zieht_bei = self._einfuegen_vor = None
        self.viewport().update()

    def _rolle_am_rand(self):
        if self._zieht_bei is None:
            return
        y, leiste = self._zieht_bei.y(), self.verticalScrollBar()
        schritt = -12 if y < ROLLZONE else 12 if y > self.viewport().height() - ROLLZONE else 0
        if schritt:
            leiste.setValue(leiste.value() + schritt)
            self._einfuegen_vor = self._platz(self._zieht_bei)
            self.viewport().update()

    def paintEvent(self, ereignis):
        super().paintEvent(ereignis)
        if self._einfuegen_vor is None:
            return
        y = (self.visualRect(self._modell.index(0)).top()
             + self._einfuegen_vor * self.gridSize().height())
        y = min(self.viewport().height() - 2, max(1, y))
        maler = QPainter(self.viewport())
        maler.setPen(QPen(QColor(0, 103, 192), 3))
        maler.drawLine(QPoint(6, y), QPoint(self.viewport().width() - 6, y))
        maler.end()

    def schliessen(self):
        self._rolltakt.stop()
        self._modell.zeichner.setDocument(None)
        self.setModel(None)
        self._modell.deleteLater()
