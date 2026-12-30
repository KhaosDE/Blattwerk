"""Seiten ordnen und Speichern im Fenster."""

import io

import pytest
from PySide6.QtCore import QMimeData, QPoint, QPointF, Qt, QUrl
from PySide6.QtGui import QDragEnterEvent, QDragMoveEvent, QDropEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from pypdf import PdfReader, PdfWriter

import pdfs
from blattwerk import speichern
from test_bearbeiten import drehungen, eingeschraenkt, nummern


def waehle(fenster, *seiten):
    vorschau = fenster.aktuell().vorschau
    vorschau.clearSelection()
    for nr in seiten:
        vorschau.selectionModel().select(vorschau.model().index(nr),
                                         vorschau.selectionModel().SelectionFlag.Select)


@pytest.fixture
def brief(fenster, datei):
    pfad = datei("Brief.pdf", pdfs.text(5))
    fenster.oeffne(pfad)
    return pfad


def sicherungen(pfad):
    return list(pfad.parent.glob("*Sicherung*"))


def test_ordnen_und_speichern(fenster, brief):
    original = brief.read_bytes()
    waehle(fenster, 1, 2)
    fenster.drehe(90)
    assert fenster.aktuell().vorschau.auswahl() == [1, 2]
    fenster.loesche_seiten()
    assert fenster.aktuell().ansicht.seitenzahl() == 3
    waehle(fenster, 2)
    fenster.schiebe(-1)
    fenster.schiebe(-1)
    fenster.schiebe(-1)  # steht schon oben
    assert brief.read_bytes() == original  # bis zum Speichern unberührt
    assert fenster.reiter.tabText(0) == "* Brief.pdf" and fenster.speichern.isEnabled()

    assert fenster.speichere()
    assert nummern(brief.read_bytes()) == [5, 1, 4]
    assert [s.read_bytes() for s in sicherungen(brief)] == [original]
    assert fenster.reiter.tabText(0) == "Brief.pdf" and not fenster.speichern.isEnabled()

    fenster.drehe(90)
    assert fenster.speichere()
    assert drehungen(brief.read_bytes()) == [90, 0, 0]
    assert len(sicherungen(brief)) == 1  # gesichert wird das Original, nicht jeder Zwischenstand
    for _ in range(5):
        fenster.rueckgaengig.trigger()
    assert not fenster.rueckgaengig.isEnabled()
    assert fenster.speichere()
    assert brief.read_bytes() == original


def test_verhindertes_speichern_behaelt_die_aenderungen(fenster, brief, monkeypatch, tmp_path):
    original = brief.read_bytes()

    def verweigert(*_):
        raise PermissionError(13, "Zugriff verweigert")
    monkeypatch.setattr(speichern.os, "replace", verweigert)
    waehle(fenster, 0)
    fenster.loesche_seiten()
    assert not fenster.speichere()
    assert "überwachte Ordnerzugriff" in fenster.meldungen[0]
    assert brief.read_bytes() == original
    assert fenster.aktuell().geaendert() and fenster.aktuell().ansicht.seitenzahl() == 4
    monkeypatch.undo()
    fenster.ziel = tmp_path / "anderswo"  # ohne Endung
    assert fenster.speichere_unter()
    assert nummern((tmp_path / "anderswo.pdf").read_bytes()) == [2, 3, 4, 5]
    assert brief.read_bytes() == original
    assert fenster.aktuell().pfad.name == "anderswo.pdf"


@pytest.mark.parametrize("antwort, offen, seiten", [
    (None, 1, 5), ("verwerfen", 0, 5), ("speichern", 0, 4)])
def test_schliessen_fragt_nach(fenster, brief, antwort, offen, seiten):
    waehle(fenster, 0)
    fenster.loesche_seiten()
    fenster.speicherantwort = antwort
    fenster.close()
    assert fenster.isVisible() == bool(offen)
    fenster.show()
    fenster.schliesse_reiter(0)
    assert fenster.reiter.count() == offen
    assert len(nummern(brief.read_bytes())) == seiten


def test_schliessen_ohne_aenderung_fragt_nicht(fenster, brief):
    fenster.schliesse_reiter(0)
    assert fenster.fragen == [] and fenster.reiter.count() == 0


def test_erneutes_oeffnen_verwirft_keine_aenderungen(fenster, brief):
    fenster.drehe(90)
    brief.write_bytes(pdfs.text(2))
    fenster.oeffne(brief)
    assert fenster.reiter.count() == 1 and fenster.aktuell().geaendert()
    assert "außerhalb" in fenster.meldungen[0]
    assert not fenster.speichere()
    assert "anderen Programm" in fenster.meldungen[1]
    assert len(nummern(brief.read_bytes())) == 2


