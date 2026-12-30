"""Fortlaufende Seitenansicht mit Zoom, Suche und Links.

QPdfView aus Qt reicht nicht: Es zeigt keine Anmerkungen und öffnet Weblinks ohne Rückfrage.
"""

import time
from collections import OrderedDict

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtPdf import (QPdfDocumentRenderOptions, QPdfLinkModel, QPdfPageRenderer,
                           QPdfSearchModel)
from PySide6.QtWidgets import QAbstractScrollArea

PUNKT = 96 / 72  # Bildpunkte je PDF-Punkt bei 100 %
RAND = 12
ZOOM_MIN, ZOOM_MAX = 0.1, 6.0
KACHEL_GRENZE = 8_000_000  # größere Seiten werden nur im sichtbaren Ausschnitt gerechnet
RASTER = 512
SPEICHER_GRENZE = 256 * 1024 * 1024
GLEICHZEITIG = 2


class Zoomart:
    FREI, BREITE, SEITE = "frei", "breite", "seite"


def zeichenoptionen(ganz=None, ausschnitt=None):
    optionen = QPdfDocumentRenderOptions()
    optionen.setRenderFlags(QPdfDocumentRenderOptions.RenderFlag.Annotations)
    if ausschnitt is not None:
        optionen.setScaledSize(ganz)
        optionen.setScaledClipRect(ausschnitt)
    return optionen


