import pytest
from PySide6.QtCore import QMimeData, QPoint, QPointF, Qt, QUrl
from PySide6.QtGui import QDesktopServices, QDragEnterEvent, QDragMoveEvent, QDropEvent, QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

import pdfs
from blattwerk.ansicht import KACHEL_GRENZE, PUNKT, RAND, ZOOM_MAX


@pytest.fixture
def geoeffnete_links(monkeypatch):
    offen = []
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda url: offen.append(url.toString()))
    return offen


def farbe(ansicht, nr, x, y):
    """Farbe an einer Stelle der Seite (in PDF-Punkten), so wie sie im Fenster steht."""
    ort = ansicht.seitenrechteck(nr).topLeft() + (QPointF(x, y) * PUNKT * ansicht.zoom).toPoint()
    aufnahme = ansicht.viewport().grab().toImage()
    return aufnahme.pixelColor(ort * aufnahme.devicePixelRatio()).getRgb()[:3]


def klicke(ansicht, x, y):
    ort = ansicht.seitenrechteck(0).topLeft() + (QPointF(x, y) * PUNKT * ansicht.zoom).toPoint()
    QTest.mouseClick(ansicht.viewport(), Qt.MouseButton.LeftButton, pos=ort)


def test_reiter_und_zuletzt(fenster, datei):
    a, b = datei("a.pdf", pdfs.text(1)), datei("b.pdf", pdfs.text(2))
    fenster.oeffne_alle([a, b, a])
    assert [fenster.reiter.tabText(i) for i in range(fenster.reiter.count())] == ["a.pdf", "b.pdf"]
    assert fenster.aktuell().pfad == a
    assert fenster.zuletzt() == [str(b), str(a)]
    fenster._fuelle_zuletzt()
    assert fenster.zuletzt_menue.actions()[0].text() == str(b)
    fenster.schliesse_reiter(0)
    fenster.schliesse_reiter(0)
    assert fenster.aktuell() is None
    assert not fenster.suchfeld.isEnabled()


def test_geaenderte_datei_wird_neu_geladen(fenster, datei):
    fenster.oeffne(datei("a.pdf", pdfs.text(1)))
    fenster.oeffne(datei("a.pdf", pdfs.text(5)))
    assert fenster.reiter.count() == 1
    assert fenster.aktuell().ansicht.seitenzahl() == 5


@pytest.mark.parametrize("taste", [Qt.KeyboardModifier.NoModifier,
                                   Qt.KeyboardModifier.ShiftModifier])
