"""Markieren, Notizen und freier Text."""

import io

import pytest
from pypdf import PdfReader, PdfWriter
from pypdf.constants import UserAccessPermissions as Rechte
from pypdf.generic import (ArrayObject, DictionaryObject, NameObject, NumberObject,
                           TextStringObject)
from PySide6.QtCore import QPoint, QPointF, QRectF, Qt
from PySide6.QtTest import QTest

import pdfs
from blattwerk.anmerkungen import MARKIERUNG, NOTIZ, TEXT, nicht_darstellbar, umbrich
from blattwerk.ansicht import PUNKT
from blattwerk.bearbeiten import baue
from test_bearbeiten import eingeschraenkt, roh

LINKS = Qt.MouseButton.LeftButton


def im_fenster(ansicht, nr, x, y):
    return (ansicht.seitenrechteck(nr).topLeft()
            + (QPointF(x, y) * PUNKT * ansicht.zoom).toPoint())


def ziehe(ansicht, nr, von, bis):
    QTest.mousePress(ansicht.viewport(), LINKS, pos=im_fenster(ansicht, nr, *von))
    QTest.mouseMove(ansicht.viewport(), im_fenster(ansicht, nr, *bis))
    QTest.mouseRelease(ansicht.viewport(), LINKS, pos=im_fenster(ansicht, nr, *bis))


def klicke(ansicht, nr, x, y):
    QTest.mouseClick(ansicht.viewport(), LINKS, pos=im_fenster(ansicht, nr, x, y))


def eintraege(pfad, seite=0):
    leser = PdfReader(io.BytesIO(pfad.read_bytes()))
    if leser.is_encrypted:
        leser.decrypt("")
    return [a.get_object() for a in leser.pages[seite].get("/Annots") or []]


def bereich(fenster, nr=0):
    """Rechtecke der Anmerkungen einer Seite, in Punkten der Anzeige."""
    return [r for a in fenster.aktuell().ansicht._anmerkungen_auf(nr) for r in a[1]]


@pytest.fixture
def seite(fenster, datei):
    pfad = datei("Brief.pdf", pdfs.text(2))
    fenster.oeffne(pfad)
    return pfad


def test_text_markieren(fenster, seite, warte):
    ansicht = fenster.aktuell().ansicht
    fenster.werkzeuge["markieren"].trigger()
    # beginnt neben dem Text und endet hinter der zweiten Zeile
    ziehe(ansicht, 0, (40, 75), (400, 100))
    a, = eintraege_nach_speichern(fenster, seite)
    assert a["/Subtype"] == MARKIERUNG and len(a["/QuadPoints"]) == 16
    # die Markierung liegt auf den Zeilen „Blatt Nummer 1“ und „Gemeinsames Wort: Übung“
    assert [r.toRect().getRect() for r in bereich(fenster)] == [
        (61, 69, 120, 13), (61, 88, 220, 20)]
    assert "/AP" in a and a["/F"] == 4
    warte(lambda: ansicht._kachel(0) in ansicht._bilder)
    bild = fenster.aktuell().dokument.render(0, ansicht._groessen[0].toSize(), optionen())
    farbe = bild.pixelColor(59 + 100, 90)
    assert farbe.blue() < 130 and farbe.red() > 200


def optionen():
    from blattwerk.ansicht import zeichenoptionen
    return zeichenoptionen()


def eintraege_nach_speichern(fenster, pfad, nr=0):
    assert fenster.speichere()
    return eintraege(pfad, nr)


@pytest.mark.parametrize("ende, zeilen", [((100, 76), 1), ((95, 100), 2)])
def test_teil_einer_zeile_markieren(fenster, seite, ende, zeilen):
    fenster.werkzeuge["markieren"].trigger()
    ziehe(fenster.aktuell().ansicht, 0, (70, 76), ende)
    rechtecke = bereich(fenster)
    assert len(rechtecke) == zeilen and rechtecke[0].left() < 75
    assert rechtecke[-1].right() < 120


def test_markieren_ohne_text(fenster, datei, seite):
    fenster.oeffne(datei("scan.pdf", pdfs.scan()))
    fenster.werkzeuge["markieren"].trigger()
    ziehe(fenster.aktuell().ansicht, 0, (50, 50), (300, 200))
    assert "kein Text" in fenster.statusBar().currentMessage()
    assert not fenster.aktuell().geaendert()


