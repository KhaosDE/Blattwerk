import pytest
from PySide6.QtCore import QSize

import pdfs
from blattwerk.ansicht import zeichenoptionen
from blattwerk.dokument import KennwortNoetig, LeseFehler, lade


def bild(dokument, nr=0, groesse=QSize(400, 400)):
    return dokument.render(nr, groesse, zeichenoptionen())


def test_text(text_pdf):
    dokument = lade(text_pdf)
    assert dokument.pageCount() == 3
    assert "Übung" in dokument.getAllText(1).text()


def test_scan_wird_gezeichnet_und_hat_keinen_text(datei):
    dokument = lade(datei("scan.pdf", pdfs.scan()))
    assert dokument.pageCount() == 1
    assert not dokument.getAllText(0).text().strip()
    seite = bild(dokument, groesse=QSize(595, 842))
    dunkel = sum(seite.pixelColor(x, y).lightness() < 40 and seite.pixelColor(x, y).alpha() > 200
                 for x in range(0, 595, 5) for y in range(0, 842, 5))
    assert dunkel > 500


def test_kennwort(datei):
    pfad = datei("geheim.pdf", pdfs.text(kennwort="richtig"))
    for versuch in ("", "falsch"):
        with pytest.raises(KennwortNoetig):
            lade(pfad, versuch)
    dokument = lade(pfad, "richtig")
    assert dokument.pageCount() == 3
    assert dokument.password() == ""


@pytest.mark.parametrize("daten, teil", [
    (b"", "ist leer"),
    (b"kein pdf", "beschädigt"),
    (pdfs.text()[:200], "beschädigt"),
    (b"%PDF-1.7\n%%EOF", "beschädigt"),
])
def test_beschaedigt(datei, daten, teil):
    with pytest.raises(LeseFehler, match=teil):
        lade(datei("kaputt.pdf", daten))


def test_fehlende_datei(tmp_path):
    with pytest.raises(LeseFehler, match="nicht gefunden"):
        lade(tmp_path / "weg.pdf")


@pytest.mark.parametrize("kennwort", [None, "richtig"])
def test_formularfelder_und_stempel_sind_sichtbar(datei, kennwort):
    pfad = datei("formular.pdf", pdfs.formular(kennwort))
    vorher = pfad.read_bytes()
    seite = bild(lade(pfad, kennwort or ""))
    assert seite.pixelColor(100, 80).getRgb() == (0, 0, 255, 255)
    assert seite.pixelColor(100, 180).getRgb() == (255, 0, 0, 255)
    assert pfad.read_bytes() == vorher


def test_datei_bleibt_nicht_gesperrt(text_pdf):
    dokument = lade(text_pdf)
    text_pdf.unlink()  # scheitert unter Windows, wenn die Datei noch offen ist
    assert not bild(dokument, 2).isNull()
