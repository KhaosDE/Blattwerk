import os
import sys
import time

if sys.platform.startswith("linux"):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QCoreApplication, QEvent, QSettings
from PySide6.QtWidgets import QApplication

import pdfs
from blattwerk.fenster import Hauptfenster


@pytest.fixture(scope="session", autouse=True)
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def warte():
    def _warte(bedingung, frist=15):
        ende = time.monotonic() + frist
        while not bedingung():
            assert time.monotonic() < ende, "Bedingung wurde nicht rechtzeitig erfüllt"
            QApplication.processEvents()
            time.sleep(0.002)
    return _warte


@pytest.fixture
def datei(tmp_path):
    def _datei(name, daten):
        pfad = tmp_path / name
        pfad.write_bytes(daten)
        return pfad
    return _datei


class TestFenster(Hauptfenster):
    """Hauptfenster, das statt Dialogen vorbereitete Antworten nutzt."""

    __test__ = False

    def __init__(self, einstellungen):
        super().__init__(einstellungen)
        self.meldungen, self.kennwoerter, self.linkfragen = [], [], []
        self.kennwortfragen = []
        self.link_erlaubt = False
        self.fragen = []  # welche Rückfragen kamen
        self.ja = True  # Antwort auf Warnungen
        self.speicherantwort = "verwerfen"
        self.texte = []  # Antworten auf die Frage nach Notiz oder Text
        self.textfragen = []
        self.ziel, self.quellpfade, self.trennung = "", [], None

    def melde(self, text):
        self.meldungen.append(text)

    def frage_kennwort(self, name, falsch):
        self.kennwortfragen.append(falsch)
        return self.kennwoerter.pop(0)

    def frage_signatur(self, name):
        self.fragen.append("signatur")
        return self.ja

    def frage_besitzerkennwort(self, name):
        self.fragen.append("besitzer")
        return self.ja

    def frage_antworten(self, anzahl):
        self.fragen.append(f"antworten {anzahl}")
        return self.ja

    def frage_schutz_entfaellt(self, name):
        self.fragen.append("schutz")
        return self.ja

    def frage_speichern(self, name):
        self.fragen.append("speichern")
        return self.speicherantwort

    def frage_text(self, titel, text="", groesse=None):
        self.textfragen.append((text, groesse))
        return self.texte.pop(0)

    def frage_ziel(self, vorschlag):
        self.vorschlag = vorschlag
        return str(self.ziel)

    def frage_quellen(self):
        return [str(p) for p in self.quellpfade]

    def frage_trennung(self, seitenzahl):
        return self.trennung

    def frage_link(self, adresse):
        self.linkfragen.append(adresse)
        return self.link_erlaubt


@pytest.fixture
def einstellungen(tmp_path):
    return QSettings(str(tmp_path / "einstellungen.ini"), QSettings.Format.IniFormat)


@pytest.fixture
def fenster(einstellungen):
    f = TestFenster(einstellungen)
    f.resize(1000, 800)
    f.show()
    yield f
    f.speicherantwort = "verwerfen"
    f.close()
    f.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


@pytest.fixture
def text_pdf(datei):
    return datei("text.pdf", pdfs.text())
