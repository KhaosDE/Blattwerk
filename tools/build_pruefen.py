"""Prüft das gebaute Programm: Startzeit und Weiterreichen an das laufende Fenster.

Aufruf im Projektordner: python tools/build_pruefen.py dist/Blattwerk/Blattwerk.exe
"""

import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "tests"))
import pdfs  # noqa: E402

LAEUFE = 5


def warte(bedingung, was, frist=30):
    ende = time.monotonic() + frist
    while not bedingung():
        if time.monotonic() > ende:
            sys.exit(f"FEHLER: {was} nicht innerhalb von {frist} Sekunden")
        time.sleep(0.05)


def main():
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
            warte(lambda: liste.exists() and all(
                d.name in liste.read_text(encoding="utf-8") for d in (kurz, lang, formular)),
                "Öffnen aller drei Dateien im laufenden Fenster")
        finally:
            for p in [erstes, *weitere]:
                p.kill()
        zeilen.append("- Drei Starts gleichzeitig: ein Fenster, alle Dateien geöffnet")
    print("\n".join(zeilen))


if __name__ == "__main__":
    main()
