"""Anmerkungen: Text markieren, Notiz anheften, Text auf die Seite schreiben.

Jede Anmerkung bekommt ihr Aussehen (/AP) mit in die Datei. Andere Programme zeigen sie so,
wie Blattwerk sie zeichnet, und Qt PDF zeigt Anmerkungen ohne Aussehen gar nicht.

Lagen stehen in PDF-Koordinaten der ungedrehten Seite. So bleibt eine Anmerkung an ihrer
Stelle, wenn die Seite danach gedreht wird.
"""

import math
import time
import uuid
from typing import NamedTuple

from pypdf.generic import (ArrayObject, DictionaryObject, FloatObject, NameObject, NullObject,
                           NumberObject, StreamObject, TextStringObject)
from PySide6.QtCore import QPointF, QRectF

MARKIERUNG, NOTIZ, TEXT = "/Highlight", "/Text", "/FreeText"
HERKUNFT = "Blattwerk-"  # Anfang der Kennung /NM
GELB = (1, 0.93, 0.35)
NOTIZGROESSE = 20
RAND = 3
ZEILE = 1.2  # Zeilenabstand in Schriftgrößen
# Anmerkungen, die sich löschen lassen. Links, Formularfelder und Anhänge gehören nicht dazu.
LOESCHBAR = {MARKIERUNG, NOTIZ, TEXT, "/Underline", "/StrikeOut", "/Squiggly", "/Ink", "/Square",
             "/Circle", "/Line", "/Polygon", "/PolyLine", "/Caret", "/Stamp"}
VERSTECKT_ODER_GESPERRT = 2 | 32 | 128


class Anmerkung(NamedTuple):
    art: str
    ecken: tuple  # je Rechteck: oben links, oben rechts, unten links, unten rechts
    text: str = ""
    groesse: float = 12
    kennung: str = ""
    zeit: str = ""
    statt: int = -1  # Nummer der Anmerkung aus der Datei, deren neue Fassung dies ist


def neue(art, ecken, text="", groesse=12):
    return Anmerkung(art, tuple(ecken), text, groesse, HERKUNFT + uuid.uuid4().hex,
                     time.strftime("D:%Y%m%d%H%M%S"))


class Vorhanden(NamedTuple):
    """Eine Anmerkung, die schon in der geöffneten Datei steht."""

    nr: int
    art: str
    ecken: tuple
    text: str
    groesse: float
    eigen: bool
    antworten: int


class Lage:
    """Rechnet zwischen Anzeige (oben links beginnend) und PDF-Koordinaten um."""

    def __init__(self, seite, drehung, anzeigegroesse):
        rahmen = seite.cropbox
        aussen = seite.mediabox
        self.x0 = max(min(rahmen.left, rahmen.right), min(aussen.left, aussen.right))
        self.x1 = min(max(rahmen.left, rahmen.right), max(aussen.left, aussen.right))
        self.y0 = max(min(rahmen.bottom, rahmen.top), min(aussen.bottom, aussen.top))
        self.y1 = min(max(rahmen.bottom, rahmen.top), max(aussen.bottom, aussen.top))
        self.drehung = (round(int(seite.rotation) / 90) * 90 + drehung) % 360
        breite = self.y1 - self.y0 if self.drehung % 180 else self.x1 - self.x0
        self.masstab = anzeigegroesse.width() / breite if breite else 1

    def zu_pdf(self, punkt):
        u, v = punkt.x() / self.masstab, punkt.y() / self.masstab
        x, y = {0: (self.x0 + u, self.y1 - v), 90: (self.x0 + v, self.y0 + u),
                180: (self.x1 - u, self.y0 + v), 270: (self.x1 - v, self.y1 - u)}[self.drehung]
        return round(x, 2), round(y, 2)

    def zu_anzeige(self, x, y):
        u, v = {0: (x - self.x0, self.y1 - y), 90: (y - self.y0, x - self.x0),
                180: (self.x1 - x, y - self.y0), 270: (self.y1 - y, self.x1 - x)}[self.drehung]
        return QPointF(u * self.masstab, v * self.masstab)

    def ecken(self, r):
        """Rechteck der Anzeige als vier PDF-Punkte."""
        return tuple(z for p in (r.topLeft(), r.topRight(), r.bottomLeft(), r.bottomRight())
                     for z in self.zu_pdf(p))

    def rechteck(self, ecken):
        punkte = [self.zu_anzeige(*ecken[i:i + 2]) for i in range(0, 8, 2)]
        xs, ys = [p.x() for p in punkte], [p.y() for p in punkte]
        return QRectF(min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys))


