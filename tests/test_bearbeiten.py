import io

import pytest
from pypdf import PdfReader, PdfWriter
from pypdf.constants import UserAccessPermissions as Rechte
from pypdf.generic import (ArrayObject, DictionaryObject, NameObject, NumberObject,
                           StreamObject, TextStringObject)

import pdfs
from blattwerk.bearbeiten import (Bearbeitung, BearbeitungsFehler, baue, darf_bearbeitet_werden,
                                  ist_geschuetzt, ist_signiert)
from blattwerk.dokument import Quelle


def nummern(daten, kennwort=None):
    """Welche Blätter stehen in der Datei, in welcher Reihenfolge?"""
    leser = PdfReader(io.BytesIO(daten))
    if kennwort is not None:
        leser.decrypt(kennwort)
    return [int(s.extract_text().split("Nummer ")[1].split()[0]) for s in leser.pages]


def drehungen(daten):
    return [s.rotation for s in PdfReader(io.BytesIO(daten)).pages]


def roh(daten):
    """Alle Objekte der Datei unkomprimiert, um Reste zu finden."""
    w = PdfWriter(clone_from=PdfReader(io.BytesIO(daten)))
    return b"".join(o.get_data() if hasattr(o, "get_data") else repr(o).encode()
                    for o in w._objects if o is not None)


@pytest.fixture
def b():
    return Bearbeitung(Quelle(pdfs.text(5)), 5)


def test_loeschen_verschieben_drehen(b):
    b.loesche({1})
    assert nummern(baue(b.quellen, b.seiten)) == [1, 3, 4, 5]
    assert b.verschiebe({2, 3}, 0) == [0, 1]
    assert nummern(baue(b.quellen, b.seiten)) == [4, 5, 1, 3]
    b.drehe({1}, 90)
    b.drehe({1, 2}, 90)
    b.drehe({3}, -90)
    assert drehungen(baue(b.quellen, b.seiten)) == [0, 180, 90, 270]


@pytest.mark.parametrize("auswahl, vor, ergebnis", [
    ({0}, 5, [1, 2, 3, 4, 0]), ({4}, 0, [4, 0, 1, 2, 3]), ({0, 3}, 2, [1, 0, 3, 2, 4]),
    ({1, 2}, 2, [0, 1, 2, 3, 4])])
def test_verschieben(b, auswahl, vor, ergebnis):
    b.verschiebe(auswahl, vor)
    assert [s.nr for s in b.seiten] == ergebnis


def test_rueckgaengig_und_wiederholen(b):
    b.loesche({0})
    b.drehe({0}, 90)
    b.rueckgaengig()
    b.rueckgaengig()
    assert b.wie_geoeffnet and not b.geaendert and not b.kann_zurueck()
    b.wiederhole()
    assert [s.nr for s in b.seiten] == [1, 2, 3, 4]
    b.ist_gespeichert()
    assert not b.geaendert
    b.rueckgaengig()
    assert b.geaendert and b.wie_geoeffnet  # rückgängig geht auch nach dem Speichern
    b.drehe({0}, 90)
    assert not b.kann_vor()


def test_nicht_alle_seiten_loeschen(b):
    with pytest.raises(BearbeitungsFehler, match="mindestens eine Seite"):
        b.loesche({0, 1, 2, 3, 4})
    assert not b.geaendert


def test_vorhandene_und_vererbte_drehung(b):
    w = PdfWriter(clone_from=PdfReader(io.BytesIO(pdfs.text(3))))
    w.root_object["/Pages"][NameObject("/Rotate")] = NumberObject(90)
    w.pages[0][NameObject("/Rotate")] = NumberObject(0)
    a = io.BytesIO()
    w.write(a)
    assert drehungen(a.getvalue()) == [0, 90, 90]
    b = Bearbeitung(Quelle(a.getvalue()), 3)
    b.drehe({2}, 90)
    b.verschiebe({0}, 3)
    assert drehungen(baue(b.quellen, b.seiten)) == [90, 180, 0]


def test_zusammenfuegen(b):
    andere = Quelle(pdfs.text(3, kennwort="x"), "x")
    assert b.fuege_ein([(andere, 3), (Quelle(pdfs.text(1)), 1)], 2) == [2, 3, 4, 5]
    assert nummern(baue(b.quellen, b.seiten)) == [1, 2, 1, 2, 3, 1, 3, 4, 5]
    b.loesche({0, 1, 6, 7, 8})  # nichts mehr aus der ersten Datei
    assert nummern(baue(b.quellen, b.seiten)) == [1, 2, 3, 1]