def test_notiz_und_text(fenster, seite):
    ansicht = fenster.aktuell().ansicht
    fenster.texte = [("Bitte prüfen 😀", 0), ("Größe (5 €)\nzweite \\ Zeile", 16)]
    fenster.werkzeuge["notiz"].trigger()
    klicke(ansicht, 0, 300, 200)
    assert ansicht.werkzeug is None and not fenster.werkzeuge["notiz"].isChecked()
    fenster.werkzeuge["text"].trigger()
    klicke(ansicht, 0, 100, 300)
    notiz, text = eintraege_nach_speichern(fenster, seite)
    assert (notiz["/Subtype"], notiz["/Contents"]) == (NOTIZ, "Bitte prüfen 😀")
    assert (text["/Subtype"], text["/Contents"]) == (TEXT, "Größe (5 €)\nzweite \\ Zeile")
    assert bereich(fenster)[0].topLeft().toPoint() == QPoint(300, 200)
    assert fenster.textfragen == [("", None), ("", 12)]


def test_abgebrochene_eingabe(fenster, seite):
    fenster.texte = [None]
    fenster.werkzeuge["text"].trigger()
    klicke(fenster.aktuell().ansicht, 0, 100, 300)
    assert not fenster.aktuell().geaendert()
    fenster.werkzeuge["markieren"].trigger()
    QTest.keyClick(fenster.aktuell().ansicht, Qt.Key.Key_Escape)
    assert not fenster.werkzeuge["markieren"].isChecked()
    assert fenster.aktuell().ansicht.werkzeug is None


def test_nicht_darstellbare_zeichen_werden_gemeldet(fenster, seite):
    fenster.texte = [("Łódź 😀", 12), ("Lodz", 12)]
    fenster._schreibe_text(0, QPointF(50, 200), TEXT)
    assert "Ł" in fenster.meldungen[0] and "😀" in fenster.meldungen[0]
    assert fenster.textfragen[1] == ("Łódź 😀", 12)  # Eingabe bleibt erhalten
    assert [a[2] for a in fenster.aktuell().ansicht._anmerkungen_auf(0)] == ["Lodz"]


@pytest.mark.parametrize("erst_speichern", [False, True])
def test_loeschen_auch_nach_erneutem_oeffnen(fenster, seite, erst_speichern):
    vorher = seite.read_bytes()
    fenster.texte = [("GEHEIMNOTIZ", 0), ("GEHEIMTEXT", 12)]
    fenster._schreibe_text(0, QPointF(300, 200), NOTIZ)
    fenster._schreibe_text(0, QPointF(100, 300), TEXT)
    fenster._markiere(0, [QRectF(61, 69, 120, 13)])
    if erst_speichern:
        fenster.speichere()
        fenster.schliesse_reiter(0)
        fenster.oeffne(seite)
    ansicht = fenster.aktuell().ansicht
    for ort in ((310, 210), (110, 310), (100, 75)):
        klicke(ansicht, 0, *ort)
        assert ansicht.gewaehlt
        ansicht.grab()
        QTest.keyClick(ansicht, Qt.Key.Key_Delete)
    assert bereich(fenster) == []
    if erst_speichern:
        assert eintraege_nach_speichern(fenster, seite) == []
        assert b"GEHEIM" not in roh(seite.read_bytes())
        fenster.rueckgaengig.trigger()
        assert len(bereich(fenster)) == 1
    else:
        for _ in range(6):
            fenster.rueckgaengig.trigger()
        assert not fenster.aktuell().geaendert() and seite.read_bytes() == vorher


@pytest.mark.parametrize("erst_speichern", [False, True])
def test_bearbeiten(fenster, seite, erst_speichern):
    fenster.texte = [("alt", 18), ("neu", 20)]
    fenster._schreibe_text(0, QPointF(100, 300), TEXT)
    if erst_speichern:
        fenster.speichere()
        fenster.schliesse_reiter(0)
        fenster.oeffne(seite)
    ansicht = fenster.aktuell().ansicht
    QTest.mouseDClick(ansicht.viewport(), LINKS, pos=im_fenster(ansicht, 0, 108, 310))
    assert fenster.textfragen[1] == ("alt", 18)
    a, = eintraege_nach_speichern(fenster, seite)
    assert a["/Contents"] == "neu" and "/Helv 20 Tf" in a["/DA"]
    ort = bereich(fenster)[0].topLeft()
    assert abs(ort.x() - 100) < 0.1 and abs(ort.y() - 300) < 0.1