# --- Text setzen --------------------------------------------------------------------


def nicht_darstellbar(text):
    """Zeichen, die in der eingebauten Schrift fehlen."""
    fehlend = []
    for zeichen in text:
        try:
            if zeichen not in "\n\t" and (ord(zeichen) < 32 or not zeichen.encode("cp1252")):
                fehlend.append(zeichen)
        except UnicodeEncodeError:
            fehlend.append(zeichen)
    return "".join(dict.fromkeys(fehlend))


def _breite(text, groesse):
    from pypdf._codecs.core_font_metrics import CORE_FONT_METRICS

    breiten = CORE_FONT_METRICS["Helvetica"].character_widths
    return sum(breiten.get(z, 600) for z in text) * groesse / 1000


def umbrich(text, groesse, platz):
    """Zeilen, die in „platz“ passen; bricht an Leerzeichen, notfalls mitten im Wort."""
    zeilen = []
    for absatz in text.replace("\t", "    ").split("\n"):
        zeile = None
        for wort in absatz.split(" "):
            probe = wort if zeile is None else f"{zeile} {wort}"
            if zeile and _breite(probe, groesse) > platz:
                zeilen.append(zeile)
                probe = wort
            while _breite(probe, groesse) > platz and len(probe) > 1:
                n = next(n for n in range(len(probe) - 1, 0, -1)
                         if n == 1 or _breite(probe[:n], groesse) <= platz)
                zeilen.append(probe[:n])
                probe = probe[n:]
            zeile = probe
        zeilen.append(zeile)
    return zeilen


def textflaeche(text, groesse, ort, seite):
    """Rechteck in der Anzeige (Punkte) für Text ab „ort“, ganz auf der Seite."""
    platz = max(min(150, seite.width() - 2 * RAND), seite.width() - ort.x() - 4 * RAND)
    zeilen = umbrich(text, groesse, platz)
    breite = max(_breite(z, groesse) for z in zeilen) + 2 * RAND + 1
    hoehe = len(zeilen) * groesse * ZEILE + 2 * RAND
    x = max(0, min(ort.x(), seite.width() - breite))
    y = max(0, min(ort.y(), seite.height() - hoehe))
    return QRectF(x, y, breite, hoehe)


# --- In die PDF schreiben --------------------------------------------------------------


def _zahlen(*werte):
    return ArrayObject(FloatObject(round(w, 3)) for w in werte)


def _aussehen(w, inhalt, kasten, matrix=None, bestandteile=None):
    aussehen = StreamObject()
    aussehen.set_data(inhalt)
    aussehen.update({
        NameObject("/Type"): NameObject("/XObject"), NameObject("/Subtype"): NameObject("/Form"),
        NameObject("/BBox"): _zahlen(*kasten),
        NameObject("/Resources"): bestandteile or DictionaryObject()})
    if matrix:
        aussehen[NameObject("/Matrix")] = _zahlen(*matrix)
    return w._add_object(aussehen)


def _markierung(w, a):
    pfade = b"".join(b"%.2f %.2f m %.2f %.2f l %.2f %.2f l %.2f %.2f l h f\n"
                     % (*e[0:4], *e[6:8], *e[4:6]) for e in a.ecken)
    zustand = DictionaryObject({NameObject("/BM"): NameObject("/Multiply")})
    return _aussehen(
        w, b"/G gs %g %g %g rg\n" % GELB + pfade, _rahmen(a), bestandteile=DictionaryObject(
            {NameObject("/ExtGState"): DictionaryObject({NameObject("/G"): zustand})}))


def _aufrecht(w, a, inhalt, breite, hoehe, bestandteile=None):
    """Aussehen, das bei der Drehung aufrecht steht, bei der es entstand."""
    x1, y1, x2, y2 = a.ecken[0][:4]
    laenge = math.hypot(x2 - x1, y2 - y1) or 1
    c, s = round((x2 - x1) / laenge), round((y2 - y1) / laenge)
    return _aussehen(w, inhalt, (0, 0, breite, hoehe), (c, s, -s, c, 0, 0), bestandteile)