def test_zusammengefuegte_formulare_bleiben_formulare():
    b = Bearbeitung(Quelle(pdfs.formular()), 1)
    b.fuege_ein([(Quelle(pdfs.formular()), 1)], 1)
    leser = PdfReader(io.BytesIO(baue(b.quellen, b.seiten)))
    assert len(leser.root_object["/AcroForm"]["/Fields"]) == 2
    assert all(s["/Annots"][0].get_object()["/Subtype"] == "/Widget" for s in leser.pages)


@pytest.mark.parametrize("direkt", [True, False])
def test_geloeschtes_ist_wirklich_weg(direkt):
    """Text, Formularwert und Lesezeichen einer gelöschten Seite dürfen nicht zurückbleiben."""
    w = PdfWriter(clone_from=PdfReader(io.BytesIO(pdfs.text(3))))
    felder = []
    for n in range(3):
        feld = w._add_object(DictionaryObject({
            NameObject("/Type"): NameObject("/Annot"), NameObject("/Subtype"):
            NameObject("/Widget"), NameObject("/FT"): NameObject("/Tx"),
            NameObject("/T"): TextStringObject(f"f{n}"),
            NameObject("/V"): TextStringObject(f"Wert{n}"),
            NameObject("/Rect"): ArrayObject(map(NumberObject, (0, 0, 9, 9)))}))
        w.pages[n][NameObject("/Annots")] = w._add_object(ArrayObject([feld]))
        felder.append(feld)
    w.root_object[NameObject("/AcroForm")] = w._add_object(DictionaryObject(
        {NameObject("/Fields"): w._add_object(ArrayObject(felder))}))
    oben = w.add_outline_item(title="Kapitel0", page_number=0)
    w.add_outline_item(title="Kapitel1", page_number=1, parent=oben)
    if direkt:
        w.add_outline_item(title="Kapitel2", page_number=2)
    else:
        w.add_named_destination("ziel1", page_number=1)
        w.add_named_destination("ziel2", page_number=2)
        for n in (1, 2):
            e = w.add_outline_item(title=f"Kapitel{n}", page_number=n).get_object()
            e.pop("/A", None)
            e[NameObject("/Dest")] = TextStringObject(f"ziel{n}")
    w.root_object[NameObject("/StructTreeRoot")] = w._add_object(DictionaryObject(
        {NameObject("/Alt"): TextStringObject("Beschreibung")}))
    a = io.BytesIO()
    w.write(a)
    for spur in (b"Nummer 2", b"Wert1", b"Kapitel1", b"Beschreibung"):
        assert spur in roh(a.getvalue())

    b = Bearbeitung(Quelle(a.getvalue()), 3)
    b.loesche({1})
    ergebnis = baue(b.quellen, b.seiten)
    rest = roh(ergebnis)
    for spur in (b"Nummer 2", b"Wert1", b"Kapitel1", b"Beschreibung"):
        assert spur not in rest
    for spur in (b"Nummer 1", b"Nummer 3", b"Wert0", b"Wert2"):
        assert spur in rest
    assert [e.title for e in PdfReader(io.BytesIO(ergebnis)).outline] == ["Kapitel0", "Kapitel2"]


def test_kennwortschutz_bleibt():
    b = Bearbeitung(Quelle(pdfs.text(3, kennwort="geheim"), "geheim"), 3)
    b.loesche({0})
    ergebnis = baue(b.quellen, b.seiten)
    leser = PdfReader(io.BytesIO(ergebnis))
    assert leser.is_encrypted and not leser.decrypt("") and not leser.decrypt("falsch")
    assert nummern(ergebnis, "geheim") == [2, 3]
    assert not PdfReader(io.BytesIO(baue(b.quellen, b.seiten, anzeige=True))).is_encrypted


def eingeschraenkt(rechte):
    w = PdfWriter(clone_from=PdfReader(io.BytesIO(pdfs.text(2))))
    w.encrypt("", "chef", permissions_flag=rechte, algorithm="AES-256")
    a = io.BytesIO()
    w.write(a)
    return Quelle(a.getvalue())


def test_rechte_werden_beachtet_und_bleiben():
    assert darf_bearbeitet_werden(Quelle(pdfs.text(1)))
    assert not darf_bearbeitet_werden(eingeschraenkt(Rechte.PRINT))
    nur_ordnen = eingeschraenkt(Rechte.ASSEMBLE_DOC)
    assert darf_bearbeitet_werden(nur_ordnen)
    assert ist_geschuetzt(nur_ordnen) and not ist_geschuetzt(Quelle(pdfs.text(1)))
    b = Bearbeitung(nur_ordnen, 2)
    b.drehe({0}, 90)
    leser = PdfReader(io.BytesIO(baue(b.quellen, b.seiten)))
    leser.decrypt("")
    assert leser.user_access_permissions & Rechte.ASSEMBLE_DOC
    assert not leser.user_access_permissions & Rechte.PRINT