class Seitenansicht(QAbstractScrollArea):
    seite_geaendert = Signal(int)
    zoom_geaendert = Signal()
    suche_geaendert = Signal()
    weblink = Signal(str)
    erste_seite_gezeigt = Signal()

    def __init__(self, dokument, parent=None):
        super().__init__(parent)
        self.dokument = dokument
        self.zoomart = Zoomart.BREITE
        self.zoom = 1.0
        self._groessen = [dokument.pagePointSize(i) for i in range(dokument.pageCount())]
        self._oben = []
        self._seite = 0
        self._bilder = OrderedDict()
        self._belegt = 0
        self._laufend = {}
        self._gezeigt = False
        self._druckpunkt = None

        self._zeichner = QPdfPageRenderer(self)
        self._zeichner.setRenderMode(QPdfPageRenderer.RenderMode.MultiThreaded)
        self._zeichner.setDocument(dokument)
        self._zeichner.pageRendered.connect(self._bild_fertig)

        self._links = self._suche = None
        self._verbinde_modelle()
        self._suchseite = 0
        self._springt = True
        self._suchtakt = QTimer(self)  # Abstand 0: läuft, sobald das Fenster nichts zu tun hat
        self._suchtakt.timeout.connect(self._suche_weiter)
        self.treffer = []
        self.treffer_nr = -1
        self.sucht = False

        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        self.viewport().setMouseTracking(True)
        self.verticalScrollBar().valueChanged.connect(self._gerollt)
        self._anordnen()

    def _verbinde_modelle(self):
        for altes in (self._links, self._suche):
            if altes is not None:
                altes.setDocument(None)
                altes.deleteLater()
        self._links = QPdfLinkModel(self)
        self._links.setDocument(self.dokument)
        self._suche = QPdfSearchModel(self)
        self._suche.setDocument(self.dokument)

    def setze_dokument(self, dokument, seite):
        """Zeigt nach einer Änderung den neuen Stand; Zoom und Suchtext bleiben."""
        text = self.suchtext()
        self.dokument = dokument
        self._zeichner.setDocument(dokument)
        self._verbinde_modelle()
        self._groessen = [dokument.pagePointSize(i) for i in range(dokument.pageCount())]
        self._bilder.clear()
        self._belegt = 0
        self._laufend.clear()
        self._seite = min(self._seite, self.seitenzahl() - 1)
        self._anordnen()
        self.gehe_zu(seite)
        self.suche(text, springe=False)

    # --- Anordnung ---------------------------------------------------------

    def seitenzahl(self):
        return len(self._groessen)

    def seite(self):
        return self._seite

    def _seitengroesse(self, nr):
        punkte = self._groessen[nr]
        return QSize(max(1, round(punkte.width() * PUNKT * self.zoom)),
                     max(1, round(punkte.height() * PUNKT * self.zoom)))

    def seitenrechteck(self, nr):
        """Lage der Seite im Fenster."""
        groesse = self._seitengroesse(nr)
        breite = max(self._breite, self.viewport().width())
        return QRect(QPoint((breite - groesse.width()) // 2 - self.horizontalScrollBar().value(),
                            self._oben[nr] - self.verticalScrollBar().value()), groesse)

    def _anordnen(self):
        breiteste = max(g.width() for g in self._groessen) * PUNKT
        hoechste = max(g.height() for g in self._groessen) * PUNKT
        platz = self.viewport().size()
        if self.zoomart != Zoomart.FREI:
            zoom = (platz.width() - 2 * RAND) / max(1, breiteste)
            if self.zoomart == Zoomart.SEITE:
                zoom = min(zoom, (platz.height() - 2 * RAND) / max(1, hoechste))
            self.zoom = min(ZOOM_MAX, max(ZOOM_MIN, zoom))
        self._oben = []
        y = RAND
        self._breite = 0
        for nr in range(self.seitenzahl()):
            groesse = self._seitengroesse(nr)
            self._oben.append(y)
            y += groesse.height() + RAND
            self._breite = max(self._breite, groesse.width() + 2 * RAND)
        senkrecht, waagrecht = self.verticalScrollBar(), self.horizontalScrollBar()
        senkrecht.setRange(0, max(0, y - platz.height()))
        senkrecht.setPageStep(platz.height())
        senkrecht.setSingleStep(48)
        waagrecht.setRange(0, max(0, self._breite - platz.width()))
        waagrecht.setPageStep(platz.width())
        waagrecht.setSingleStep(48)
        self.viewport().update()

    def _sichtbare_seiten(self):
        flaeche = self.viewport().rect()
        return [nr for nr in range(self.seitenzahl())
                if self._oben[nr] < self.verticalScrollBar().value() + flaeche.height()
                and self.seitenrechteck(nr).intersects(flaeche)]

    def _gerollt(self):
        # Aktuell ist die Seite, die das obere Drittel des Fensters erreicht hat;
        # ganz am Ende die letzte.
        leiste = self.verticalScrollBar()
        grenze = leiste.value() + self.viewport().height() // 3
        nr = 0
        for i, oben in enumerate(self._oben):
            if oben <= grenze:
                nr = i
        if leiste.maximum() > 0 and leiste.value() == leiste.maximum():
            nr = self.seitenzahl() - 1
        self._setze_seite(nr)
        self.viewport().update()

    def _setze_seite(self, nr):
        if nr != self._seite:
            self._seite = nr
            self.seite_geaendert.emit(nr)

    def gehe_zu(self, nr):
        nr = min(self.seitenzahl() - 1, max(0, nr))
        self.verticalScrollBar().setValue(self._oben[nr] - RAND)
        self._setze_seite(nr)  # kurze Seiten am Ende erreichen den oberen Rand nicht

    def _zeige_bereich(self, nr, bereich):
        """Rollt so, dass der Bereich (in PDF-Punkten) sichtbar ist."""
        faktor = PUNKT * self.zoom
        lage = self.seitenrechteck(nr)
        mitte = QPointF(lage.topLeft()) + bereich.center() * faktor
        if not self.viewport().rect().adjusted(20, 20, -20, -20).contains(mitte.toPoint()):
            platz = self.viewport().size()
            for leiste, wert, halb in (
                    (self.verticalScrollBar(), mitte.y(), platz.height() / 3),
                    (self.horizontalScrollBar(), mitte.x(), platz.width() / 2)):
                leiste.setValue(round(leiste.value() + wert - halb))
        self._setze_seite(nr)

    # --- Zoom --------------------------------------------------------------

    def setze_zoomart(self, art):
        seite = self._seite
        self.zoomart = art
        self._anordnen()
        self.gehe_zu(seite)
        self.zoom_geaendert.emit()

    def setze_zoom(self, zoom, punkt=None):
        """Fester Zoom; die Stelle unter „punkt“ bleibt an ihrem Platz."""
        if punkt is None:
            punkt = QPointF(self.viewport().width() / 2, self.viewport().height() / 3)
        nr = self._seite
        for i in self._sichtbare_seiten():
            if self.seitenrechteck(i).top() <= punkt.y():
                nr = i
        lage = self.seitenrechteck(nr)
        anteil_x = (punkt.x() - lage.left()) / lage.width()
        anteil_y = (punkt.y() - lage.top()) / lage.height()
        self.zoomart = Zoomart.FREI
        self.zoom = min(ZOOM_MAX, max(ZOOM_MIN, zoom))
        self._anordnen()
        lage = self.seitenrechteck(nr)
        for leiste, ziel, ist in (
                (self.horizontalScrollBar(), lage.left() + anteil_x * lage.width(), punkt.x()),
                (self.verticalScrollBar(), lage.top() + anteil_y * lage.height(), punkt.y())):
            leiste.setValue(round(leiste.value() + ziel - ist))
        self.zoom_geaendert.emit()

    def groesser(self):
        self.setze_zoom(self.zoom * 1.2)

    def kleiner(self):
        self.setze_zoom(self.zoom / 1.2)

    # --- Zeichnen ----------------------------------------------------------

    def _kachel(self, nr):
        """Schlüssel (Seite, Breite, Höhe, Ausschnitt) in Gerätebildpunkten."""
        dichte = self.viewport().devicePixelRatioF()
        lage = self.seitenrechteck(nr)
        ganz = QSize(max(1, round(lage.width() * dichte)), max(1, round(lage.height() * dichte)))
        if ganz.width() * ganz.height() <= KACHEL_GRENZE:
            return nr, ganz.width(), ganz.height(), None
        sichtbar = self.viewport().rect().intersected(lage).translated(-lage.topLeft())
        x1 = int(sichtbar.left() * dichte) // RASTER * RASTER
        y1 = int(sichtbar.top() * dichte) // RASTER * RASTER
        x2 = min(ganz.width(), -(-int((sichtbar.right() + 1) * dichte + 1) // RASTER) * RASTER)
        y2 = min(ganz.height(), -(-int((sichtbar.bottom() + 1) * dichte + 1) // RASTER) * RASTER)
        return nr, ganz.width(), ganz.height(), (x1, y1, x2 - x1, y2 - y1)

    def _anfordern(self):
        if self._zeichner is None:
            return
        for nr in self._sichtbare_seiten():
            if len(self._laufend) >= GLEICHZEITIG:
                return
            kachel = self._kachel(nr)
            if kachel in self._bilder or kachel in self._laufend.values():
                continue
            _, breite, hoehe, teil = kachel
            if teil:
                ausschnitt = QRect(*teil)
                nummer = self._zeichner.requestPage(
                    nr, ausschnitt.size(), zeichenoptionen(QSize(breite, hoehe), ausschnitt))
            else:
                nummer = self._zeichner.requestPage(nr, QSize(breite, hoehe), zeichenoptionen())
            if nummer:
                self._laufend[nummer] = kachel

    def _bild_fertig(self, _seite, _groesse, bild, _optionen, nummer):
        kachel = self._laufend.pop(nummer, None)
        if kachel is None:
            return
        self._bilder[kachel] = bild
        self._belegt += bild.sizeInBytes()
        while self._belegt > SPEICHER_GRENZE and len(self._bilder) > 4:
            _, altes = self._bilder.popitem(last=False)
            self._belegt -= altes.sizeInBytes()
        self.viewport().update()

    def paintEvent(self, _ereignis):
        maler = QPainter(self.viewport())
        maler.fillRect(self.viewport().rect(), QColor(120, 124, 130))
        maler.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        fertig = True
        for nr in self._sichtbare_seiten():
            lage = self.seitenrechteck(nr)
            maler.fillRect(lage, Qt.GlobalColor.white)
            kachel = self._kachel(nr)
            bild = self._bilder.get(kachel)
            if bild is None:
                fertig = False
                # bis das scharfe Bild da ist: vorhandenes Bild der Seite gestreckt zeigen
                kachel = next((k for k in reversed(self._bilder) if k[0] == nr), None)
                bild = self._bilder.get(kachel)
            else:
                self._bilder.move_to_end(kachel)
            if bild is not None:
                if bild.isNull():
                    maler.setPen(Qt.GlobalColor.darkRed)
                    maler.drawText(lage, Qt.AlignmentFlag.AlignCenter,
                                   "Diese Seite lässt sich nicht darstellen.")
                else:
                    self._male_bild(maler, lage, kachel, bild)
            self._male_treffer(maler, nr, lage)
        maler.end()
        if fertig and not self._gezeigt:
            self._gezeigt = True
            self.erste_seite_gezeigt.emit()
        if not fertig:
            self._anfordern()

    @staticmethod
    def _male_bild(maler, lage, kachel, bild):
        _, breite, hoehe, teil = kachel
        if teil is None:
            maler.drawImage(QRectF(lage), bild)
            return
        fx, fy = lage.width() / breite, lage.height() / hoehe
        x, y, b, h = teil
        maler.drawImage(QRectF(lage.left() + x * fx, lage.top() + y * fy, b * fx, h * fy), bild)

    def _male_treffer(self, maler, nr, lage):
        faktor = PUNKT * self.zoom
        maler.setPen(Qt.PenStyle.NoPen)
        maler.setCompositionMode(QPainter.CompositionMode.CompositionMode_Multiply)
        for i, (seite, rechtecke) in enumerate(self.treffer):
            if seite != nr:
                continue
            maler.setBrush(QColor(255, 165, 60) if i == self.treffer_nr else QColor(255, 240, 120))
            for r in rechtecke:
                maler.drawRect(QRectF(lage.left() + r.x() * faktor, lage.top() + r.y() * faktor,
                                      r.width() * faktor, r.height() * faktor))
        maler.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)

    # --- Suche -------------------------------------------------------------

    def suche(self, text, springe=True):
        self._springt = springe
        self.treffer, self.treffer_nr = [], -1
        self._suchseite = 0
        self.sucht = bool(text)
        self._suche.setSearchString(text)
        if self.sucht:
            self._suchtakt.start()
        else:
            self._suchtakt.stop()
        self.suche_geaendert.emit()
        self.viewport().update()

    def suchtext(self):
        return self._suche.searchString()

    def _suche_weiter(self):
        """Durchsucht einige Seiten. Von selbst schafft QPdfSearchModel nur etwa zehn
        Seiten je Sekunde; die direkte Abfrage je Seite ist viel schneller."""
        ende = time.monotonic() + 0.02
        while self._suchseite < self.seitenzahl():
            for fund in self._suche.resultsOnPage(self._suchseite):
                self.treffer.append((self._suchseite, list(fund.rectangles())))
            self._suchseite += 1
            if time.monotonic() > ende:
                return
        self._suchtakt.stop()
        self.sucht = False
        if self.treffer:
            ab_hier = (i for i, t in enumerate(self.treffer) if t[0] >= self._seite)
            self.treffer_nr = next(ab_hier, 0)
            if self._springt:
                self._springe(self.treffer_nr)
            self.viewport().update()
        self.suche_geaendert.emit()

    def naechster_treffer(self, schritt=1):
        if self.treffer and not self.sucht:
            self._springe((self.treffer_nr + schritt) % len(self.treffer))
            self.suche_geaendert.emit()

    def _springe(self, nr):
        self.treffer_nr = nr
        seite, rechtecke = self.treffer[nr]
        self._zeige_bereich(seite, rechtecke[0] if rechtecke else QRectF())
        self.viewport().update()

    # --- Eingaben ----------------------------------------------------------

    def _link_bei(self, punkt):
        for nr in self._sichtbare_seiten():
            lage = self.seitenrechteck(nr)
            if lage.contains(punkt.toPoint()):
                if self._links.page() != nr:
                    self._links.setPage(nr)
                link = self._links.linkAt((punkt - QPointF(lage.topLeft())) / (PUNKT * self.zoom))
                return link if link.isValid() or not link.url().isEmpty() else None
        return None

    def mousePressEvent(self, ereignis):
        self._druckpunkt = ereignis.position()

    def mouseMoveEvent(self, ereignis):
        link = self._link_bei(ereignis.position())
        self.viewport().setCursor(Qt.CursorShape.PointingHandCursor if link
                                  else Qt.CursorShape.ArrowCursor)
        self.viewport().setToolTip(link.url().toString() if link else "")

    def mouseReleaseEvent(self, ereignis):
        start, self._druckpunkt = self._druckpunkt, None
        if (ereignis.button() != Qt.MouseButton.LeftButton or start is None
                or (ereignis.position() - start).manhattanLength() > 6):
            return
        link = self._link_bei(ereignis.position())
        if link is None:
            return
        if not link.url().isEmpty():
            self.weblink.emit(link.url().toString())
        elif 0 <= link.page() < self.seitenzahl():
            self.gehe_zu(link.page())

    def wheelEvent(self, ereignis):
        if ereignis.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.setze_zoom(self.zoom * 1.2 ** (ereignis.angleDelta().y() / 120),
                            ereignis.position())
            ereignis.accept()
        else:
            super().wheelEvent(ereignis)

    def keyPressEvent(self, ereignis):
        taste = ereignis.key()
        leiste = self.verticalScrollBar()
        if taste == Qt.Key.Key_Home:
            self.gehe_zu(0)
        elif taste == Qt.Key.Key_End:
            leiste.setValue(leiste.maximum())
        elif taste in (Qt.Key.Key_PageDown, Qt.Key.Key_Space):
            leiste.setValue(leiste.value() + leiste.pageStep() - 40)
        elif taste == Qt.Key.Key_PageUp:
            leiste.setValue(leiste.value() - leiste.pageStep() + 40)
        else:
            super().keyPressEvent(ereignis)

    def scrollContentsBy(self, _dx, _dy):
        self.viewport().update()

    def resizeEvent(self, _ereignis):
        seite = self._seite
        alt = self.zoom
        versatz = self.verticalScrollBar().value() - self._oben[seite]
        self._anordnen()
        self.verticalScrollBar().setValue(round(self._oben[seite] + versatz * self.zoom / alt))
        if alt != self.zoom:
            self.zoom_geaendert.emit()

    def schliessen(self):
        """Hintergrundarbeit beenden, bevor das Dokument verschwindet."""
        self._zeichner.setDocument(None)
        self._zeichner.deleteLater()
        self._zeichner = None
        self._suchtakt.stop()
