"""Erzeugt alle Test-PDFs. Im Repository liegen keine echten Dokumente."""

import io

from pypdf import PdfWriter
from pypdf.annotations import Link
from pypdf.generic import (ArrayObject, DictionaryObject, NameObject, NumberObject,
                           StreamObject, TextStringObject)
from PySide6.QtCore import QBuffer, QIODevice, QRect, Qt
from PySide6.QtGui import QFont, QImage, QPainter, QPdfWriter


def _text(schreiber, seite, zeilen):
    schrift = DictionaryObject({
        NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"),
        NameObject("/BaseFont"): NameObject("/Helvetica"),
        NameObject("/Encoding"): NameObject("/WinAnsiEncoding")})
    seite[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/F1"): schrift})})
    inhalt = StreamObject()
    inhalt.set_data(b"BT /F1 18 Tf 22 TL 60 760 Td " + b"".join(
        b"(" + z.encode("cp1252") + b") Tj T* " for z in zeilen) + b"ET")
    seite[NameObject("/Contents")] = schreiber._add_object(inhalt)


def _bytes(schreiber):
    ausgabe = io.BytesIO()
    schreiber.write(ausgabe)
    return ausgabe.getvalue()


def text(seiten=3, breite=595, hoehe=842, kennwort=None):
    w = PdfWriter()
    for n in range(1, seiten + 1):
        seite = w.add_blank_page(breite, hoehe)
        _text(w, seite, [f"Blatt Nummer {n}", "Gemeinsames Wort: Übung"])
    if kennwort:
        w.encrypt(kennwort, algorithm="AES-256")
    return _bytes(w)


def scan():
    """Eine Seite, die nur aus einem Bild besteht."""
    bild = QImage(1240, 1754, QImage.Format.Format_Grayscale8)
    bild.fill(Qt.GlobalColor.white)
    maler = QPainter(bild)
    maler.setFont(QFont("Helvetica", 40))
    maler.drawText(100, 200, "Gescannter Brief")
    maler.fillRect(QRect(100, 300, 600, 300), Qt.GlobalColor.black)
    maler.end()
    puffer = QBuffer()
    puffer.open(QIODevice.OpenModeFlag.WriteOnly)
    pdf = QPdfWriter(puffer)
    pdf.setResolution(150)
    maler = QPainter(pdf)
    maler.drawImage(0, 0, bild)
    maler.end()
    return puffer.data().data()


def _erscheinung(w, farbe):
    bild = StreamObject()
    bild.set_data(farbe + b" rg 0 0 100 40 re f")
    bild.update({NameObject("/Type"): NameObject("/XObject"),
                 NameObject("/Subtype"): NameObject("/Form"),
                 NameObject("/BBox"): ArrayObject(map(NumberObject, (0, 0, 100, 40)))})
    return DictionaryObject({NameObject("/N"): w._add_object(bild)})


def formular(kennwort=None):
    """400 x 400 Punkte: blaues Formularfeld (y 60-100 von oben), roter Stempel (y 160-200)."""
    w = PdfWriter()
    seite = w.add_blank_page(400, 400)
    eintraege = []
    for art, y, farbe in (("/Widget", 300, b"0 0 1"), ("/Stamp", 200, b"1 0 0")):
        eintraege.append(w._add_object(DictionaryObject({
            NameObject("/Type"): NameObject("/Annot"), NameObject("/Subtype"): NameObject(art),
            NameObject("/Rect"): ArrayObject(map(NumberObject, (50, y, 150, y + 40))),
            NameObject("/F"): NumberObject(4), NameObject("/FT"): NameObject("/Tx"),
            NameObject("/T"): TextStringObject("feld"),
            NameObject("/AP"): _erscheinung(w, farbe)})))
    # als Verweise, wie es die meisten Programme schreiben
    seite[NameObject("/Annots")] = w._add_object(ArrayObject(eintraege))
    w._root_object[NameObject("/AcroForm")] = w._add_object(DictionaryObject(
        {NameObject("/Fields"): w._add_object(ArrayObject(eintraege[:1]))}))
    if kennwort:
        w.encrypt(kennwort, algorithm="AES-256")
    return _bytes(w)


def links(adresse="https://example.org/"):
    """Weblink (y 100-140 von oben) und Sprung auf Seite 3 (y 200-240 von oben)."""
    w = PdfWriter()
    for _ in range(3):
        w.add_blank_page(400, 400)
    w.add_annotation(0, Link(rect=(50, 260, 150, 300), url=adresse))
    w.add_annotation(0, Link(rect=(50, 160, 150, 200), target_page_index=2))
    return _bytes(w)


def signiert():
    """Trägt ein ausgefülltes Unterschriftsfeld (ohne echte Signatur)."""
    w = PdfWriter()
    w.add_blank_page(400, 400)
    wert = DictionaryObject({NameObject("/Type"): NameObject("/Sig")})
    feld = w._add_object(DictionaryObject({
        NameObject("/FT"): NameObject("/Sig"), NameObject("/T"): TextStringObject("u"),
        NameObject("/V"): w._add_object(wert)}))
    w._root_object[NameObject("/AcroForm")] = w._add_object(DictionaryObject(
        {NameObject("/Fields"): ArrayObject([feld]), NameObject("/SigFlags"): NumberObject(3)}))
    return _bytes(w)
