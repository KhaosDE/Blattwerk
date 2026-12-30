"""Seiten ordnen und mit Anmerkungen versehen.

Bearbeitet wird nur eine Liste von Seiten im Arbeitsspeicher. „baue“ erzeugt daraus die
PDF, für die Anzeige ebenso wie zum Speichern. Die geöffneten Dateien bleiben unberührt.
"""

import io
import re
import secrets
from typing import NamedTuple

from pypdf import PageObject, PasswordType, PdfReader, PdfWriter
from pypdf.constants import UserAccessPermissions
from pypdf.generic import (ArrayObject, DictionaryObject, NameObject, NullObject, NumberObject,
                           StreamObject, TextStringObject)

from blattwerk import anmerkungen


class BearbeitungsFehler(Exception):
    """Der Text ist für den Nutzer gedacht."""


class Seite(NamedTuple):
    quelle: int
    nr: int
    drehung: int = 0
    anmerkungen: tuple = ()  # neue
    geloescht: tuple = ()  # Nummern der entfernten Anmerkungen aus der Datei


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

    def _setze_seite(self, platz, **werte):
        self._setze(tuple(s._replace(**werte) if i == platz else s
                          for i, s in enumerate(self.seiten)))

    def merke_an(self, platz, neue, statt=None):
        """Fügt eine Anmerkung hinzu, bei „statt“ anstelle einer anderen."""
        s = self.seiten[platz]
        alte = next((a for a in s.anmerkungen if a.kennung == statt), None)
        if isinstance(statt, int):
            neue = neue._replace(statt=statt)
        elif alte:
            neue = neue._replace(statt=alte.statt)
        self._setze_seite(platz, anmerkungen=(
            *(a for a in s.anmerkungen if a is not alte), neue))

    def loesche_anmerkung(self, platz, kennung):
        s = self.seiten[platz]
        aus_datei = kennung
        if not isinstance(kennung, int):
            aus_datei = next(a.statt for a in s.anmerkungen if a.kennung == kennung)
        self._setze_seite(
            platz, anmerkungen=tuple(a for a in s.anmerkungen if a.kennung != kennung),
            geloescht=s.geloescht if aus_datei < 0 else (*s.geloescht, aus_datei))

    def antworten(self, platz, kennung):
        """Zahl der Antworten, die mit dieser Anmerkung verschwinden würden."""
        s = self.seiten[platz]
        nr = kennung if isinstance(kennung, int) else next(
            a.statt for a in s.anmerkungen if a.kennung == kennung)
        vorhandene = anmerkungen.lies(_gelesene_seite(self.quellen[s.quelle], s.nr))
        return sum(a.antworten for a in vorhandene if a.nr == nr)

    def lage(self, platz, anzeigegroesse):
        """Umrechnung zwischen Anzeige und PDF für diese Seite."""
        s = self.seiten[platz]
        return _sicher(lambda: anmerkungen.Lage(
            _gelesene_seite(self.quellen[s.quelle], s.nr), s.drehung, anzeigegroesse))

    def anmerkungen(self, platz):
        """Paare aus Kennung und Anmerkung, die unterste zuerst. Die Kennung ist bei
        Anmerkungen aus der Datei eine Nummer."""
        s = self.seiten[platz]
        vorhandene = _sicher(lambda: anmerkungen.lies(
            _gelesene_seite(self.quellen[s.quelle], s.nr)))
        weg = {*s.geloescht, *(a.statt for a in s.anmerkungen)}
        return ([(a.nr, a) for a in vorhandene if a.nr not in weg]
                + [(a.kennung, a) for a in s.anmerkungen])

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


def _gelesene_seite(quelle, nr):
    if quelle.seiten is None:
        quelle.seiten = list(_leser(quelle)[0].pages)
    return quelle.seiten[nr]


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


