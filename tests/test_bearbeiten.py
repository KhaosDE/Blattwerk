import io

import pytest
from pypdf import PdfReader, PdfWriter
from pypdf.constants import UserAccessPermissions as Rechte
from pypdf.generic import (ArrayObject, DictionaryObject, NameObject, NumberObject,
                           TextStringObject)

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