def test_einfuegen_und_anfuegen(fenster, brief, datei):
    zwei = datei("zwei.pdf", pdfs.text(2))
    geheim = datei("geheim.pdf", pdfs.text(1, kennwort="x"))
    waehle(fenster, 0)
    fenster.quellpfade = [zwei]
    fenster.fuege_nach_auswahl_ein()
    assert fenster.aktuell().vorschau.auswahl() == [1, 2]
    fenster.quellpfade, fenster.kennwoerter = [geheim], ["x"]
    fenster.haenge_an()
    assert fenster.fragen == ["schutz"]
    fenster.speichere()
    assert nummern(brief.read_bytes()) == [1, 1, 2, 2, 3, 4, 5, 1]
    assert len(nummern(zwei.read_bytes())) == 2


def test_einfuegen_einer_kaputten_datei_aendert_nichts(fenster, brief, datei):
    fenster.quellpfade = [datei("gut.pdf", pdfs.text(1)), datei("kaputt.pdf", b"unsinn")]
    fenster.haenge_an()
    assert not fenster.aktuell().geaendert() and len(fenster.meldungen) == 1


def test_trennen_und_auszug(fenster, brief, tmp_path):
    vorher = brief.read_bytes()
    ziel = tmp_path / "Teile"
    ziel.mkdir()
    (ziel / "Brief - Teil 01.pdf").write_bytes(b"schon da")
    fenster.trennung = (2, str(ziel))
    fenster.trenne()
    assert (ziel / "Brief - Teil 01.pdf").read_bytes() == b"schon da"
    assert [nummern((ziel / f"Brief - Teil {n}.pdf").read_bytes())
            for n in ("01 (2)", "02", "03")] == [[1, 2], [3, 4], [5]]
    waehle(fenster, 0, 3)
    fenster.ziel = tmp_path / "Auszug.pdf"
    fenster.speichere_auszug()
    assert nummern(fenster.ziel.read_bytes()) == [1, 4]
    fenster.ziel = brief
    fenster.speichere_auszug()
    assert "ersetzen" in fenster.meldungen[0]
    assert brief.read_bytes() == vorher and not fenster.aktuell().geaendert()


def test_ziel_in_anderem_reiter_offen(fenster, brief, text_pdf):
    fenster.oeffne(text_pdf)
    fenster.ziel = brief
    assert not fenster.speichere_unter()
    assert "anderen Reiter" in fenster.meldungen[0]


def test_signierte_datei_warnt_vor_dem_aendern(fenster, datei, tmp_path):
    pfad = datei("s.pdf", pdfs.signiert())
    fenster.oeffne(pfad)
    fenster.ja = False
    fenster.drehe(90)
    assert fenster.fragen == ["signatur"] and not fenster.aktuell().geaendert()
    fenster.ziel = tmp_path / "kopie.pdf"  # unveränderte Kopie: Signatur bleibt gültig
    assert fenster.speichere_unter()
    assert fenster.ziel.read_bytes() == pfad.read_bytes()
    fenster.ja = True
    fenster.drehe(90)
    fenster.drehe(90)
    assert fenster.fragen == ["signatur"] * 2 and fenster.aktuell().geaendert()


def test_gesperrte_datei_wird_nicht_geaendert(fenster, datei):
    from pypdf.constants import UserAccessPermissions
    fenster.oeffne(datei("g.pdf", eingeschraenkt(UserAccessPermissions.PRINT).daten))
    fenster.drehe(90)
    fenster.speichere_auszug()
    assert not fenster.aktuell().geaendert()
    assert all("ausgeschlossen" in m for m in fenster.meldungen) and len(fenster.meldungen) == 2


def test_formular_bleibt_nach_dem_ordnen_sichtbar_und_echt(fenster, datei):
    pfad = datei("f.pdf", pdfs.formular())
    fenster.oeffne(pfad)
    fenster.quellpfade = [datei("t.pdf", pdfs.text(1))]
    fenster.haenge_an()
    assert fenster.speichere()
    leser = PdfReader(io.BytesIO(pfad.read_bytes()))
    assert leser.pages[0]["/Annots"][0].get_object()["/Subtype"] == "/Widget"