def darf_bearbeitet_werden(quelle, anmerken=False):
    """False, wenn der Ersteller das Ordnen (oder Anmerken) ausgeschlossen hat."""
    eigenes = UserAccessPermissions.ADD_OR_MODIFY if anmerken else (
        UserAccessPermissions.ASSEMBLE_DOC)

    def pruefe():
        leser, art = _leser(quelle)
        if art != PasswordType.USER_PASSWORD:
            return True
        return bool(leser.user_access_permissions
                    & (UserAccessPermissions.MODIFY | eigenes))
    return _sicher(pruefe)


def sperrt_andere_aus(quelle):
    """True, wenn die Datei mit dem Kennwort des Besitzers geöffnet wurde und zum Öffnen
    sonst ein anderes gilt. Dieses ist unbekannt und lässt sich nicht erhalten."""
    def pruefe():
        leser, art = _leser(quelle)
        if art != PasswordType.OWNER_PASSWORD:
            return False
        from pypdf._encryption import AlgV4, AlgV5  # nur dort einzeln prüfbar

        v = leser._encryption
        kennwort = v._encode_password(quelle.kennwort)
        if v.version > 4:
            return not AlgV5.verify_user_password(
                v.revision, kennwort, v.values.user_password_value,
                v.values.user_encryption_value)
        return not AlgV4.verify_user_password(
            kennwort, v.revision, v.key_size, v.values.owner_password_value,
            v.values.user_password_value, v.permissions, v.id1_entry, v.encrypt_metadata)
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
    if anzeige:  # Beschreibung für Vorleseprogramme: oft sehr groß, hier unnötig
        erste.root_object.pop("/StructTreeRoot", None)
    w = PdfWriter(clone_from=erste)
    alle = {(0, n): s for n, s in enumerate(_eigene_seiten(w))}
    for q in sorted({s.quelle for s in seiten} - {0}):
        vorher = len(w.pages)
        leser = _mit_eigenen_seiten(_leser(quellen[q])[0])
        dortige = list(leser.pages)
        for s in seiten:  # vor dem Übernehmen, danach stimmen die Nummern nicht mehr
            if s.quelle == q:
                anmerkungen.benenne(dortige[s.nr], s.anmerkungen)
                if s.geloescht:
                    anmerkungen.entferne(dortige[s.nr], s.geloescht)
        _trenne_namen(w, leser)
        w.append(leser)
        _uebernimm_ebenen(w, leser)
        alle.update({(q, n): s for n, s in enumerate(list(w.pages)[vorher:])})

    gewaehlt = [alle[s.quelle, s.nr] for s in seiten]
    for seite, angabe in zip(gewaehlt, seiten, strict=True):
        if angabe.quelle == 0:
            anmerkungen.benenne(seite, angabe.anmerkungen)
            if angabe.geloescht:
                _entferne_anmerkungen(w, seite, angabe.geloescht, gewaehlt)
        anmerkungen.schreibe(w, seite, angabe.anmerkungen)
    behalten = {(s.quelle, s.nr) for s in seiten}
    entfernt = [s for platz, s in alle.items() if platz not in behalten]
    for seite, angabe in zip(gewaehlt, seiten, strict=True):
        if angabe.drehung:
            seite[NameObject("/Rotate")] = NumberObject(
                (int(_hole(seite, "/Rotate", 0)) + angabe.drehung) % 360)
    for seite in entfernt:  # w.remove_page verwechselt gleich aussehende Seiten
        w._replace_object(seite.indirect_reference, NullObject())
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


def _entferne_anmerkungen(w, seite, nummern, alle_seiten):
    entfernt = anmerkungen.entferne(seite, nummern)
    noch_da = {getattr(v, "idnum", None) for s in alle_seiten for v in _hole(s, "/Annots", [])}
    weg = {v.idnum for v in entfernt} - noch_da
    if weg and "/StructTreeRoot" in w.root_object:
        _entferne_beschreibungen(w, weg)
    for verweis in entfernt:
        if verweis.idnum in weg:
            w._replace_object(verweis, NullObject())


