"""Update von GitHub: suchen, laden, prüfen, einspielen.

Der einzige Internetzugriff des Programms, und nur auf Klick. Ablauf:
1. Das laufende Programm lädt die ZIP nach <Programmordner>/_update, prüft die Prüfsumme,
   entpackt sie nach _update/neu und startet die neue Fassung zur Probe.
2. Es beendet sich und übergibt an die neue Fassung in _update/neu. Diese tauscht die
   Programmdateien aus (laufende Dateien lassen sich unter Windows nicht ersetzen).
3. Die ausgetauschte Fassung startet und räumt _update weg.
"""

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import zipfile
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QEventLoop, QLockFile, QTimer, QUrl
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest, QSslSocket

from blattwerk import __version__

ADRESSE = "https://api.github.com/repos/KhaosDE/Blattwerk/releases/latest"
HERKUNFT = "https://github.com/KhaosDE/Blattwerk/releases/download/"
PAKET = "Blattwerk-Windows.zip"
PROGRAMM = "Blattwerk.exe" if sys.platform == "win32" else "Blattwerk"
TEILE = ("_internal", PROGRAMM)
ARBEIT = "_update"


class UpdateFehler(Exception):
    """Update nicht möglich; der Text ist für den Nutzer gedacht."""


class Abgebrochen(Exception):
    pass


@dataclass
class Fassung:
    version: str
    adresse: str
    pruefsumme: str
    groesse: int


def programmordner():
    """Ordner der gebauten Fassung, None beim Start aus dem Quelltext."""
    return Path(sys.executable).parent if getattr(sys, "frozen", False) else None


def als_zahlen(version):
    if not re.fullmatch(r"v?\d+(\.\d+)*", version):
        raise UpdateFehler(f"Unbekannte Versionsangabe: {version}")
    return tuple(int(t) for t in version.removeprefix("v").split("."))


# --- Suchen und Laden ----------------------------------------------------------


def hole(adresse, ziel=None, fortschritt=lambda da, alle: True):
    """Lädt eine Adresse. Ohne Ziel: Inhalt als bytes. Mit Ziel: schreibt die Datei und
    gibt ihre SHA-256-Prüfsumme zurück. Das Fenster bleibt dabei bedienbar."""
    netz = QNetworkAccessManager()
    anfrage = QNetworkRequest(QUrl(adresse))
    anfrage.setRawHeader(b"User-Agent", b"Blattwerk")
    anfrage.setTransferTimeout(30_000)
    antwort = netz.get(anfrage)
    schleife = QEventLoop()
    inhalt, summe = bytearray(), hashlib.sha256()
    abbruch, schreibfehler = [], []
    datei = open(ziel, "wb") if ziel else None

    def lies():
        daten = antwort.readAll().data()
        try:
            if datei:
                datei.write(daten)
                summe.update(daten)
            else:
                inhalt.extend(daten)
        except OSError as fehler:
            schreibfehler.append(fehler)
            antwort.abort()

    def stand(da, alle):
        if not abbruch and not fortschritt(da, alle):
            abbruch.append(True)
            antwort.abort()

    antwort.readyRead.connect(lies)
    antwort.downloadProgress.connect(stand)
    antwort.finished.connect(schleife.quit)
    try:
        if not antwort.isFinished():
            schleife.exec()
        if antwort.isOpen():
            lies()
    finally:
        if datei:
            datei.close()
    if abbruch:
        raise Abgebrochen
    if schreibfehler:
        raise UpdateFehler(f"Die Datei lässt sich nicht speichern: {schreibfehler[0].strerror}")
    status = antwort.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
    if status == 404:
        raise UpdateFehler("Es ist noch keine Fassung veröffentlicht.")
    if status in (403, 429):
        raise UpdateFehler("GitHub nimmt gerade keine weiteren Anfragen an. "
                           "Bitte in einer Stunde noch einmal versuchen.")
    if antwort.error() != QNetworkReply.NetworkError.NoError:
        raise UpdateFehler("Keine Verbindung zu GitHub. Besteht eine Internetverbindung?\n\n"
                           + antwort.errorString())
    return summe.hexdigest() if ziel else bytes(inhalt)


def suche(adresse=ADRESSE, herkunft=HERKUNFT):
    """Die neueste veröffentlichte Fassung, None wenn die laufende aktuell ist."""
    try:
        daten = json.loads(hole(adresse))
        version = daten["tag_name"].removeprefix("v")
        if als_zahlen(version) <= als_zahlen(__version__):
            return None
        paket = next(p for p in daten["assets"] if p["name"] == PAKET)
        art, _, summe = (paket.get("digest") or "").partition(":")
        if (art != "sha256" or not re.fullmatch("[0-9a-f]{64}", summe)
                or not paket["browser_download_url"].startswith(herkunft)):
            raise ValueError
        return Fassung(version, paket["browser_download_url"], summe, int(paket["size"]))
    except (ValueError, KeyError, TypeError, AttributeError, StopIteration):
        raise UpdateFehler("Die Antwort von GitHub ist unvollständig. "
                           "Bitte später noch einmal versuchen.") from None


