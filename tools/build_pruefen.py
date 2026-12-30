"""Prüft das gebaute Programm: Startzeit und Weiterreichen an das laufende Fenster.

Aufruf im Projektordner: python tools/build_pruefen.py dist/Blattwerk/Blattwerk.exe
"""

import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path[:0] = [str(Path(__file__).parent.parent), str(Path(__file__).parent.parent / "tests")]
from PySide6.QtCore import QCoreApplication, QLockFile  # noqa: E402

import pdfs  # noqa: E402
from blattwerk import __version__, update  # noqa: E402

LAEUFE = 5


def warte(bedingung, was, frist=30):
    ende = time.monotonic() + frist
    while not bedingung():
        if time.monotonic() > ende:
            sys.exit(f"FEHLER: {was} nicht innerhalb von {frist} Sekunden")
        time.sleep(0.05)


def steht_in(liste, *namen):
    """Windows sperrt die Einstellungen kurz, während Blattwerk sie schreibt."""
    try:
        text = liste.read_text(encoding="utf-8")
    except (FileNotFoundError, PermissionError):
        return False
    return all(n in text for n in namen)


def pruefe_update(gebaut, ordner, datei):
    """Spielt die gebaute Fassung über eine laufende Installation ein."""
    ziel = ordner / "Programm mit Leerzeichen"
    neu = ziel / update.ARBEIT / "neu"
    daten = ordner / "daten-update"
    umgebung = {**os.environ, "BLATTWERK_DATEN": str(daten)}
    shutil.copytree(gebaut, ziel, symlinks=True)
    shutil.copytree(gebaut, neu, symlinks=True)
    (neu / "_internal" / "marke.txt").write_text("neu", encoding="utf-8")
    (ziel / "eigene Datei.txt").write_text("bleibt", encoding="utf-8")
    sperre = QLockFile(str(daten / "instanz.lock"))

    def laufende():
        return sperre.getLockInfo()[0] if (daten / "instanz.lock").exists() else 0

    altes = subprocess.Popen([ziel / update.PROGRAMM], env=umgebung)
    try:
        warte(lambda: laufende() == altes.pid, "Start der alten Fassung")
        (ziel / update.ARBEIT / update.MERKDATEI).touch()  # wie bei update.uebergib
        einspieler = subprocess.Popen([neu / update.PROGRAMM, "--update-einspielen", ziel,
                                       "--", datei], env=umgebung, cwd=ziel)
        time.sleep(7)  # die alte Fassung räumt 5 s nach ihrem Start auf
        if not (neu / "_internal" / "marke.txt").exists():
            sys.exit("FEHLER: laufende Fassung hat das wartende Update gelöscht")
        if (ziel / "_internal" / "marke.txt").exists() or einspieler.poll() is not None:
            sys.exit("FEHLER: Update hat nicht auf das Ende der alten Fassung gewartet")
    finally:
        altes.kill()
        altes.wait()
    if einspieler.wait(90) != 0:
        sys.exit("FEHLER: Einspielen gescheitert")
    liste = daten / "einstellungen.ini"
    warte(lambda: steht_in(liste, datei.name),
          "Neustart nach dem Update mit geöffneter Datei")
    try:
        if not (ziel / "_internal" / "marke.txt").exists():
            sys.exit("FEHLER: Programmdateien wurden nicht ausgetauscht")
        if not (ziel / "eigene Datei.txt").exists():
            sys.exit("FEHLER: fremde Datei im Programmordner gelöscht")
        warte(lambda: not (ziel / update.ARBEIT).exists(), "Aufräumen nach dem Update")
    finally:
        os.kill(laufende(), signal.SIGTERM)
    return "- Update über eine laufende Fassung: ausgetauscht, neu gestartet, aufgeräumt"


def pruefe_selbsttest(exe, ordner):
    ergebnis = ordner / "selbsttest.json"
    subprocess.run([exe, "--selbsttest", ergebnis], timeout=60, check=True)
    if json.loads(ergebnis.read_text(encoding="utf-8")) != {"version": __version__, "tls": True}:
        sys.exit("FEHLER: Selbsttest: " + ergebnis.read_text(encoding="utf-8"))
    return f"- Selbsttest: Version {__version__}, verschlüsselte Verbindungen möglich"


def main():
    app = QCoreApplication([])  # noqa: F841
    exe = str(Path(sys.argv[1]).resolve())
    zeilen = ["Startzeit bis zur ersten gezeichneten Seite (Ziel auf dem PC: unter 2 s)"]
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as ordner:
        ordner = Path(ordner)
        umgebung = {**os.environ, "BLATTWERK_DATEN": str(ordner / "daten")}
        kurz, lang, formular = (ordner / n for n in ("kurz.pdf", "lang.pdf", "formular.pdf"))
        kurz.write_bytes(pdfs.text(1))
        lang.write_bytes(pdfs.text(300))
        formular.write_bytes(pdfs.formular())
        for name, datei in (("1 Seite", kurz), ("300 Seiten", lang), ("Formular", formular)):
            zeiten = []
            for i in range(LAEUFE):
                ergebnis = ordner / f"{datei.stem}{i}.json"
                subprocess.run([exe, "--startzeit", str(ergebnis), str(datei)],
                               env=umgebung, timeout=60, check=True)
                zeiten.append(json.loads(ergebnis.read_text(encoding="utf-8"))["sekunden"])
            zeilen.append(f"- {name}: " + ", ".join(f"{z:.2f} s" for z in zeiten))

        erstes = subprocess.Popen([exe, str(kurz)], env=umgebung)
        try:
            # auch der gleichzeitige Start mehrerer Dateien muss in einem Fenster landen
            weitere = [subprocess.Popen([exe, str(d)], env=umgebung) for d in (lang, formular)]
            warte(lambda: sum(p.poll() is None for p in [erstes, *weitere]) == 1,
                  "Weiterreichen an das laufende Fenster")
            liste = ordner / "daten" / "einstellungen.ini"
            warte(lambda: steht_in(liste, kurz.name, lang.name, formular.name),
                  "Öffnen aller drei Dateien im laufenden Fenster")
        finally:
            for p in [erstes, *weitere]:
                p.kill()
        zeilen.append("- Drei Starts gleichzeitig: ein Fenster, alle Dateien geöffnet")
        zeilen.append(pruefe_selbsttest(exe, ordner))
        if os.environ.get("GITHUB_ACTIONS"):
            update.hole("https://github.com/KhaosDE/Blattwerk")
            zeilen.append("- Verschlüsselte Abfrage bei GitHub: klappt")
        zeilen.append(pruefe_update(Path(exe).parent, ordner, kurz))
    print("\n".join(zeilen))


if __name__ == "__main__":
    main()