def _entferne_beschreibungen(w, nummern):
    """Die Beschreibung für Vorleseprogramme kann den Text der Anmerkung wiederholen."""
    def zeigt_darauf(kind):
        if getattr(kind, "idnum", None) in nummern:
            return True
        kind = kind.get_object()
        return (isinstance(kind, DictionaryObject)
                and getattr(kind.get("/Obj"), "idnum", None) in nummern)

    for element in w._objects:
        if not isinstance(element, DictionaryObject) or "/K" not in element:
            continue
        kinder = _hole(element, "/K")
        kinder = (list(list.__iter__(kinder)) if isinstance(kinder, ArrayObject)
                  else [element.raw_get("/K")])
        bleibend = [k for k in kinder if not zeigt_darauf(k)]
        if len(bleibend) < len(kinder):
            element[NameObject("/K")] = ArrayObject(bleibend)
            for text in ("/Alt", "/ActualText", "/E", "/T"):
                element.pop(text, None)


def _mit_eigenen_seiten(leser):
    """pypdf verliert beim Einfügen Anmerkungen, wenn eine Seite mehrfach geführt wird."""
    nummern = [s.indirect_reference.idnum for s in leser.pages]
    if len(set(nummern)) == len(nummern):
        return leser
    w = PdfWriter(clone_from=leser)
    _ordne(w, _eigene_seiten(w))
    ausgabe = io.BytesIO()
    w.write(ausgabe)
    ausgabe.seek(0)
    return PdfReader(ausgabe)


def _eigene_seiten(w):
    """Manche PDFs führen dieselbe Seite mehrfach. Jede bekommt ein eigenes Objekt."""
    seiten, bekannt = [], set()
    for seite in list(w.pages):
        # bei mehrfach geführten Seiten gilt nur noch das zuletzt angelegte Objekt
        seite = seite.indirect_reference.get_object()
        if seite.indirect_reference.idnum in bekannt:
            kopie = PageObject(w)
            kopie.update(dict.items(seite))
            w._add_object(kopie)
            seite = kopie
        bekannt.add(seite.indirect_reference.idnum)
        seiten.append(seite)
    return seiten


def _trenne_namen(w, leser):
    """Sprungziele und Formularfelder heißen in vielen PDFs gleich. Ohne Trennung führten
    Links der eingefügten Datei in die erste, und gleichnamige Felder gälten als eines."""
    ziele = leser.named_destinations

    def loese_auf(eintrag):
        aktion = _hole(eintrag, "/A")
        for ort, schluessel in ((eintrag, "/Dest"), (aktion, "/D")):
            if not isinstance(ort, DictionaryObject):
                continue
            name = _hole(ort, schluessel)
            if isinstance(name, (str, bytes)) and str(name) in ziele and (
                    ort is eintrag or _hole(aktion, "/S") == "/GoTo"):
                ort[NameObject(schluessel)] = ziele[str(name)].dest_array

    for seite in leser.pages:
        for eintrag in _hole(seite, "/Annots", []):
            eintrag = eintrag.get_object()
            if isinstance(eintrag, DictionaryObject):
                loese_auf(eintrag)
    offen, besucht = [_hole(leser.root_object, "/Outlines")], set()
    while offen:
        knoten = offen.pop()
        if isinstance(knoten, DictionaryObject) and id(knoten) not in besucht:
            besucht.add(id(knoten))
            loese_auf(knoten)
            offen += [_hole(knoten, "/First"), _hole(knoten, "/Next")]
    leser.root_object.pop("/Dests", None)
    _hole(leser.root_object, "/Names", {}).pop("/Dests", None)

    def felder(wurzel):
        for verweis in _hole(_hole(wurzel, "/AcroForm", {}), "/Fields", []):
            feld = verweis.get_object()
            if isinstance(feld, DictionaryObject) and "/T" in feld:
                yield feld

    vergeben = {str(_hole(f, "/T")) for f in felder(w.root_object)}
    for feld in felder(leser.root_object):
        name = neu = str(_hole(feld, "/T"))
        n = 2
        while neu in vergeben:
            neu, n = f"{name} ({n})", n + 1
        if neu != name:
            feld[NameObject("/T")] = TextStringObject(neu)


