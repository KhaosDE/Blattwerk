"""Seiten ordnen: drehen, löschen, verschieben, einfügen, trennen.

Bearbeitet wird nur eine Liste von Seiten im Arbeitsspeicher. „baue“ erzeugt daraus die
PDF, für die Anzeige ebenso wie zum Speichern. Die geöffneten Dateien bleiben unberührt.
"""

import io
import secrets
from typing import NamedTuple

from pypdf import PasswordType, PdfReader, PdfWriter
from pypdf.constants import UserAccessPermissions
from pypdf.generic import (ArrayObject, DictionaryObject, NameObject, NullObject, NumberObject)


class BearbeitungsFehler(Exception):
    """Der Text ist für den Nutzer gedacht."""


class Seite(NamedTuple):
    quelle: int
    nr: int
    drehung: int = 0


class Bearbeitung:
    """Seitenfolge eines Dokuments mit Rückgängig und Wiederholen."""

    def __init__(self, quelle, seitenzahl):
        self.quellen = [quelle]
        self.seiten = tuple(Seite(0, n) for n in range(seitenzahl))
        self._unveraendert = self.seiten
        self._gespeichert = self.seiten
        self._zurueck, self._vor = [], []

    @property
    def geaendert(self):
        return self.seiten != self._gespeichert

    @property
    def wie_geoeffnet(self):
        return self.seiten == self._unveraendert

    def kann_zurueck(self):
        return bool(self._zurueck)

    def kann_vor(self):
        return bool(self._vor)

    def ist_gespeichert(self):
        self._gespeichert = self.seiten

    def stand(self):
        return self.seiten, list(self._zurueck), list(self._vor), list(self.quellen)

    def stelle_her(self, stand):
        self.seiten, self._zurueck, self._vor, self.quellen = stand

    def _setze(self, seiten):
        if seiten != self.seiten:
            self._zurueck.append(self.seiten)
            self._vor.clear()
            self.seiten = tuple(seiten)

    def drehe(self, auswahl, grad):
        self._setze(tuple(s._replace(drehung=(s.drehung + grad) % 360) if i in auswahl else s
                          for i, s in enumerate(self.seiten)))

    def loesche(self, auswahl):
        rest = tuple(s for i, s in enumerate(self.seiten) if i not in auswahl)
        if not rest:
            raise BearbeitungsFehler("Eine PDF braucht mindestens eine Seite. "
                                     "Es lassen sich nicht alle löschen.")
        self._setze(rest)

    def verschiebe(self, auswahl, vor):
        """Setzt die Seiten vor die Seite „vor“. Gibt ihre neuen Plätze zurück."""
        auswahl = sorted(auswahl)
        bewegt = tuple(self.seiten[i] for i in auswahl)
        davor = tuple(s for i, s in enumerate(self.seiten) if i < vor and i not in auswahl)
        danach = tuple(s for i, s in enumerate(self.seiten) if i >= vor and i not in auswahl)
        self._setze(davor + bewegt + danach)
        return list(range(len(davor), len(davor) + len(bewegt)))

    def fuege_ein(self, quellen, vor):
        """„quellen“: Paare aus Quelle und Seitenzahl. Gibt die Plätze der neuen Seiten zurück."""
        neu = []
        for quelle, seitenzahl in quellen:
            self.quellen.append(quelle)
            neu += [Seite(len(self.quellen) - 1, n) for n in range(seitenzahl)]
        self._setze(self.seiten[:vor] + tuple(neu) + self.seiten[vor:])
        return list(range(vor, vor + len(neu)))

    def rueckgaengig(self):
        if self._zurueck:
            self._vor.append(self.seiten)
            self.seiten = self._zurueck.pop()

    def wiederhole(self):
        if self._vor:
            self._zurueck.append(self.seiten)
            self.seiten = self._vor.pop()


# --- Eigenschaften einer Datei ----------------------------------------------------


def _hole(woerterbuch, schluessel, sonst=None):
    """Wie .get(), löst aber Verweise auf; das tut pypdf bei .get() nicht."""
    wert = woerterbuch.get(schluessel)
    wert = wert.get_object() if wert is not None else None
    return sonst if wert is None or isinstance(wert, NullObject) else wert


def _leser(quelle):
    leser = PdfReader(io.BytesIO(quelle.daten))
    art = leser.decrypt(quelle.kennwort) if leser.is_encrypted else None
    if art == PasswordType.NOT_DECRYPTED:
        raise BearbeitungsFehler("Diese PDF lässt sich nicht entschlüsseln.")
    return leser, art