@pytest.mark.parametrize("drehung", [0, 90, 180, 270])
@pytest.mark.parametrize("beschnitt", [None, (40, 100, 500, 800)])
def test_lage_auf_gedrehten_und_beschnittenen_seiten(fenster, datei, drehung, beschnitt):
    w = PdfWriter(clone_from=PdfReader(io.BytesIO(pdfs.text(1))))
    if beschnitt:
        w.pages[0][NameObject("/CropBox")] = ArrayObject(map(NumberObject, beschnitt))
    w.pages[0][NameObject("/Rotate")] = NumberObject(drehung)
    a = io.BytesIO()
    w.write(a)
    pfad = datei("d.pdf", a.getvalue())
    fenster.oeffne(pfad)
    leer = fenster.aktuell().dokument.render(0, fenster.aktuell().ansicht._groessen[0].toSize(),
                                             optionen())
    fenster.texte = [("Hallo", 14)]
    fenster._schreibe_text(0, QPointF(200, 250), TEXT)
    soll = bereich(fenster)[0]
    bild = fenster.aktuell().dokument.render(0, leer.size(), optionen())
    neu = [(x, y) for x in range(leer.width()) for y in range(leer.height())
           if bild.pixel(x, y) != leer.pixel(x, y)]
    xs, ys = [x for x, _ in neu], [y for _, y in neu]
    assert soll.adjusted(-1, -1, 1, 1).contains(QRectF(QPointF(min(xs), min(ys)),
                                                       QPointF(max(xs), max(ys))))
    assert max(xs) - min(xs) > max(ys) - min(ys)  # aufrecht lesbar
    fenster.drehe(90)  # danach gedreht: bleibt an derselben Stelle der Seite
    fenster.speichere()
    fenster.schliesse_reiter(0)
    fenster.oeffne(pfad)
    r, hoehe = bereich(fenster)[0], leer.height()
    assert abs(r.top() - soll.left()) < 0.1 and abs(r.right() - (hoehe - soll.top())) < 1
    fenster.texte = [("Hallo", 14)]
    klicke_doppelt(fenster, r)
    assert len(bereich(fenster)) == 1


def klicke_doppelt(fenster, r):
    ansicht = fenster.aktuell().ansicht
    ansicht._zeige_bereich(0, r)
    QTest.mouseDClick(ansicht.viewport(), LINKS,
                      pos=im_fenster(ansicht, 0, r.center().x(), r.center().y()))


def test_anmerkungen_wandern_mit_ihrer_seite(fenster, seite, datei):
    fenster.texte = [("auf Seite 2", 0), ("eingefügt", 0)]
    fenster._schreibe_text(1, QPointF(50, 200), NOTIZ)
    fenster.quellpfade = [datei("zwei.pdf", pdfs.links())]
    fenster.haenge_an()
    fenster._schreibe_text(2, QPointF(50, 200), NOTIZ)
    fenster.verschiebe([1], 0)
    fenster.speichere()
    assert [[a.get("/Contents") for a in eintraege(seite, n) if a["/Subtype"] == NOTIZ]
            for n in range(3)] == [["auf Seite 2"], [], ["eingefügt"]]


def fremde(antwort=True):
    """Kommentar eines anderen Programms mit Sprechblase, Antwort und Textbeschreibung."""
    w = PdfWriter(clone_from=PdfReader(io.BytesIO(pdfs.formular())))
    seite = w.pages[0]

    def neu(art, text, **mehr):
        return w._add_object(DictionaryObject({
            NameObject("/Type"): NameObject("/Annot"), NameObject("/Subtype"): NameObject(art),
            NameObject("/Rect"): ArrayObject(map(NumberObject, (300, 500, 320, 520))),
            NameObject("/Contents"): TextStringObject(text),
            **{NameObject("/" + k): v for k, v in mehr.items()}}))
    haupt = neu("/Text", "FREMDHAUPT")
    dazu = [haupt, neu("/Popup", "FREMDBLASE", Parent=haupt)]
    if antwort:
        dazu.append(neu("/Text", "FREMDANTWORT", IRT=haupt))
    dazu.append(neu("/Text", "GESPERRT", F=NumberObject(128)))
    seite["/Annots"].extend(dazu)
    w.root_object[NameObject("/StructTreeRoot")] = w._add_object(DictionaryObject(
        {NameObject("/K"): ArrayObject([haupt])}))
    a = io.BytesIO()
    w.write(a)
    return a.getvalue()