def _uebernimm_ebenen(w, leser):
    """Ausgeblendete Ebenen der eingefügten Datei bleiben ausgeblendet."""
    dort = _hole(leser.root_object, "/OCProperties")
    if not isinstance(dort, DictionaryObject):
        return
    neu = w._id_translated[id(leser)]

    def verweise(liste):
        return [w.get_object(neu[v.idnum, v.generation]).indirect_reference
                for v in liste or [] if (getattr(v, "idnum", None), getattr(
                    v, "generation", None)) in neu]

    regeln = _hole(dort, "/D", {})
    alle = verweise(_hole(dort, "/OCGs"))
    if _hole(regeln, "/BaseState") == "/OFF":
        an = {v.idnum for v in verweise(_hole(regeln, "/ON"))}
        aus = [v for v in alle if v.idnum not in an]
    else:
        aus = verweise(_hole(regeln, "/OFF"))
    wurzel = w.root_object
    if not isinstance(_hole(wurzel, "/OCProperties"), DictionaryObject):
        wurzel[NameObject("/OCProperties")] = DictionaryObject()
    hier = _hole(wurzel, "/OCProperties")
    if not isinstance(_hole(hier, "/D"), DictionaryObject):
        hier[NameObject("/D")] = DictionaryObject()
    hier_regeln = _hole(hier, "/D")
    versteckt = {v.idnum for v in aus}
    for ort, schluessel, dazu in (
            (hier, "/OCGs", alle), (hier_regeln, "/OFF", aus), (hier_regeln, "/Order", alle),
            (hier_regeln, "/ON", [v for v in alle if v.idnum not in versteckt])):
        ort[NameObject(schluessel)] = ArrayObject([*_hole(ort, schluessel, []), *dazu])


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
    for seite in gewaehlt:
        _kuerze_bestandteile(seite)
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
    _kuerze_ziele(wurzel)


def _kuerze_ziele(wurzel):
    """Die Namen von Sprungzielen enthalten oft Überschriften."""
    def lebt(ziel):
        ziel = ziel.get_object()
        if isinstance(ziel, DictionaryObject):
            ziel = _hole(ziel, "/D")
        return isinstance(ziel, ArrayObject) and bool(ziel) and not _leer(ziel[0])

    alte = _hole(wurzel, "/Dests")
    if isinstance(alte, DictionaryObject):
        for name in [n for n, ziel in dict.items(alte) if not lebt(ziel)]:
            del alte[name]
    namen = _hole(wurzel, "/Names", {})
    if "/Dests" not in namen:
        return
    paare, offen, besucht = [], [_hole(namen, "/Dests")], set()
    while offen:
        knoten = offen.pop(0)
        if not isinstance(knoten, DictionaryObject) or id(knoten) in besucht:
            continue
        besucht.add(id(knoten))
        liste = _hole(knoten, "/Names", [])
        paare += [(n, z) for n, z in zip(list.__iter__(liste[0::2]), list.__iter__(liste[1::2]),
                                         strict=False) if lebt(z)]
        offen[:0] = [k.get_object() for k in _hole(knoten, "/Kids", [])]
    namen[NameObject("/Dests")] = DictionaryObject(
        {NameObject("/Names"): ArrayObject([teil for paar in paare for teil in paar])})


# --- Bilder und andere Bestandteile, die sich mehrere Seiten teilen -------------------


def _inhalt(objekt):
    if isinstance(objekt, ArrayObject):
        return b"\n".join(_inhalt(teil.get_object()) for teil in objekt)
    return objekt.get_data() if isinstance(objekt, StreamObject) else b""