def test_maus_und_tasten_in_der_vorschau(fenster, brief, monkeypatch, warte):
    vorschau = fenster.aktuell().vorschau

    def mitte(nr):
        return vorschau.visualRect(vorschau.model().index(nr)).center()

    links, strg = Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ControlModifier
    QTest.mouseClick(vorschau.viewport(), links, pos=mitte(0))
    QTest.mouseClick(vorschau.viewport(), links, strg, mitte(2))
    assert vorschau.auswahl() == [0, 2]
    fenster.aktuell().ansicht.gehe_zu(4)  # Blättern hebt die Auswahl nicht auf
    assert vorschau.auswahl() == [0, 2]
    QTest.mouseClick(vorschau.viewport(), links, strg, mitte(2))
    assert vorschau.auswahl() == [0]

    monkeypatch.setattr(type(vorschau), "_eigene_seiten", lambda *_: True)
    daten = QMimeData()
    ort = mitte(2) + QPoint(0, 60)  # untere Hälfte von Seite 3: dahinter
    for ereignis in (QDragEnterEvent(ort, Qt.DropAction.MoveAction, daten, links,
                                     Qt.KeyboardModifier.NoModifier),
                     QDragMoveEvent(ort, Qt.DropAction.MoveAction, daten, links,
                                    Qt.KeyboardModifier.NoModifier),
                     QDropEvent(QPointF(ort), Qt.DropAction.MoveAction, daten, links,
                                Qt.KeyboardModifier.NoModifier)):
        QApplication.sendEvent(vorschau.viewport(), ereignis)
        vorschau.grab()
    warte(lambda: fenster.aktuell().geaendert())
    assert [s.nr for s in fenster.aktuell().bearbeitung.seiten] == [1, 2, 0, 3, 4]
    assert vorschau.auswahl() == [2]
    vorschau.setFocus()
    QTest.keyClick(vorschau, Qt.Key.Key_Delete)
    assert [s.nr for s in fenster.aktuell().bearbeitung.seiten] == [1, 2, 3, 4]


def test_suche_nach_aenderung(fenster, brief, warte):
    ansicht = fenster.aktuell().ansicht
    ansicht.suche("Nummer 4")
    warte(lambda: not ansicht.sucht)
    assert [t[0] for t in ansicht.treffer] == [3]
    waehle(fenster, 0)
    fenster.loesche_seiten()
    warte(lambda: not ansicht.sucht)
    assert [t[0] for t in ansicht.treffer] == [2]
    assert ansicht.seite() == 0


def test_aendern_waehrend_gezeichnet_wird(fenster, datei):
    fenster.oeffne(datei("lang.pdf", pdfs.text(60)))
    for _ in range(15):
        fenster.drehe(90)
        QApplication.processEvents()
    fenster.schliesse_reiter(0)
    QApplication.processEvents()


def test_update_nach_abgelehntem_speichern(fenster, brief, monkeypatch, tmp_path):
    from blattwerk import update
    monkeypatch.setattr(update, "programmordner", lambda: tmp_path)
    monkeypatch.setattr(update, "suche", lambda **_: update.Fassung("9.0.0", "", "", 1))
    monkeypatch.setattr(update, "bereite_vor", lambda *_: pytest.fail("trotzdem geladen"))
    fenster.frage_update = lambda _: True
    fenster.drehe(90)
    fenster.speicherantwort = None
    fenster.suche_update()
    assert fenster.isVisible() and fenster.aktuell().geaendert()


def test_datei_ueber_der_vorschau_ablegen_oeffnet_sie(fenster, brief, text_pdf, warte):
    daten = QMimeData()
    daten.setUrls([QUrl.fromLocalFile(str(text_pdf))])
    flaeche = fenster.aktuell().vorschau.viewport()
    alle = Qt.DropAction.CopyAction | Qt.DropAction.MoveAction
    for art, ort in ((QDragEnterEvent, QPoint(30, 30)), (QDragMoveEvent, QPoint(30, 30)),
                     (QDropEvent, QPointF(30, 30))):
        ereignis = art(ort, alle, daten, Qt.MouseButton.LeftButton,
                       Qt.KeyboardModifier.ShiftModifier)
        QApplication.sendEvent(flaeche, ereignis)
        assert ereignis.isAccepted() and ereignis.dropAction() == Qt.DropAction.CopyAction
    warte(lambda: fenster.aktuell().pfad == text_pdf)
    assert fenster.reiter.count() == 2


@pytest.mark.parametrize("verfahren", ["RC4-128", "AES-128", "AES-256"])
@pytest.mark.parametrize("nutzer, eingabe, fragen", [
    ("nutzer", "chef", ["besitzer"]), ("nutzer", "nutzer", []), ("chef", "chef", [])])
def test_besitzerkennwort_warnt(fenster, datei, verfahren, nutzer, eingabe, fragen):
    w = PdfWriter(clone_from=PdfReader(io.BytesIO(pdfs.text(2))))
    w.encrypt(nutzer, "chef", algorithm=verfahren)
    a = io.BytesIO()
    w.write(a)
    fenster.kennwoerter = [eingabe]
    fenster.oeffne(datei("k.pdf", a.getvalue()))
    fenster.ja = False
    fenster.drehe(90)
    assert fenster.fragen == fragen and fenster.aktuell().geaendert() == (not fragen)


def test_aenderung_waehrend_des_ladens_faellt_auf(fenster, datei, monkeypatch):
    from blattwerk import dokument
    pfad, echt = datei("f.pdf", pdfs.formular()), dokument._mit_sichtbaren_formularfeldern

    def langsam(*angaben):
        pfad.write_bytes(pdfs.text(2))
        return echt(*angaben)
    monkeypatch.setattr(dokument, "_mit_sichtbaren_formularfeldern", langsam)
    fenster.oeffne(pfad)
    fenster.drehe(90)
    assert not fenster.speichere() and "anderen Programm" in fenster.meldungen[0]