def _sicher(arbeit):
    """pypdf meldet beschädigte Dateien mit vielen verschiedenen Ausnahmen."""
    try:
        return arbeit()
    except BearbeitungsFehler:
        raise
    except Exception as fehler:
        raise BearbeitungsFehler("Diese PDF ist ungewöhnlich aufgebaut und lässt sich "
                                 f"nicht bearbeiten. ({type(fehler).__name__})") from fehler


def ist_geschuetzt(quelle):
    """Verlangt die Datei ein Kennwort oder schränkt sie die Nutzung ein?"""
    return _sicher(lambda: _leser(quelle)[0].is_encrypted)


def darf_bearbeitet_werden(quelle):
    """False, wenn der Ersteller Änderungen ausgeschlossen hat."""
    def pruefe():
        leser, art = _leser(quelle)
        if art != PasswordType.USER_PASSWORD:
            return True
        return bool(leser.user_access_permissions
                    & (UserAccessPermissions.MODIFY | UserAccessPermissions.ASSEMBLE_DOC))
    return _sicher(pruefe)


def ist_signiert(quelle):
    def unterschrieben(felder, art=None):
        for eintrag in felder or []:
            feld = eintrag.get_object()
            if not isinstance(feld, DictionaryObject):
                continue
            eigene = _hole(feld, "/FT", art)
            if eigene == "/Sig" and _hole(feld, "/V") is not None:
                return True
            if unterschrieben(_hole(feld, "/Kids"), eigene):
                return True
        return False

    def pruefe():
        wurzel = _leser(quelle)[0].root_object
        return "/Perms" in wurzel or unterschrieben(
            _hole(_hole(wurzel, "/AcroForm", {}), "/Fields"))
    return _sicher(pruefe)


# --- PDF erzeugen -------------------------------------------------------------------


def baue(quellen, seiten, anzeige=False, auszug=False):
    """Erzeugt die PDF mit genau diesen Seiten.

    anzeige: unverschlüsselt und mit Formularfeldern als Stempel, weil Qt PDF sie sonst
    nicht zeichnet. auszug: Teil eines Dokuments, ohne dessen angehängte Dateien.
    """
    return _sicher(lambda: _baue(quellen, seiten, anzeige, auszug))


def _baue(quellen, seiten, anzeige, auszug):
    erste, art = _leser(quellen[0])
    w = PdfWriter(clone_from=erste)
    alle = {(0, n): s for n, s in enumerate(list(w.pages))}
    for q in sorted({s.quelle for s in seiten} - {0}):
        vorher = len(w.pages)
        w.append(_leser(quellen[q])[0])
        alle.update({(q, n): s for n, s in enumerate(list(w.pages)[vorher:])})

    gewaehlt = [alle[s.quelle, s.nr] for s in seiten]
    behalten = {(s.quelle, s.nr) for s in seiten}
    entfernt = [s for platz, s in alle.items() if platz not in behalten]
    for seite, angabe in zip(gewaehlt, seiten, strict=True):
        if angabe.drehung:
            seite[NameObject("/Rotate")] = NumberObject(
                (int(_hole(seite, "/Rotate", 0)) + angabe.drehung) % 360)
    for seite in entfernt:
        w.remove_page(seite, clean=True)
    _ordne(w, gewaehlt)

    wurzel = w.root_object
    if [tuple(s[:2]) for s in seiten] != [(0, n) for n in range(len(seiten))] or entfernt:
        wurzel.pop("/PageLabels", None)  # gelten für die alte Reihenfolge
    if entfernt:
        _entferne_spuren(w, gewaehlt)
    if auszug:
        wurzel.pop("/AF", None)
        if "/Names" in wurzel:
            wurzel["/Names"].pop("/EmbeddedFiles", None)
    if anzeige:
        zeige_formularfelder(w)
    if not anzeige:  # wirft auch die Inhalte gelöschter Seiten aus der Datei
        w.compress_identical_objects(remove_duplicates=False, remove_unreferenced=True)
    if not anzeige and erste.is_encrypted:
        _verschluessle(w, quellen[0].kennwort, erste, art)
    ausgabe = io.BytesIO()
    w.write(ausgabe)
    return ausgabe.getvalue()


def _ordne(w, gewaehlt):
    """Baut den Seitenbaum neu auf. pypdf hat vererbte Angaben schon in die Seiten kopiert."""
    knoten = w.root_object["/Pages"]
    verweis = w.root_object.raw_get("/Pages")
    for schluessel in ("/Rotate", "/MediaBox", "/CropBox", "/Resources"):
        knoten.pop(schluessel, None)
    knoten[NameObject("/Kids")] = ArrayObject([s.indirect_reference for s in gewaehlt])
    knoten[NameObject("/Count")] = NumberObject(len(gewaehlt))
    for seite in gewaehlt:
        seite[NameObject("/Parent")] = verweis
    w.flattened_pages = None


