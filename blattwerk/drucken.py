"""Seiten auf einen Drucker ausgeben."""

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QPainter

from blattwerk.ansicht import zeichenoptionen

AUFLOESUNG = 300


class DruckFehler(Exception):
    pass


def seitenfolge(drucker, seitenzahl, aktuelle):
    """Gewählte Seiten (ab 0) in Druckreihenfolge."""
    from PySide6.QtPrintSupport import QPrinter

    art = drucker.printRange()
    if art == QPrinter.PrintRange.CurrentPage:
        seiten = [aktuelle]
    elif art == QPrinter.PrintRange.PageRange:
        bereiche = drucker.pageRanges()
        seiten = [n for n in range(seitenzahl) if bereiche.contains(n + 1)]
        if bereiche.isEmpty() and drucker.fromPage():
            seiten = list(range(drucker.fromPage() - 1, min(seitenzahl, drucker.toPage())))
    else:
        seiten = list(range(seitenzahl))
    if drucker.pageOrder() == QPrinter.PageOrder.LastPageFirst:
        seiten.reverse()
    anzahl = 1 if drucker.supportsMultipleCopies() else drucker.copyCount()
    if drucker.collateCopies():
        return seiten * anzahl
    return [n for n in seiten for _ in range(anzahl)]


def drucke(dokument, drucker, seiten, fortschritt=lambda n: True):
    """Druckt die Seiten in Originalgröße, zu große verkleinert auf den bedruckbaren
    Bereich. Querseiten werden gedreht. „fortschritt“ gibt False zurück zum Abbrechen."""
    maler = QPainter()
    if not maler.begin(drucker):
        raise DruckFehler("Der Drucker nimmt keinen Auftrag an.")
    try:
        for i, nr in enumerate(seiten):
            if not fortschritt(i):
                drucker.abort()
                return False
            if i and not drucker.newPage():
                raise DruckFehler("Der Drucker hat den Auftrag abgebrochen.")
            _drucke_seite(maler, dokument, drucker, nr)
    finally:
        maler.end()
    return True


def _drucke_seite(maler, dokument, drucker, nr):
    dichte = drucker.resolution()
    breite = drucker.pageRect(drucker.Unit.DevicePixel).width()
    hoehe = drucker.pageRect(drucker.Unit.DevicePixel).height()
    punkte = dokument.pagePointSize(nr)
    b, h = punkte.width() * dichte / 72, punkte.height() * dichte / 72
    drehen = (b > h) != (breite > hoehe)
    platz_b, platz_h = (hoehe, breite) if drehen else (breite, hoehe)
    faktor = min(1.0, platz_b / b, platz_h / h)
    ziel = QRectF(-b * faktor / 2, -h * faktor / 2, b * faktor, h * faktor)
    fein = min(1.0, AUFLOESUNG / dichte)
    groesse = QSize(max(1, round(ziel.width() * fein)), max(1, round(ziel.height() * fein)))
    bild = dokument.render(nr, groesse, zeichenoptionen())
    if bild.isNull():
        raise DruckFehler(f"Seite {nr + 1} lässt sich nicht darstellen.")
    maler.save()
    maler.translate(breite / 2, hoehe / 2)
    if drehen:
        maler.rotate(90)
    maler.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    maler.fillRect(ziel, Qt.GlobalColor.white)
    maler.drawImage(ziel, bild)
    maler.restore()
