"""PDF-Dateien laden. Die Datei wird nur gelesen, nie verändert."""

import io
from pathlib import Path

from PySide6.QtCore import QBuffer, QIODevice
from PySide6.QtPdf import QPdfDocument


class LeseFehler(Exception):
    """Die Datei lässt sich nicht anzeigen; der Text ist für den Nutzer gedacht."""


class KennwortNoetig(Exception):
    """Die Datei verlangt ein (anderes) Kennwort."""


def lade(pfad, kennwort="", parent=None):
    """Liest die Datei ganz in den Speicher und gibt ein geladenes QPdfDocument zurück.

    Dadurch bleibt die Datei unter Windows nicht gesperrt, solange sie angezeigt wird.
    """
    name = Path(pfad).name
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

    dokument = _aus_daten(daten, kennwort, parent)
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
        neu = _aus_daten(ersatz, "", parent)
        if (neu.status() == QPdfDocument.Status.Ready
                and neu.pageCount() == dokument.pageCount()):
            dokument.deleteLater()
            return neu
        neu.deleteLater()
    return dokument


def _aus_daten(daten, kennwort, parent):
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
        from pypdf.generic import NameObject

        leser = PdfReader(io.BytesIO(daten))
        if leser.is_encrypted and not leser.decrypt(kennwort):
            return None
        if "/AcroForm" not in leser.root_object:
            return None
        schreiber = PdfWriter(clone_from=leser)
        gefunden = False
        for seite in schreiber.pages:
            for eintrag in seite.get("/Annots") or []:
                feld = eintrag.get_object()
                if feld.get("/Subtype") == "/Widget" and "/AP" in feld:
                    feld[NameObject("/Subtype")] = NameObject("/Stamp")
                    gefunden = True
        if not gefunden:
            return None
        ausgabe = io.BytesIO()
        schreiber.write(ausgabe)
        return ausgabe.getvalue()
    except Exception:  # fehlerhafte Formulardaten: Seite ohne Felder ist besser als keine
        return None