def bereite_vor(fassung, ordner, fortschritt):
    """Lädt, prüft und entpackt die Fassung; am installierten Programm ändert sich nichts."""
    arbeit = ordner / ARBEIT
    try:
        if arbeit.exists():
            shutil.rmtree(arbeit)
        arbeit.mkdir()
        zip_datei = arbeit / PAKET
        if hole(fassung.adresse, zip_datei, fortschritt) != fassung.pruefsumme:
            raise UpdateFehler("Der Download ist unvollständig oder verändert (Prüfsumme "
                               "stimmt nicht). Es wurde nichts eingespielt.")
        fortschritt(0, 0)
        im_hintergrund(lambda: _entpacke(zip_datei, arbeit / "neu"))
        im_hintergrund(lambda: _probestart(arbeit / "neu", fassung.version))
    except OSError as fehler:
        raeume_auf(ordner)
        raise UpdateFehler(f"In den Programmordner lässt sich nicht schreiben:\n{ordner}\n\n"
                           f"{fehler.strerror or fehler}") from None
    except (UpdateFehler, Abgebrochen):
        raeume_auf(ordner)
        raise


def _entpacke(zip_datei, ziel):
    try:
        with zipfile.ZipFile(zip_datei) as paket:
            paket.extractall(ziel)
    except zipfile.BadZipFile:
        raise UpdateFehler("Die geladene Datei ist keine gültige ZIP-Datei.") from None
    zip_datei.unlink()
    if not all((ziel / teil).exists() for teil in TEILE):
        raise UpdateFehler("Die geladene Datei enthält kein vollständiges Blattwerk.")


def _probestart(ordner, version):
    ergebnis = ordner.parent / "probe.json"
    try:
        starte([ordner / PROGRAMM, "--selbsttest", ergebnis], ordner.parent).wait(60)
        gemeldet = json.loads(ergebnis.read_text(encoding="utf-8"))["version"]
    except (OSError, ValueError, KeyError, subprocess.TimeoutExpired):
        raise UpdateFehler(
            "Die neue Fassung startet auf diesem PC nicht. Möglicherweise blockiert Windows "
            "sie (Smart App Control). Die bisherige Fassung bleibt unverändert.") from None
    if gemeldet != version:
        raise UpdateFehler(f"Die geladene Fassung meldet Version {gemeldet} statt {version}. "
                           "Es wurde nichts eingespielt.")


def im_hintergrund(arbeit):
    """Führt eine längere Arbeit aus, ohne das Fenster einzufrieren."""
    ergebnis = {}

    def lauf():
        try:
            arbeit()
        except Exception as fehler:
            ergebnis["fehler"] = fehler

    faden = threading.Thread(target=lauf)
    faden.start()
    schleife, takt = QEventLoop(), QTimer()
    takt.timeout.connect(lambda: faden.is_alive() or schleife.quit())
    takt.start(50)
    schleife.exec()
    faden.join()
    if "fehler" in ergebnis:
        raise ergebnis["fehler"]


def starte(befehl, arbeitsordner):
    """Startet eine andere Blattwerk-Fassung unabhängig vom laufenden Programm."""
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.kernel32.SetDllDirectoryW(None)  # sonst erbt sie unseren DLL-Ordner
    return subprocess.Popen([str(t) for t in befehl], cwd=str(arbeitsordner),
                            env={**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"})


# --- Einspielen (läuft in der neuen Fassung aus _update/neu) -----------------------


def uebergib(ordner, dateien):
    """Startet das Einspielen; das laufende Programm muss sich danach beenden."""
    try:
        starte([ordner / ARBEIT / "neu" / PROGRAMM, "--update-einspielen", ordner, "--",
                *dateien], ordner)
    except OSError as fehler:
        raise UpdateFehler(f"Die neue Fassung lässt sich nicht starten: {fehler}") from None


def spiele_ein(ordner, sperrdatei, frist=60):
    """Tauscht die Programmdateien aus. Bei einem Fehler steht danach wieder die alte
    Fassung an ihrem Platz."""
    arbeit = ordner / ARBEIT
    neu, bereit, alt = (arbeit / n for n in ("neu", "bereit", "alt"))
    sperre = QLockFile(str(sperrdatei))
    sperre.setStaleLockTime(0)
    if not sperre.tryLock(frist * 1000):
        raise UpdateFehler("Blattwerk läuft noch. Bitte alle Fenster schließen und das "
                           "Update noch einmal starten.")
    verschoben = []

    def verschiebe(von, nach):
        # Virenscanner halten frische Dateien manchmal kurz fest
        ende = time.monotonic() + frist / 3
        while True:
            try:
                os.rename(von, nach)
                break
            except PermissionError:
                if time.monotonic() > ende:
                    raise
                time.sleep(0.2)
        verschoben.append((von, nach))

    try:
        for rest in (bereit, alt):
            if rest.exists():
                shutil.rmtree(rest)
        bereit.mkdir()
        alt.mkdir()
        shutil.copytree(neu / "_internal", bereit / "_internal", symlinks=True)
        shutil.copy2(neu / PROGRAMM, bereit / PROGRAMM)
        for teil in TEILE:
            verschiebe(ordner / teil, alt / teil)
        for teil in TEILE:
            verschiebe(bereit / teil, ordner / teil)
    except OSError as fehler:
        for von, nach in reversed(verschoben):
            os.rename(nach, von)
        raise UpdateFehler("Das Update ließ sich nicht einspielen. Die bisherige Fassung "
                           f"bleibt erhalten.\n\n{fehler}") from None
    finally:
        sperre.unlock()


def raeume_auf(ordner):
    """Entfernt Reste eines Updates. Was noch benutzt wird, bleibt bis zum nächsten Start."""
    if ordner is not None:
        shutil.rmtree(ordner / ARBEIT, ignore_errors=True)


def selbsttest(ausgabe):
    Path(ausgabe).write_text(json.dumps(
        {"version": __version__, "tls": QSslSocket.supportsSsl()}), encoding="utf-8")
