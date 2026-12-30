"""Programmstart."""

import argparse
import json
import os
import sys
import traceback
from pathlib import Path

from PySide6.QtCore import (QLibraryInfo, QLocale, QSettings, QStandardPaths, QTimer,
                            QTranslator)
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QMessageBox

from blattwerk.fenster import Hauptfenster
from blattwerk.instanz import Instanz
from blattwerk.startzeit import sekunden_seit_start

SYMBOL = Path(__file__).parent / "symbol.ico"


def datenordner():
    """Einstellungen und Sperrdatei; unter Windows %LOCALAPPDATA%\\Blattwerk."""
    ordner = Path(os.environ.get("BLATTWERK_DATEN") or QStandardPaths.writableLocation(
        QStandardPaths.StandardLocation.AppLocalDataLocation))
    ordner.mkdir(parents=True, exist_ok=True)
    return ordner


def _zeige_unerwarteten_fehler(art, wert, spur):
    if sys.stderr:
        traceback.print_exception(art, wert, spur)
    QMessageBox.critical(None, "Blattwerk", "Unerwarteter Fehler:\n"
                         + "".join(traceback.format_exception_only(art, wert)))


def main(argumente=None):
    parser = argparse.ArgumentParser(prog="Blattwerk")
    parser.add_argument("dateien", nargs="*")
    parser.add_argument("--startzeit", metavar="ERGEBNIS",
                        help="Startzeit in diese Datei schreiben und beenden")
    parser.add_argument("--selbsttest", metavar="ERGEBNIS",
                        help="Version in diese Datei schreiben und beenden")
    parser.add_argument("--update-einspielen", metavar="PROGRAMMORDNER", type=Path,
                        help="nur intern: Programmdateien dort durch diese Fassung ersetzen")
    optionen = parser.parse_args(argumente)
    pfade = [os.path.abspath(p) for p in optionen.dateien]

    app = QApplication(sys.argv[:1])
    app.setApplicationName("Blattwerk")
    app.setWindowIcon(QIcon(str(SYMBOL)))
    sys.excepthook = _zeige_unerwarteten_fehler
    QLocale.setDefault(QLocale(QLocale.Language.German, QLocale.Country.Germany))
    uebersetzer = QTranslator(app)
    if uebersetzer.load("qtbase_de",
                        QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)):
        app.installTranslator(uebersetzer)

    if optionen.selbsttest:
        from blattwerk.update import selbsttest
        selbsttest(optionen.selbsttest)
        return 0
    ordner = datenordner()
    if optionen.update_einspielen:
        return _spiele_update_ein(optionen.update_einspielen, ordner, pfade)

    instanz = Instanz(ordner, app)
    erste = bool(optionen.startzeit) or instanz.werde_erste()
    if not erste and instanz.sende(pfade):
        return 0

    fenster = Hauptfenster(QSettings(str(ordner / "einstellungen.ini"),
                                     QSettings.Format.IniFormat))

    def gestartet():
        if fenster.startzeit is not None:
            return
        fenster.startzeit = sekunden_seit_start()
        if optionen.startzeit:
            Path(optionen.startzeit).write_text(
                json.dumps({"sekunden": fenster.startzeit}), encoding="utf-8")
            fenster.close()

    def von_anderem_start(weitere):
        fenster.nach_vorn()
        fenster.oeffne_spaeter(weitere)

    instanz.dateien.connect(von_anderem_start)
    fenster.show()
    if pfade:
        fenster.erste_seite_gezeigt.connect(gestartet)
        fenster.oeffne_spaeter(pfade)
    else:
        QTimer.singleShot(0, fenster, gestartet)
    if erste and getattr(sys, "frozen", False):
        QTimer.singleShot(5000, fenster, fenster.raeume_update_auf)
    return app.exec()


def _spiele_update_ein(programmordner, datenordner, dateien):
    from blattwerk.update import PROGRAMM, UpdateFehler, spiele_ein, starte

    try:
        spiele_ein(programmordner, datenordner / "instanz.lock")
        ergebnis = 0
    except UpdateFehler as fehler:
        QMessageBox.warning(None, "Blattwerk", str(fehler))
        ergebnis = 1
    try:
        starte([programmordner / PROGRAMM, "--", *dateien], programmordner)
    except OSError as fehler:
        QMessageBox.warning(None, "Blattwerk", f"Blattwerk lässt sich nicht starten:\n{fehler}")
        ergebnis = 1
    return ergebnis
