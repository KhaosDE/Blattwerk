"""PDF-Dateien laden. Die Datei wird nur gelesen, nie verändert."""

import io
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QBuffer, QIODevice
from PySide6.QtPdf import QPdfDocument

from blattwerk.speichern import stand


class LeseFehler(Exception):
    """Die Datei lässt sich nicht anzeigen; der Text ist für den Nutzer gedacht."""


class KennwortNoetig(Exception):
    """Die Datei verlangt ein (anderes) Kennwort."""


@dataclass
class Quelle:
    """Inhalt einer geöffneten Datei. Das Kennwort bleibt nur im Arbeitsspeicher; es wird
    gebraucht, damit die Datei beim Speichern geschützt bleibt."""

    daten: bytes
    kennwort: str = ""
    stand: tuple | None = None  # der Datei, kurz vor dem Lesen
    seiten: list | None = None  # von pypdf gelesen, erst wenn Anmerkungen gebraucht werden

    def __repr__(self):
        return f"Quelle({len(self.daten)} Byte)"


def lade(pfad, kennwort="", parent=None):
    """Nur das geladene QPdfDocument, siehe lade_quelle."""
    return lade_quelle(pfad, kennwort, parent)[1]


def lade_quelle(pfad, kennwort="", parent=None):
    """Liest die Datei ganz in den Speicher und gibt Quelle und QPdfDocument zurück.

    Dadurch bleibt die Datei unter Windows nicht gesperrt, solange sie angezeigt wird.
    """
    name = Path(pfad).name
    gelesen = stand(pfad)
    try:
        daten = Path(pfad).read_bytes()
    except FileNotFoundError:
        raise LeseFehler(f"„{name}“ wurde nicht gefunden. Vielleicht wurde die Datei "
                         "verschoben, umbenannt oder gelöscht.") from None
    except PermissionError:
        raise LeseFehler(f"Windows verweigert den Zugriff auf „{name}“.") from None
    except OSError as fehler:
        raise LeseFehler(f"„{name}“ lässt sich nicht lesen: {fehler.strerror}") from None
    if not daten:
        raise LeseFehler(f"„{name}“ ist leer (0 Byte).")

    dokument = aus_daten(daten, kennwort, parent)
    fehler = dokument.error()
    if fehler == QPdfDocument.Error.IncorrectPassword:
        dokument.deleteLater()
        raise KennwortNoetig(name)
    if fehler == QPdfDocument.Error.UnsupportedSecurityScheme:
        dokument.deleteLater()
        raise LeseFehler(f"„{name}“ ist mit einem Verfahren geschützt, "
                         "das Blattwerk nicht öffnen kann.")
    if dokument.status() != QPdfDocument.Status.Ready or dokument.pageCount() < 1:
        dokument.deleteLater()
        raise LeseFehler(f"„{name}“ ist beschädigt oder keine PDF-Datei.")

    ersatz = _mit_sichtbaren_formularfeldern(daten, kennwort)
    if ersatz:
        neu = aus_daten(ersatz, "", parent)
        if (neu.status() == QPdfDocument.Status.Ready
                and neu.pageCount() == dokument.pageCount()):
            dokument.deleteLater()
            return Quelle(daten, kennwort, gelesen), neu
        neu.deleteLater()
    return Quelle(daten, kennwort, gelesen), dokument


def aus_daten(daten, kennwort="", parent=None):
    dokument = QPdfDocument(parent)
    puffer = QBuffer(dokument)
    puffer.setData(daten)
    puffer.open(QIODevice.OpenModeFlag.ReadOnly)
    if kennwort:
        dokument.setPassword(kennwort)
    dokument.load(puffer)
    if kennwort:
        dokument.setPassword("")  # nach dem Laden nicht mehr nötig
    return dokument


def _mit_sichtbaren_formularfeldern(daten, kennwort):
    """Qt PDF zeichnet Formularfelder nicht. Für die Anzeige entsteht deshalb im
    Speicher eine Kopie, in der die Felder als Stempel gelten. None: nicht nötig
    oder nicht möglich."""
    try:
        from pypdf import PdfReader, PdfWriter

        leser = PdfReader(io.BytesIO(daten))
        if leser.is_encrypted and not leser.decrypt(kennwort):
            return None
        if "/AcroForm" not in leser.root_object:
            return None
        from blattwerk.bearbeiten import zeige_formularfelder

        schreiber = PdfWriter(clone_from=leser)
        if not zeige_formularfelder(schreiber):
            return None
        ausgabe = io.BytesIO()
        schreiber.write(ausgabe)
        return ausgabe.getvalue()
    except Exception:  # fehlerhafte Formulardaten: Seite ohne Felder ist besser als keine
        return None
