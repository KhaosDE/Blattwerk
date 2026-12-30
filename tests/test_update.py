import hashlib
import io
import json
import threading
import zipfile
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from PySide6.QtCore import QLockFile

from blattwerk import __version__, update


@pytest.fixture
def server():
    antworten = {}

    class Anfrage(BaseHTTPRequestHandler):
        def do_GET(self):
            status, inhalt = antworten.get(self.path, (404, b""))
            self.send_response(status)
            self.send_header("Content-Length", str(len(inhalt)))
            self.end_headers()
            self.wfile.write(inhalt)

        def log_message(self, *_):
            pass

    s = HTTPServer(("127.0.0.1", 0), Anfrage)
    s.antworten = antworten
    s.adresse = f"http://127.0.0.1:{s.server_port}/"
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield s
    s.shutdown()
    s.server_close()


def paket(inhalt=b"neu"):
    daten = io.BytesIO()
    with zipfile.ZipFile(daten, "w") as z:
        z.writestr(update.PROGRAMM, inhalt)
        z.writestr("_internal/teil.txt", inhalt)
    return daten.getvalue()


def veroeffentliche(server, version="9.0.0", zip_daten=None, **aenderung):
    zip_daten = zip_daten or paket()
    server.antworten["/p/x.zip"] = (200, zip_daten)
    eintrag = {"name": update.PAKET, "size": len(zip_daten),
               "digest": "sha256:" + hashlib.sha256(zip_daten).hexdigest(),
               "browser_download_url": server.adresse + "p/x.zip", **aenderung}
    server.antworten["/latest"] = (200, json.dumps(
        {"tag_name": "v" + version, "assets": [eintrag]}).encode())


def suche(server):
    return update.suche(server.adresse + "latest", server.adresse + "p/")


@pytest.fixture
def installation(tmp_path):
    ordner = tmp_path / "Programm"
    (ordner / "_internal").mkdir(parents=True)
    (ordner / update.PROGRAMM).write_text("alt")
    (ordner / "_internal" / "teil.txt").write_text("alt")
    (ordner / "eigene.txt").write_text("bleibt")
    return ordner


def stand(ordner):
    return ((ordner / update.PROGRAMM).read_text(),
            (ordner / "_internal" / "teil.txt").read_text(), (ordner / "eigene.txt").read_text())


def test_versionen():
    assert update.als_zahlen("v0.10.0") > update.als_zahlen("0.9.3")
    with pytest.raises(update.UpdateFehler):
        update.als_zahlen("neueste")


def test_suche(server):
    with pytest.raises(update.UpdateFehler, match="noch keine Fassung"):
        suche(server)
    veroeffentliche(server, __version__)
    assert suche(server) is None
    veroeffentliche(server, "0.0.1")
    assert suche(server) is None
    veroeffentliche(server, "9.0.0")
    assert suche(server).version == "9.0.0"


@pytest.mark.parametrize("aenderung", [
    {"digest": None}, {"digest": "md5:123"}, {"name": "anderes.zip"},
    {"browser_download_url": "https://example.org/x.zip"}])
def test_suche_lehnt_unvollstaendige_oder_fremde_pakete_ab(server, aenderung):
    veroeffentliche(server, **aenderung)
    with pytest.raises(update.UpdateFehler, match="unvollständig"):
        suche(server)


def test_ohne_verbindung():
    with pytest.raises(update.UpdateFehler, match="Keine Verbindung"):
        update.hole("http://127.0.0.1:1/")


def test_vorbereiten_aendert_die_installation_nicht(server, installation, monkeypatch):
    geprueft = []
    monkeypatch.setattr(update, "_probestart", lambda *a: geprueft.append(a))
    veroeffentliche(server)
    update.bereite_vor(suche(server), installation, lambda da, alle: True)
    neu = installation / "_update" / "neu"
    assert geprueft == [(neu, "9.0.0")]
    assert (neu / update.PROGRAMM).read_text() == "neu"
    assert stand(installation) == ("alt", "alt", "bleibt")