@pytest.mark.parametrize("eingefuegt", [False, True])
def test_fremden_kommentar_loeschen(fenster, datei, seite, eingefuegt):
    pfad = datei("fremd.pdf", fremde())
    if eingefuegt:
        fenster.quellpfade, pfad = [pfad], seite
        fenster.haenge_an()
    else:
        fenster.oeffne(pfad)
    nr = 2 if eingefuegt else 0
    texte = {k: t for k, _, t, _ in fenster.aktuell().ansicht._anmerkungen_auf(nr)}
    assert "GESPERRT" not in texte.values()
    fenster._loesche_anmerkung(nr, next(k for k, t in texte.items() if t == "FREMDHAUPT"))
    fenster.speichere()
    rest = roh(pfad.read_bytes())
    for text in (b"FREMDHAUPT", b"FREMDBLASE", b"FREMDANTWORT"):
        assert text not in rest
    assert b"GESPERRT" in rest
    assert any(a["/Subtype"] == "/Widget" for a in eintraege(pfad, nr))  # Formular bleibt


def test_rechte(fenster, datei):
    """Nur Kommentieren erlaubt: anmerken ja, Seiten ordnen nein. Und umgekehrt."""
    fenster.oeffne(datei("k.pdf", eingeschraenkt(Rechte.ADD_OR_MODIFY).daten))
    fenster.drehe(90)
    assert "ausgeschlossen" in fenster.meldungen[0] and not fenster.aktuell().geaendert()
    fenster.texte = [("ok", 0)]
    fenster._schreibe_text(0, QPointF(50, 200), NOTIZ)
    assert fenster.aktuell().geaendert()
    fenster.rueckgaengig.trigger()
    assert not fenster.aktuell().geaendert()
    fenster.oeffne(datei("o.pdf", eingeschraenkt(Rechte.ASSEMBLE_DOC).daten))
    fenster._markiere(0, [QRectF(61, 69, 120, 13)])
    assert len(fenster.meldungen) == 2 and not fenster.aktuell().geaendert()


def test_signierte_datei_warnt_vor_der_ersten_anmerkung(fenster, datei):
    fenster.oeffne(datei("s.pdf", pdfs.signiert()))
    fenster.ja = False
    fenster._markiere(0, [QRectF(10, 10, 50, 10)])
    assert fenster.fragen == ["signatur"] and not fenster.aktuell().geaendert()


def test_ansicht_bleibt_beim_anmerken_stehen(fenster, seite):
    ansicht = fenster.aktuell().ansicht
    ansicht.setze_zoom(2.0)
    ansicht.verticalScrollBar().setValue(700)
    ort = ansicht.verticalScrollBar().value()
    fenster._markiere(0, [QRectF(61, 69, 120, 13)])
    assert ansicht.verticalScrollBar().value() == ort


def test_fremder_text_wird_nicht_als_html_gezeigt(fenster, seite):
    fenster.texte = [("<img src='http://example.org/x.png'>", 0)]
    fenster._schreibe_text(0, QPointF(300, 200), NOTIZ)
    ansicht = fenster.aktuell().ansicht
    ansicht._zeige_zeiger(QPointF(im_fenster(ansicht, 0, 310, 210)))
    assert "&lt;img" in ansicht.viewport().toolTip()


def test_umbruch_und_zeichen():
    assert umbrich("eins zwei drei\n\nvier", 12, 60) == ["eins zwei", "drei", "", "vier"]
    assert "".join(umbrich("x" * 100, 12, 50)) == "x" * 100
    assert nicht_darstellbar("äöüß € „Zitat“ –\n") == "" and nicht_darstellbar("aŁbŁ") == "Ł"


def test_auszug_enthaelt_anmerkungen(fenster, seite):
    fenster.texte = [("mit", 0)]
    fenster._schreibe_text(0, QPointF(50, 200), NOTIZ)
    b = fenster.aktuell().bearbeitung
    leser = PdfReader(io.BytesIO(baue(b.quellen, b.seiten[:1], auszug=True)))
    assert leser.pages[0]["/Annots"][0].get_object()["/Contents"] == "mit"