def test_ziehen_ins_fenster_verschiebt_nie(fenster, text_pdf, warte, taste):
    daten = QMimeData()
    daten.setUrls([QUrl.fromLocalFile(str(text_pdf))])
    alle = Qt.DropAction.CopyAction | Qt.DropAction.MoveAction | Qt.DropAction.LinkAction
    links_unten = Qt.MouseButton.LeftButton
    for _ in range(2):  # leeres Fenster, danach über der Seitenansicht
        ziel = fenster.childAt(fenster.width() // 2, fenster.height() // 2)
        while not ziel.acceptDrops():
            ziel = ziel.parentWidget()
        assert ziel is fenster
        for ereignis in (QDragEnterEvent(QPoint(50, 50), alle, daten, links_unten, taste),
                         QDragMoveEvent(QPoint(50, 50), alle, daten, links_unten, taste),
                         QDropEvent(QPointF(50, 50), alle, daten, links_unten, taste)):
            QApplication.sendEvent(fenster, ereignis)
            assert ereignis.isAccepted()
            assert ereignis.dropAction() == Qt.DropAction.CopyAction
        warte(lambda: fenster.aktuell() and not fenster._warteschlange)
        assert fenster.aktuell().pfad == text_pdf
    nur_verschieben = QDropEvent(QPointF(50, 50), Qt.DropAction.MoveAction, daten,
                                 links_unten, taste)
    QApplication.sendEvent(fenster, nur_verschieben)
    assert not nur_verschieben.isAccepted()


def test_datei_von_aussen_wartet_auf_offene_abfrage(fenster, datei, warte):
    """Zweiter Doppelklick, während die Kennwortabfrage noch offen ist."""
    pfad = datei("geheim.pdf", pdfs.text(kennwort="x"))
    fragen = []

    def frage(name, falsch):
        fragen.append(name)
        fenster.oeffne_spaeter([str(pfad)])
        QTest.qWait(300)
        return "x"

    fenster.frage_kennwort = frage
    fenster.oeffne_spaeter([str(pfad)])
    warte(lambda: fenster.reiter.count() and not fenster._warteschlange)
    QTest.qWait(300)
    assert len(fragen) == 1 and fenster.reiter.count() == 1


@pytest.mark.parametrize("eingabe, zoom", [("12", 0.12), ("20", 0.2), ("110", 1.1)])
def test_getippter_zoom(fenster, text_pdf, eingabe, zoom):
    fenster.oeffne(text_pdf)
    feld = fenster.zoomfeld.lineEdit()
    feld.selectAll()
    QTest.keyClicks(feld, eingabe)
    QTest.keyClick(feld, Qt.Key.Key_Return)
    assert fenster.aktuell().ansicht.zoom == pytest.approx(zoom)


def test_kennwort_wird_erfragt_und_nie_gespeichert(fenster, datei, einstellungen, tmp_path):
    pfad = datei("geheim.pdf", pdfs.text(kennwort="S3hrGeheim"))
    fenster.kennwoerter = ["falsch", "S3hrGeheim"]
    assert fenster.oeffne(pfad)
    assert fenster.kennwortfragen == [False, True]
    einstellungen.sync()
    for gespeichert in tmp_path.iterdir():
        assert b"S3hrGeheim" not in gespeichert.read_bytes()
    fenster.schliesse_reiter(0)
    fenster.kennwoerter = [None]
    assert not fenster.oeffne(pfad)
    assert fenster.reiter.count() == 0


def test_beschaedigte_datei_meldet_und_laesst_andere_offen(fenster, datei, text_pdf):
    fenster.oeffne_alle([text_pdf, datei("kaputt.pdf", b"murks")])
    assert len(fenster.meldungen) == 1 and "beschädigt" in fenster.meldungen[0]
    assert fenster.reiter.count() == 1


def test_blaettern_300_seiten(fenster, datei, warte):
    fenster.oeffne(datei("lang.pdf", pdfs.text(300)))
    ansicht = fenster.aktuell().ansicht
    warte(lambda: ansicht._gezeigt)
    fenster._blaettere(1)
    assert (ansicht.seite(), fenster.seitenfeld.value()) == (1, 2)
    fenster.seitenfeld.setValue(150)
    assert ansicht.seite() == 149
    assert ansicht.seitenrechteck(149).top() == RAND
    assert fenster.aktuell().vorschau.currentIndex().row() == 149
    QTest.keyClick(ansicht, Qt.Key.Key_End)
    assert ansicht.seite() == 299
    QTest.keyClick(ansicht, Qt.Key.Key_Home)
    assert ansicht.seite() == 0
    fenster.aktuell().vorschau.seite_gewaehlt.emit(42)
    assert ansicht.seite() == 42
    # nur Sichtbares wird gerechnet, nicht alle 300 Seiten
    assert len(ansicht._bilder) < 30
    assert len(fenster.aktuell().vorschau._modell._bilder) < 60


def test_zoom(fenster, text_pdf):
    fenster.oeffne(text_pdf)
    ansicht = fenster.aktuell().ansicht
    platz = ansicht.viewport().size()
    fenster.breite.trigger()
    assert abs(ansicht.seitenrechteck(0).width() - (platz.width() - 2 * RAND)) <= 1
    fenster.ganz.trigger()
    assert ansicht.viewport().rect().contains(ansicht.seitenrechteck(0))
    fenster.zoomfeld.setEditText("150 %")
    fenster._zoom_eingegeben()
    assert ansicht.zoom == 1.5
    assert ansicht.seitenrechteck(0).width() == round(595 * PUNKT * 1.5)
    vorher = ansicht.seitenrechteck(0)
    zeiger = QPointF(300, 300)
    QApplication.sendEvent(ansicht.viewport(), QWheelEvent(
        zeiger, zeiger, QPoint(), QPoint(0, 120), Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.ControlModifier, Qt.ScrollPhase.NoScrollPhase, False))
    nachher = ansicht.seitenrechteck(0)
    assert ansicht.zoom == pytest.approx(1.8)
    assert (300 - vorher.top()) / vorher.height() == pytest.approx(
        (300 - nachher.top()) / nachher.height(), abs=0.01)
    ansicht.setze_zoom(1000)
    assert ansicht.zoom == ZOOM_MAX


@pytest.mark.parametrize("zoom", [1.0, 6.0])
def test_anzeige_zeigt_formular_auch_stark_vergroessert(fenster, datei, warte, zoom):
    fenster.oeffne(datei("formular.pdf", pdfs.formular()))
    ansicht = fenster.aktuell().ansicht
    ansicht.setze_zoom(zoom)
    ansicht.horizontalScrollBar().setValue(0)
    ansicht.verticalScrollBar().setValue(round(20 * PUNKT * zoom))
    warte(lambda: ansicht._kachel(0) in ansicht._bilder)
    assert farbe(ansicht, 0, 60, 70) == (0, 0, 255)
    assert farbe(ansicht, 0, 40, 70) == (255, 255, 255)
    if zoom > 5:
        assert ansicht._kachel(0)[3] is not None  # nur ein Ausschnitt wurde gerechnet
        assert all(b.width() * b.height() < KACHEL_GRENZE for b in ansicht._bilder.values())


def test_vorschau(fenster, text_pdf, warte):
    fenster.oeffne(text_pdf)
    vorschau = fenster.aktuell().vorschau
    warte(lambda: vorschau._modell._bilder and not vorschau._modell._laufend)
    seite = vorschau._modell._bilder[vorschau._modell._schluessel[0]].toImage()
    assert any(seite.pixelColor(x, y).lightness() < 200
               for x in range(seite.width()) for y in range(seite.height()))
    fenster.vorschau.setChecked(False)
    assert not vorschau.isVisible()
    fenster.vorschau.setChecked(True)
    assert vorschau.isVisible()


def test_suche(fenster, datei, warte):
    fenster.oeffne(datei("lang.pdf", pdfs.text(300)))
    ansicht = fenster.aktuell().ansicht
    ansicht.gehe_zu(100)
    fenster.suchfeld.setText("übung")
    fenster._treffer(1)
    warte(lambda: not ansicht.sucht, 5)
    assert len(ansicht.treffer) == 300
    assert ansicht.treffer[ansicht.treffer_nr][0] == 100  # ab der aktuellen Seite
    assert fenster.suchstand.text().strip() == "101 von 300"
    fenster._treffer(1)
    assert ansicht.seite() == 101
    fenster._treffer(-1)
    fenster._treffer(-1)
    assert ansicht.seite() == 99
    fenster.suchfeld.setText("Nummer 250")
    fenster._treffer(1)
    warte(lambda: not ansicht.sucht)
    assert [t[0] for t in ansicht.treffer] == [249]
    # die Markierung liegt auf dem Wort
    r = ansicht.treffer[0][1][0]
    warte(lambda: ansicht._kachel(249) in ansicht._bilder)
    orange = (255, 165, 60)
    flaeche = [farbe(ansicht, 249, r.x() + x, r.y() + r.height() * y / 6)
               for y in range(1, 6) for x in range(0, int(r.width()), 2)]
    assert orange in flaeche
    assert any(max(f) < 160 for f in flaeche)  # Schrift
    assert farbe(ansicht, 249, r.x() - 5, r.center().y()) == (255, 255, 255)
    fenster.suchfeld.setText("gibt es nicht")
    fenster._treffer(1)
    warte(lambda: not ansicht.sucht)
    assert fenster.suchstand.text().strip() == "Keine Treffer"
    fenster.suchfeld.clear()
    assert fenster.suchstand.text() == ""


def test_weblink_nur_nach_rueckfrage(fenster, datei, geoeffnete_links):
    fenster.oeffne(datei("links.pdf", pdfs.links()))
    ansicht = fenster.aktuell().ansicht
    klicke(ansicht, 100, 120)
    assert fenster.linkfragen == ["https://example.org/"]
    assert geoeffnete_links == []
    fenster.link_erlaubt = True
    klicke(ansicht, 100, 120)
    assert geoeffnete_links == ["https://example.org/"]
    klicke(ansicht, 300, 120)  # neben dem Link
    assert len(fenster.linkfragen) == 2
    klicke(ansicht, 100, 220)
    assert ansicht.seite() == 2


@pytest.mark.parametrize("adresse", ["file:///C:/Windows/System32/calc.exe", "ms-settings:about"])
def test_andere_links_werden_nie_geoeffnet(fenster, datei, geoeffnete_links, adresse):
    fenster.link_erlaubt = True
    fenster.oeffne(datei("links.pdf", pdfs.links(adresse)))
    klicke(fenster.aktuell().ansicht, 100, 120)
    assert geoeffnete_links == [] and fenster.linkfragen == []
    assert len(fenster.meldungen) == 1


def test_schliessen_waehrend_gezeichnet_wird(fenster, datei):
    pfad = datei("lang.pdf", pdfs.text(300))
    for _ in range(20):
        fenster.oeffne(pfad)
        QApplication.processEvents()
        fenster.aktuell().ansicht.suche("Übung")
        fenster.schliesse_reiter(0)
        QApplication.processEvents()