def test_falsche_pruefsumme(server, installation):
    veroeffentliche(server)
    fassung = suche(server)
    fassung.pruefsumme = "0" * 64
    with pytest.raises(update.UpdateFehler, match="Prüfsumme"):
        update.bereite_vor(fassung, installation, lambda da, alle: True)
    assert not (installation / "_update").exists()


def test_neue_fassung_startet_nicht(server, installation):
    """Das Paket enthält kein echtes Programm, wie bei einer Sperre durch Windows."""
    veroeffentliche(server)
    with pytest.raises(update.UpdateFehler, match="startet auf diesem PC nicht"):
        update.bereite_vor(suche(server), installation, lambda da, alle: True)
    assert not (installation / "_update").exists()
    assert stand(installation) == ("alt", "alt", "bleibt")


def test_laden_abbrechen(server, installation):
    veroeffentliche(server, zip_daten=paket(b"x" * 3_000_000))
    with pytest.raises(update.Abgebrochen):
        update.bereite_vor(suche(server), installation, lambda da, alle: False)
    assert not (installation / "_update").exists()


@pytest.fixture
def vorbereitet(installation):
    with zipfile.ZipFile(io.BytesIO(paket())) as z:
        z.extractall(installation / "_update" / "neu")
    return installation


def test_einspielen(vorbereitet, tmp_path):
    update.spiele_ein(vorbereitet, tmp_path / "sperre")
    assert stand(vorbereitet) == ("neu", "neu", "bleibt")
    update.raeume_auf(vorbereitet)
    assert not (vorbereitet / "_update").exists()


@pytest.mark.parametrize("stelle", [1, 2, 3, 4])
def test_fehler_beim_einspielen_stellt_die_alte_fassung_her(vorbereitet, tmp_path, monkeypatch,
                                                            stelle):
    echt, zaehler = update.os.rename, []

    def rename(von, nach):
        zaehler.append(von)
        if len(zaehler) == stelle:
            raise OSError("Platte voll")
        echt(von, nach)

    monkeypatch.setattr(update.os, "rename", rename)
    with pytest.raises(update.UpdateFehler, match="bleibt erhalten"):
        update.spiele_ein(vorbereitet, tmp_path / "sperre")
    assert stand(vorbereitet) == ("alt", "alt", "bleibt")


def test_einspielen_wartet_auf_laufendes_programm(vorbereitet, tmp_path):
    sperre = QLockFile(str(tmp_path / "sperre"))
    assert sperre.tryLock(0)
    with pytest.raises(update.UpdateFehler, match="läuft noch"):
        update.spiele_ein(vorbereitet, tmp_path / "sperre", frist=1)
    assert stand(vorbereitet) == ("alt", "alt", "bleibt")


def test_ablauf_im_fenster(fenster, text_pdf, installation, monkeypatch):
    gesagt, uebergeben = [], []
    fenster.informiere = gesagt.append
    fenster.suche_update()
    assert "nur für die gebaute" in gesagt.pop()

    monkeypatch.setattr(update, "programmordner", lambda: installation)
    monkeypatch.setattr(update, "suche", lambda: None)
    fenster.suche_update()
    assert "ist aktuell" in gesagt.pop()

    neu = update.Fassung("9.0.0", "", "", 50_000_000)
    monkeypatch.setattr(update, "suche", lambda: neu)
    monkeypatch.setattr(update, "bereite_vor", lambda f, o, melde: melde(1, 2) and melde(0, 0))
    monkeypatch.setattr(update, "uebergib", lambda o, d: uebergeben.append((o, d)))
    fenster.oeffne(text_pdf)
    fenster.frage_update = lambda f: False
    fenster.suche_update()
    assert uebergeben == [] and fenster.isVisible()
    fenster.frage_update = lambda f: True
    fenster.suche_update()
    assert uebergeben == [(installation, [text_pdf])]
    assert not fenster.isVisible()