def test_signatur_wird_erkannt():
    assert not ist_signiert(Quelle(pdfs.formular()))
    assert ist_signiert(Quelle(pdfs.signiert()))


def test_auszug_ohne_anhaenge():
    w = PdfWriter(clone_from=PdfReader(io.BytesIO(pdfs.text(2))))
    w.add_attachment("anlage.txt", b"Anhanginhalt")
    a = io.BytesIO()
    w.write(a)
    b = Bearbeitung(Quelle(a.getvalue()), 2)
    assert b"Anhanginhalt" in roh(baue(b.quellen, b.seiten))
    assert b"Anhanginhalt" not in roh(baue(b.quellen, b.seiten[:1], auszug=True))


# --- Aufbauten, wie sie andere Programme schreiben ---------------------------------

N = NameObject


def schreiber(seiten=3):
    return PdfWriter(clone_from=PdfReader(io.BytesIO(pdfs.text(seiten))))


def fertig(w):
    a = io.BytesIO()
    w.write(a)
    return Quelle(a.getvalue())


def form(w, inhalt, **angaben):
    s = StreamObject()
    s.set_data(inhalt)
    s.update({N("/Subtype"): N("/Form"), N("/BBox"): ArrayObject(map(NumberObject, (0, 0, 9, 9)))})
    s.update({N("/" + k): v for k, v in angaben.items()})
    return w._add_object(s)


def test_geteilte_bilder_geloeschter_seiten_sind_weg():
    """LibreOffice gibt allen Seiten dasselbe Verzeichnis. Auch verschachtelt prüfen."""
    w = schreiber(3)
    bilder = DictionaryObject()
    geteilt = w._add_object(DictionaryObject(
        {N("/Font"): w.pages[0]["/Resources"]["/Font"], N("/XObject"): bilder}))
    for n, seite in enumerate(w.pages):
        bilder[N(f"/Tief{n}")] = form(w, b"TIEF%d" % n)
        bilder[N(f"/Erbt{n}")] = form(w, b"ERBT%d /Tief%d Do" % (n, n))
        bilder[N(f"/Im{n}")] = form(w, b"BILD%d /Erbt%d Do" % (n, n), Resources=geteilt)
        zusatz = StreamObject()
        zusatz.set_data(b"q /Im%d Do Q" % n)
        seite[N("/Contents")] = ArrayObject([seite.raw_get("/Contents"), w._add_object(zusatz)])
        seite[N("/Resources")] = geteilt
    b = Bearbeitung(fertig(w), 3)
    b.loesche({1})
    rest = roh(baue(b.quellen, b.seiten))
    auszug = roh(baue(b.quellen, b.seiten[:1], auszug=True))
    for art in (b"BILD", b"ERBT", b"TIEF"):
        assert [art + b"%d" % n in rest for n in range(3)] == [True, False, True]
        assert [art + b"%d" % n in auszug for n in range(3)] == [True, False, False]
    assert nummern(baue(b.quellen, b.seiten)) == [1, 3]


def test_gleich_aussehende_seiten_werden_nicht_verwechselt():
    w = PdfWriter()
    for _ in range(3):
        w.add_blank_page(200, 200)
    b = Bearbeitung(fertig(w), 3)
    b.drehe({2}, 90)
    b.loesche({1})
    assert drehungen(baue(b.quellen, b.seiten)) == [0, 90]


def test_dieselbe_seite_mehrfach_im_seitenbaum():
    w = schreiber(3)
    baum = w.root_object["/Pages"]
    baum["/Kids"].append(baum["/Kids"][0])
    baum[N("/Count")] = NumberObject(4)
    w.flattened_pages = None
    b = Bearbeitung(fertig(w), 4)
    b.drehe({0}, 90)
    assert drehungen(baue(b.quellen, b.seiten)) == [90, 0, 0, 0]
    b.loesche({3})
    assert nummern(baue(b.quellen, b.seiten)) == [1, 2, 3]