def _masse(a):
    e = a.ecken[0]
    return (math.hypot(e[2] - e[0], e[3] - e[1]), math.hypot(e[4] - e[0], e[5] - e[1]))


def _notiz(w, a):
    g = NOTIZGROESSE
    inhalt = (b"%g %g %g rg 0.35 0.3 0 RG 1 w 1 4 18 15 re B\n" % GELB
              + b"5 4 m 5 0.8 l 9 4 l b\n4.5 14.5 m 15.5 14.5 l 4.5 11.5 m 15.5 11.5 l "
              b"4.5 8.5 m 11 8.5 l S")
    return _aufrecht(w, a, inhalt, g, g)


def _freitext(w, a):
    breite, hoehe = _masse(a)
    zeilen = umbrich(a.text, a.groesse, breite - 2 * RAND)
    inhalt = b"BT /Helv %g Tf 0 g %g TL %g %g Td\n" % (
        a.groesse, a.groesse * ZEILE, RAND, hoehe - RAND - a.groesse * 0.95)
    for zeile in zeilen:
        roh = zeile.encode("cp1252").replace(b"\\", b"\\\\")
        inhalt += b"(" + roh.replace(b"(", b"\\(").replace(b")", b"\\)") + b") Tj T*\n"
    schrift = DictionaryObject({
        NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"),
        NameObject("/BaseFont"): NameObject("/Helvetica"),
        NameObject("/Encoding"): NameObject("/WinAnsiEncoding")})
    return _aufrecht(w, a, inhalt + b"ET", breite, hoehe, DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/Helv"): w._add_object(schrift)})}))


def _rahmen(a):
    xs = [z for e in a.ecken for z in e[0::2]]
    ys = [z for e in a.ecken for z in e[1::2]]
    return min(xs), min(ys), max(xs), max(ys)


def schreibe(w, seite, anmerkungen):
    """Hängt die Anmerkungen an eine Seite des PdfWriters."""
    if not anmerkungen:
        return
    liste = ArrayObject(_verweise(seite))
    vorhandene = {str(_wert(v.get_object(), "/NM")): v.get_object() for v in liste
                  if isinstance(v.get_object(), DictionaryObject)}
    for a in anmerkungen:
        aussehen = {MARKIERUNG: _markierung, NOTIZ: _notiz, TEXT: _freitext}[a.art](w, a)
        eintrag = DictionaryObject({
            NameObject("/Type"): NameObject("/Annot"), NameObject("/Subtype"): NameObject(a.art),
            NameObject("/Rect"): _zahlen(*_rahmen(a)),
            NameObject("/P"): seite.indirect_reference,
            NameObject("/F"): NumberObject(4),  # auch drucken
            NameObject("/NM"): TextStringObject(a.kennung),
            NameObject("/M"): TextStringObject(a.zeit),
            NameObject("/Contents"): TextStringObject(a.text),
            NameObject("/AP"): DictionaryObject({NameObject("/N"): aussehen})})
        if a.art == MARKIERUNG:
            eintrag[NameObject("/QuadPoints")] = _zahlen(*(z for e in a.ecken for z in e))
        if a.art == NOTIZ:
            eintrag[NameObject("/Name")] = NameObject("/Comment")
        if a.art == TEXT:
            eintrag[NameObject("/DA")] = TextStringObject(f"/Helv {a.groesse:g} Tf 0 g")
            eintrag[NameObject("/BS")] = DictionaryObject({NameObject("/W"): NumberObject(0)})
        else:
            eintrag[NameObject("/C")] = _zahlen(*GELB)
        if a.kennung in vorhandene:  # dasselbe Objekt, damit Antworten daran hängen bleiben
            vorhandene[a.kennung].update(eintrag)
            for veraltet in ("/RC", "/DS"):
                vorhandene[a.kennung].pop(veraltet, None)
        else:
            liste.append(w._add_object(eintrag))
    seite[NameObject("/Annots")] = liste


# --- Vorhandene lesen und entfernen ------------------------------------------------------


def _verweise(seite):
    liste = seite.get("/Annots")
    liste = liste.get_object() if liste is not None else None
    return list(list.__iter__(liste)) if isinstance(liste, ArrayObject) else []


def _wert(woerterbuch, schluessel):
    wert = woerterbuch.get(schluessel)
    wert = wert.get_object() if wert is not None else None
    return None if isinstance(wert, NullObject) else wert


def lies(seite):
    """Die löschbaren Anmerkungen einer Seite der geöffneten Datei."""
    gefunden = []
    alle = _verweise(seite)
    bezuege = [_nummer(v, "/IRT") for v in alle]
    for nr, verweis in enumerate(alle):
        try:
            a = verweis.get_object()
            art = str(_wert(a, "/Subtype"))
            if art not in LOESCHBAR or int(_wert(a, "/F") or 0) & VERSTECKT_ODER_GESPERRT:
                continue
            punkte = [float(z) for z in _wert(a, "/QuadPoints") or []]
            if punkte and len(punkte) % 8 == 0:
                ecken = tuple(tuple(punkte[i:i + 8]) for i in range(0, len(punkte), 8))
            else:
                x0, y0, x1, y1 = (float(z) for z in _wert(a, "/Rect"))
                ecken = ((x0, y1, x1, y1, x0, y0, x1, y0),)
            eigen = str(_wert(a, "/NM") or "").startswith(HERKUNFT)
            if eigen and art in (NOTIZ, TEXT):
                ecken = (_gedrehte_ecken(a, ecken[0]),)
            gefunden.append(Vorhanden(nr, art, ecken, str(_wert(a, "/Contents") or ""),
                                      _schriftgroesse(a), eigen,
                                      bezuege.count(getattr(verweis, "idnum", -1))))
        except (TypeError, ValueError, AttributeError, KeyError):
            continue  # fehlerhafte Anmerkung: anzeigen ja, bearbeiten nein
    return gefunden


def _gedrehte_ecken(a, e):
    """Ordnet die Ecken so, wie die Anmerkung bei ihrer Entstehung stand."""
    matrix = [round(float(z)) for z in _wert(_wert(_wert(a, "/AP"), "/N"), "/Matrix") or [1, 0]]
    ol, o_r, ul, ur = e[0:2], e[2:4], e[4:6], e[6:8]
    return {(1, 0): (*ol, *o_r, *ul, *ur), (0, 1): (*ul, *ol, *ur, *o_r),
            (-1, 0): (*ur, *ul, *o_r, *ol), (0, -1): (*o_r, *ur, *ol, *ul)}[tuple(matrix[:2])]


def _schriftgroesse(a):
    teile = str(_wert(a, "/DA") or "").split()
    try:
        return float(teile[teile.index("Tf") - 1])
    except (ValueError, IndexError):
        return 12


def _nummer(eintrag, schluessel):
    """Objektnummer, auf die ein Eintrag verweist."""
    eintrag = eintrag.get_object()
    roh = eintrag.get(schluessel) if isinstance(eintrag, DictionaryObject) else None
    return getattr(roh, "idnum", None)


def benenne(seite, neue_fassungen):
    """Merkt an der alten Anmerkung vor, welche neue sie ersetzt; siehe „schreibe“."""
    alle = _verweise(seite)
    for a in neue_fassungen:
        if 0 <= a.statt < len(alle):
            alle[a.statt].get_object()[NameObject("/NM")] = TextStringObject(a.kennung)


def entferne(seite, nummern):
    """Nimmt Anmerkungen samt Sprechblase und Antworten von der Seite. Gibt die Verweise
    auf das Entfernte zurück."""
    alle = _verweise(seite)
    weg = {n for n in nummern if n < len(alle)}

    wuchs = True
    while wuchs:
        nummern_weg = {getattr(alle[n], "idnum", None) for n in weg} - {None}
        blasen = {_nummer(alle[n], "/Popup") for n in weg} - {None}
        dazu = {n for n, e in enumerate(alle) if n not in weg and (
            _nummer(e, "/IRT") in nummern_weg or _nummer(e, "/Parent") in nummern_weg
            or getattr(e, "idnum", None) in blasen)}
        wuchs = bool(dazu)
        weg |= dazu
    seite[NameObject("/Annots")] = ArrayObject(e for n, e in enumerate(alle) if n not in weg)
    return [alle[n] for n in weg if hasattr(alle[n], "idnum")]
