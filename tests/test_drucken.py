import pytest
from PySide6.QtCore import QSize
from PySide6.QtGui import QPageRanges, QPageSize
from PySide6.QtPrintSupport import QPrinter

import pdfs
from blattwerk.ansicht import zeichenoptionen
from blattwerk.dokument import lade
from blattwerk.drucken import AUFLOESUNG, drucke, seitenfolge


@pytest.fixture
def drucker(tmp_path):
    d = QPrinter(QPrinter.PrinterMode.HighResolution)
    d.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
    d.setOutputFileName(str(tmp_path / "ausdruck.pdf"))
    d.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
    d.setResolution(AUFLOESUNG)
    return d


def dunkler_bereich(dokument, nr):
    """Umriss des Gedruckten in PDF-Punkten: links, oben, rechts, unten."""
    g = dokument.pagePointSize(nr).toSize()
    bild = dokument.render(nr, QSize(g.width(), g.height()), zeichenoptionen())
    orte = [(x, y) for x in range(g.width()) for y in range(g.height())
            if bild.pixelColor(x, y).alpha() > 128 and bild.pixelColor(x, y).lightness() < 128]
    xs, ys = zip(*orte)
    return min(xs), min(ys), max(xs), max(ys)


def test_ausdruck(datei, drucker):
    assert drucke(lade(datei("t.pdf", pdfs.text(3))), drucker, [0, 2])
    ergebnis = lade(drucker.outputFileName())
    assert ergebnis.pageCount() == 2
    links, oben, rechts, unten = dunkler_bereich(ergebnis, 0)
    assert 50 < links < 90 and 60 < oben < 110 and rechts < 350 and unten < 140


def test_querseite_wird_gedreht_und_verkleinert(datei, drucker):
    drucke(lade(datei("quer.pdf", pdfs.text(1, breite=1684, hoehe=1191))), drucker, [0])
    ergebnis = lade(drucker.outputFileName())
    groesse = ergebnis.pagePointSize(0)
    assert groesse.width() < groesse.height()
    links, oben, rechts, unten = dunkler_bereich(ergebnis, 0)
    assert unten - oben > rechts - links  # Schrift läuft jetzt von oben nach unten


def test_abbrechen(datei, drucker):
    assert not drucke(lade(datei("t.pdf", pdfs.text(3))), drucker, [0, 1, 2], lambda n: n < 1)


def test_seitenfolge(drucker):
    assert seitenfolge(drucker, 4, 2) == [0, 1, 2, 3]
    drucker.setPrintRange(QPrinter.PrintRange.CurrentPage)
    assert seitenfolge(drucker, 4, 2) == [2]
    drucker.setPrintRange(QPrinter.PrintRange.PageRange)
    drucker.setPageRanges(QPageRanges.fromString("1,3-9"))
    assert seitenfolge(drucker, 4, 2) == [0, 2, 3]
    drucker.setPageOrder(QPrinter.PageOrder.LastPageFirst)
    assert seitenfolge(drucker, 4, 2) == [3, 2, 0]