def mit_zielen(alt=False):
    """Benannte Ziele mit gleichen Namen in jeder Datei, wie bei LaTeX."""
    w = schreiber(3)
    ziele = {f"abschnitt{n}": ArrayObject([w.pages[n].indirect_reference, N("/Fit")])
             for n in range(3)}
    if alt:
        w.root_object[N("/Dests")] = DictionaryObject({N("/" + k): v for k, v in ziele.items()})
    else:
        blatt = w._add_object(DictionaryObject({N("/Names"): ArrayObject(
            [x for k, v in ziele.items() for x in (TextStringObject(k), v)])}))
        w.root_object[N("/Names")] = DictionaryObject(
            {N("/Dests"): DictionaryObject({N("/Kids"): ArrayObject([blatt])})})
    name = N("/abschnitt2") if alt else TextStringObject("abschnitt2")
    w.pages[0][N("/Annots")] = ArrayObject([w._add_object(DictionaryObject({
        N("/Type"): N("/Annot"), N("/Subtype"): N("/Link"),
        N("/Rect"): ArrayObject(map(NumberObject, (0, 0, 9, 9))),
        N("/A"): DictionaryObject({N("/S"): N("/GoTo"), N("/D"): name})}))])
    eintrag = w.add_outline_item(title="Letzter", page_number=0).get_object()
    eintrag.pop("/A", None)
    eintrag[N("/Dest")] = name
    return fertig(w)


@pytest.mark.parametrize("alt", [False, True])
def test_links_eingefuegter_dateien_bleiben_in_ihrer_datei(alt):
    b = Bearbeitung(mit_zielen(alt), 3)
    b.fuege_ein([(mit_zielen(alt), 3), (mit_zielen(alt), 3)], 3)
    leser = PdfReader(io.BytesIO(baue(b.quellen, b.seiten)))
    assert [leser.get_destination_page_number(e) for e in leser.outline] == [2, 5, 8]
    nummer = {s.indirect_reference.idnum: i for i, s in enumerate(leser.pages)}
    for seite, soll in ((3, 5), (6, 8)):
        ziel = leser.pages[seite]["/Annots"][0].get_object()["/A"]["/D"]
        assert nummer[ziel[0].idnum] == soll


@pytest.mark.parametrize("alt", [False, True])
def test_zielnamen_geloeschter_seiten_sind_weg(alt):
    b = Bearbeitung(mit_zielen(alt), 3)
    b.loesche({1})
    ergebnis = baue(b.quellen, b.seiten)
    leser = PdfReader(io.BytesIO(ergebnis))
    assert sorted(n.lstrip("/") for n in leser.named_destinations) == ["abschnitt0", "abschnitt2"]
    assert b"abschnitt1" not in roh(ergebnis)
    assert leser.get_destination_page_number(leser.outline[0]) == 1


def test_gleichnamige_felder_bleiben_getrennt():
    b = Bearbeitung(Quelle(pdfs.formular()), 1)
    b.fuege_ein([(Quelle(pdfs.formular()), 1), (Quelle(pdfs.formular()), 1)], 1)
    leser = PdfReader(io.BytesIO(baue(b.quellen, b.seiten)))
    namen = [f.get_object()["/T"] for f in leser.root_object["/AcroForm"]["/Fields"]]
    assert len(set(namen)) == 3 and namen[1] == f"{namen[0]} (2)"


@pytest.mark.parametrize("grundzustand", [None, "/OFF"])
def test_ausgeblendete_ebenen_bleiben_ausgeblendet(grundzustand):
    from PySide6.QtCore import QSize

    from blattwerk.dokument import aus_daten
    w = schreiber(1)
    ebene = w._add_object(DictionaryObject(
        {N("/Type"): N("/OCG"), N("/Name"): TextStringObject("Entwurf")}))
    regeln = DictionaryObject({N("/OFF"): ArrayObject([ebene])})
    if grundzustand:
        regeln = DictionaryObject({N("/BaseState"): N(grundzustand)})
    w.root_object[N("/OCProperties")] = DictionaryObject(
        {N("/OCGs"): ArrayObject([ebene]), N("/D"): regeln})
    w.pages[0]["/Resources"][N("/Properties")] = DictionaryObject({N("/L"): ebene})
    inhalt = StreamObject()
    inhalt.set_data(b"/OC /L BDC 1 0 0 rg 0 0 300 300 re f EMC")
    w.pages[0][N("/Contents")] = w._add_object(inhalt)
    b = Bearbeitung(Quelle(pdfs.text(1)), 1)
    b.fuege_ein([(fertig(w), 1)], 1)
    ergebnis = baue(b.quellen, b.seiten)
    ebenen = PdfReader(io.BytesIO(ergebnis)).root_object["/OCProperties"]
    assert len(ebenen["/OCGs"]) == 1 and ebenen["/D"]["/OFF"] == ebenen["/OCGs"]
    bild = aus_daten(ergebnis).render(1, QSize(595, 842))
    farbe = bild.pixelColor(50, 800)
    assert farbe.alpha() == 0 or farbe.getRgb()[:3] == (255, 255, 255)
