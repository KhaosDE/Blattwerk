"""Sicheres Speichern: Zwischendatei schreiben und prüfen, Original sichern, erst dann ersetzen."""

import os
import shutil
import time
from pathlib import Path


class SpeicherFehler(Exception):
    """Der Text ist für den Nutzer gedacht."""


def stand(pfad):
    """Erkennt, ob sich eine Datei geändert hat. None: nicht vorhanden."""
    try:
        daten = os.stat(pfad)
        return daten.st_mtime_ns, daten.st_size
    except OSError:
        return None


def freier_name(pfad):
    """Der Pfad selbst oder, falls belegt, mit angehängter Nummer."""
    pfad = Path(pfad)
    kandidat, n = pfad, 2
    while kandidat.exists():
        kandidat = pfad.with_name(f"{pfad.stem} ({n}){pfad.suffix}")
        n += 1
    return kandidat


def speichere(pfad, daten, pruefe, sichern=True, erwartet=None):
    """Schreibt die Datei. Bei jedem Fehler bleibt das Original, wie es war.

    pruefe: bekommt den Pfad der Zwischendatei und löst bei Mängeln eine Ausnahme aus.
    erwartet: Stand, den die vorhandene Datei haben muss (nicht von anderen geändert).
    Gibt den Pfad der Sicherungskopie zurück oder None.
    """
    pfad = Path(pfad)
    if not pfad.parent.is_dir():
        raise SpeicherFehler(f"Der Ordner ist nicht erreichbar:\n{pfad.parent}")
    zwischen = freier_name(pfad.with_name(f"~{pfad.stem}.blattwerk-tmp"))
    sicherung = None
    try:
        with open(zwischen, "xb") as datei:
            datei.write(daten)
            datei.flush()
            os.fsync(datei.fileno())
        if zwischen.read_bytes() != daten:
            raise SpeicherFehler("Die Datei wurde nicht richtig geschrieben. "
                                 "Das Original ist unverändert.")
        pruefe(zwischen)
        if erwartet is not None and stand(pfad) not in (erwartet, None):
            raise SpeicherFehler(f"„{pfad.name}“ wurde inzwischen von einem anderen Programm "
                                 "geändert. Bitte mit „Speichern unter“ einen anderen Namen "
                                 "wählen.")
        if sichern and pfad.exists():
            sicherung = _sichere(pfad)
        os.replace(zwischen, pfad)
    except OSError as fehler:
        raise SpeicherFehler(_erklaere(pfad, fehler)) from None
    finally:
        try:
            zwischen.unlink(missing_ok=True)
        except OSError:
            pass
    return sicherung


def _sichere(pfad):
    zeit = time.strftime("%Y-%m-%d %H.%M.%S")
    ziel = freier_name(pfad.with_name(f"{pfad.stem} (Sicherung {zeit}){pfad.suffix}"))
    shutil.copy2(pfad, ziel)
    if ziel.read_bytes() != pfad.read_bytes():
        raise SpeicherFehler("Die Sicherungskopie ließ sich nicht richtig anlegen. "
                             "Das Original ist unverändert.")
    return ziel


def _erklaere(pfad, fehler):
    text = (f"„{pfad.name}“ wurde nicht gespeichert. Das Original ist unverändert, deine "
            "Änderungen sind in Blattwerk noch da.\n\n")
    if isinstance(fehler, (PermissionError, FileNotFoundError)):
        # Der überwachte Ordnerzugriff meldet sich je nach Fall mit einem der beiden Fehler.
        return text + (
            "Windows verweigert das Schreiben. Mögliche Gründe:\n"
            "• Die Datei ist in einem anderen Programm geöffnet oder schreibgeschützt.\n"
            "• Der überwachte Ordnerzugriff schützt den Ordner. Dann in der Windows-Sicherheit "
            "unter „Ransomware-Schutz“ nur Blattwerk als App zulassen.\n\n"
            "Mit „Speichern unter“ kannst du einen anderen Ordner wählen.")
    return text + f"Grund: {fehler.strerror or fehler}"