def _namen(inhalt):
    """Alle Namen, die im Seiteninhalt vorkommen. Lieber einer zu viel als einer zu wenig."""
    gefunden = set()
    for name in re.findall(rb"/([^\s()<>\[\]{}/%\x00]*)", inhalt):
        name = re.sub(rb"#([0-9A-Fa-f]{2})", lambda t: bytes([int(t[1], 16)]), name)
        gefunden.add("/" + name.decode("latin-1"))
    return gefunden


def _kuerze_bestandteile(seite):
    """Viele Programme geben allen Seiten dasselbe Verzeichnis ihrer Bilder und Schriften.
    Darüber blieben die Bilder gelöschter Seiten in der Datei. Jede Seite bekommt deshalb
    ein eigenes, nur mit dem, was sie benutzt."""
    besucht = set()
    _kuerze_verzeichnis(seite, _inhalt(_hole(seite, "/Contents")), besucht)
    for eintrag in _hole(seite, "/Annots", []):
        eintrag = eintrag.get_object()
        offen = [_hole(eintrag, "/AP")] if isinstance(eintrag, DictionaryObject) else []
        while offen:
            aussehen = offen.pop()
            if isinstance(aussehen, StreamObject):
                _kuerze_verzeichnis(aussehen, _inhalt(aussehen), besucht)
            elif isinstance(aussehen, DictionaryObject):
                offen += [z.get_object() for z in dict.values(aussehen)]


def _kuerze_verzeichnis(besitzer, inhalt, besucht):
    if id(besitzer) in besucht:
        return
    besucht.add(id(besitzer))
    verzeichnis = _hole(besitzer, "/Resources")
    if not isinstance(verzeichnis, DictionaryObject):
        return
    namen, gesehen, wuchs = _namen(inhalt), set(), True

    def benutzt(schluessel):
        return (schluessel in namen or not schluessel.isascii()
                or schluessel.startswith("/Default"))  # gelten, ohne genannt zu werden

    while wuchs:  # Bestandteile ohne eigenes Verzeichnis benutzen dieses mit
        wuchs = False
        for art, eintraege in list(dict.items(verzeichnis)):
            eintraege = eintraege.get_object()
            if not isinstance(eintraege, DictionaryObject):
                continue
            for schluessel, wert in list(dict.items(eintraege)):
                if (art, schluessel) in gesehen or not benutzt(schluessel):
                    continue
                gesehen.add((art, schluessel))
                for teil, teilinhalt in _teile(art, wert.get_object()):
                    if "/Resources" in teil:
                        _kuerze_verzeichnis(teil, teilinhalt, besucht)
                    else:
                        namen |= _namen(teilinhalt)
                        wuchs = True
    neu = DictionaryObject()
    for art, eintraege in dict.items(verzeichnis):
        inneres = eintraege.get_object()
        if isinstance(inneres, DictionaryObject):
            eintraege = DictionaryObject(
                {s: w for s, w in dict.items(inneres) if benutzt(s)})
        neu[art] = eintraege
    besitzer[NameObject("/Resources")] = neu


def _teile(art, wert):
    """Bestandteile mit eigenem Zeicheninhalt: Formulare, Muster, Masken, gezeichnete
    Schriften."""
    if not isinstance(wert, DictionaryObject):
        return []
    if art == "/XObject" and _hole(wert, "/Subtype") == "/Form" or art == "/Pattern":
        return [(wert, _inhalt(wert))]
    if art == "/ExtGState":
        maske = _hole(wert, "/SMask")
        gruppe = _hole(maske, "/G") if isinstance(maske, DictionaryObject) else None
        return [(gruppe, _inhalt(gruppe))] if gruppe is not None else []
    if art == "/Font" and _hole(wert, "/Subtype") == "/Type3":
        zeichen = _hole(wert, "/CharProcs", {})
        return [(wert, b"\n".join(_inhalt(z.get_object()) for z in dict.values(zeichen)))]
    return []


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