def _leer(objekt):
    return objekt is None or isinstance(objekt.get_object(), NullObject)


def _entferne_spuren(w, gewaehlt):
    """Nimmt Lesezeichen, Formularwerte und Textbeschreibungen gelöschter Seiten heraus."""
    wurzel = w.root_object
    wurzel.pop("/StructTreeRoot", None)
    wurzel.pop("/MarkInfo", None)

    formular = _hole(wurzel, "/AcroForm")
    if isinstance(formular, DictionaryObject):
        lebend = {e.idnum for s in gewaehlt for e in _hole(s, "/Annots", [])
                  if hasattr(e, "idnum")}

        def bleibt(verweis):
            feld = verweis.get_object()
            if not isinstance(feld, DictionaryObject):
                return False
            if "/Kids" in feld:
                kinder = [k for k in feld["/Kids"] if bleibt(k)]
                feld[NameObject("/Kids")] = ArrayObject(kinder)
                return bool(kinder)
            return getattr(verweis, "idnum", None) in lebend

        formular[NameObject("/Fields")] = ArrayObject(
            [f for f in _hole(formular, "/Fields", []) if bleibt(f)])
        formular.pop("/XFA", None)
        formular.pop("/CO", None)

    if "/Outlines" in wurzel:
        ziele = {name for name, ziel in w.named_destinations.items()
                 if not _leer(ziel.get("/Page"))}
        if not _kuerze_lesezeichen(wurzel["/Outlines"], ziele, set()):
            wurzel.pop("/Outlines")


def _ziel_fehlt(eintrag, ziele):
    ziel = _hole(eintrag, "/Dest")
    aktion = _hole(eintrag, "/A")
    if ziel is None and isinstance(aktion, DictionaryObject):
        if _hole(aktion, "/S") != "/GoTo":
            return False
        ziel = _hole(aktion, "/D")
    if ziel is None:
        return True
    if isinstance(ziel, ArrayObject):
        return not ziel or _leer(ziel[0])
    return str(ziel) not in ziele


def _kuerze_lesezeichen(eltern, ziele, besucht):
    """Entfernt Lesezeichen ohne Ziel. Gibt die Zahl der verbliebenen Kinder zurück."""
    bleibend = []
    verweis = eltern.raw_get("/First") if "/First" in eltern else None
    while verweis is not None and verweis.idnum not in besucht:
        besucht.add(verweis.idnum)
        eintrag = verweis.get_object()
        weiter = eintrag.raw_get("/Next") if "/Next" in eintrag else None
        kinder = _kuerze_lesezeichen(eintrag, ziele, besucht)
        if kinder or not _ziel_fehlt(eintrag, ziele):
            bleibend.append(verweis)
        verweis = weiter
    for schluessel in ("/First", "/Last", "/Count"):
        eltern.pop(schluessel, None)
    for i, verweis in enumerate(bleibend):
        eintrag = verweis.get_object()
        for schluessel, nachbar in (("/Prev", i - 1), ("/Next", i + 1)):
            eintrag.pop(schluessel, None)
            if 0 <= nachbar < len(bleibend):
                eintrag[NameObject(schluessel)] = bleibend[nachbar]
    if bleibend:
        eltern[NameObject("/First")] = bleibend[0]
        eltern[NameObject("/Last")] = bleibend[-1]
        eltern[NameObject("/Count")] = NumberObject(len(bleibend))
    return len(bleibend)


def _verschluessle(w, kennwort, leser, art):
    """Der Kennwortschutz der geöffneten Datei bleibt erhalten."""
    if art == PasswordType.USER_PASSWORD:
        # Das Kennwort für die Rechte ist unbekannt; Einschränkungen bleiben bestehen.
        w.encrypt(user_password=kennwort, owner_password=secrets.token_urlsafe(24),
                  permissions_flag=leser.user_access_permissions, algorithm="AES-256")
    else:
        w.encrypt(user_password=kennwort, algorithm="AES-256")


def zeige_formularfelder(w):
    """Lässt Formularfelder als Stempel gelten. True, wenn es welche gab."""
    gefunden = False
    for seite in w.pages:
        for eintrag in _hole(seite, "/Annots", []):
            feld = eintrag.get_object()
            if (isinstance(feld, DictionaryObject) and _hole(feld, "/Subtype") == "/Widget"
                    and "/AP" in feld):
                feld[NameObject("/Subtype")] = NameObject("/Stamp")
                gefunden = True
    return gefunden
