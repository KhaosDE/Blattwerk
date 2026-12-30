import os

import pytest

from blattwerk import speichern
from blattwerk.speichern import SpeicherFehler, freier_name, speichere, stand


@pytest.fixture
def original(tmp_path):
    pfad = tmp_path / "Brief.pdf"
    pfad.write_bytes(b"original")
    return pfad


def inhalt(ordner):
    return {p.name: p.read_bytes() for p in ordner.iterdir()}


def test_original_wird_gesichert(original, tmp_path):
    gesehen = []
    sicherung = speichere(original, b"neu", lambda p: gesehen.append(p.read_bytes()),
                          erwartet=stand(original))
    assert gesehen == [b"neu"]
    assert original.read_bytes() == b"neu"
    assert sicherung.read_bytes() == b"original" and "Sicherung" in sicherung.name
    assert len(inhalt(tmp_path)) == 2


def scheitert(*_, **__):
    raise PermissionError(13, "Zugriff verweigert")


@pytest.mark.parametrize("stelle", ["open", "fsync", "copy2", "replace", "pruefe"])
def test_abgebrochenes_speichern_laesst_alles_beim_alten(original, tmp_path, monkeypatch, stelle):
    vorher, zeiten = inhalt(tmp_path), stand(original)
    pruefe = scheitert if stelle == "pruefe" else lambda p: None
    if stelle == "open":
        monkeypatch.setattr(speichern, "open", scheitert, raising=False)
    elif stelle == "copy2":
        monkeypatch.setattr(speichern.shutil, "copy2", scheitert)
    elif stelle != "pruefe":
        monkeypatch.setattr(speichern.os, stelle, scheitert)
    with pytest.raises(SpeicherFehler, match="Das Original ist unverändert") as fehler:
        speichere(original, b"neu", pruefe)
    assert "überwachte Ordnerzugriff" in str(fehler.value)
    assert stand(original) == zeiten
    rest = {n: d for n, d in inhalt(tmp_path).items() if "Sicherung" not in n}
    assert rest == vorher


def test_harter_abbruch_beim_schreiben(original, monkeypatch):
    """Selbst wenn das Programm mittendrin stirbt, ist das Original unberührt."""
    def stirbt(_):
        raise SystemExit
    monkeypatch.setattr(speichern.os, "fsync", stirbt)
    with pytest.raises(SystemExit):
        speichere(original, b"neu", lambda p: None)
    assert original.read_bytes() == b"original"


def test_fremde_aenderung_wird_nicht_ueberschrieben(original):
    alt = stand(original)
    original.write_bytes(b"von anderem Programm")
    with pytest.raises(SpeicherFehler, match="anderen Programm"):
        speichere(original, b"neu", lambda p: None, erwartet=alt)
    assert original.read_bytes() == b"von anderem Programm"


@pytest.mark.skipif(os.name != "nt", reason="Dateisperren gibt es so nur unter Windows")
def test_in_windows_geoeffnete_datei(original):
    with open(original, "rb"):
        with pytest.raises(SpeicherFehler, match="anderen Programm geöffnet"):
            speichere(original, b"neu", lambda p: None)
    assert original.read_bytes() == b"original"


def test_ordner_fehlt(tmp_path):
    with pytest.raises(SpeicherFehler, match="nicht erreichbar"):
        speichere(tmp_path / "weg" / "a.pdf", b"x", lambda p: None)


def test_freier_name(original):
    assert freier_name(original).name == "Brief (2).pdf"
