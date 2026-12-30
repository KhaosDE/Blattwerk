import hashlib
import io
import json
import os
import sys
import threading
import time
import zipfile
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from PySide6.QtCore import QLockFile, Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QPushButton

from blattwerk import __version__, update
from blattwerk.fenster import UpdateAnzeige


@pytest.fixture
def server():
    antworten = {}

    class Anfrage(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/haengt":
                time.sleep(3)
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
    assert geprueft == [(neu, neu.parent, "9.0.0")]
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
def vorbereitet(installation, monkeypatch):
    monkeypatch.setattr(update, "_probestart", lambda *a: None)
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


def test_neue_fassung_startet_nach_dem_austausch_nicht(vorbereitet, tmp_path, monkeypatch):
    def scheitert(*_):
        raise update.UpdateFehler("startet nicht")
    monkeypatch.setattr(update, "_probestart", scheitert)
    with pytest.raises(update.UpdateFehler, match="startet nicht"):
        update.spiele_ein(vorbereitet, tmp_path / "sperre")
    assert stand(vorbereitet) == ("alt", "alt", "bleibt")


def test_kurz_gesperrte_dateien_auch_beim_zurueckrollen(vorbereitet, tmp_path, monkeypatch):
    echt, versuche = update.os.rename, {}

    def rename(von, nach):
        n = versuche[von] = versuche.get(von, 0) + 1
        neue_exe = von == vorbereitet / "_update" / "bereit" / update.PROGRAMM
        zurueck = nach.parent.name == "bereit"
        if neue_exe or (zurueck and n < 3):
            raise PermissionError("gesperrt")
        echt(von, nach)

    monkeypatch.setattr(update.os, "rename", rename)
    with pytest.raises(update.UpdateFehler, match="bleibt erhalten"):
        update.spiele_ein(vorbereitet, tmp_path / "sperre", frist=3)
    assert stand(vorbereitet) == ("alt", "alt", "bleibt")


def test_zurueckrollen_unmoeglich_nennt_ort_und_behaelt_alte_dateien(vorbereitet, tmp_path,
                                                                    monkeypatch):
    echt = update.os.rename

    def rename(von, nach):
        if "bereit" in (von.parent.name, nach.parent.name) and von.name == update.PROGRAMM or (
                von.parent.name == "alt"):
            raise PermissionError("gesperrt")
        echt(von, nach)

    monkeypatch.setattr(update.os, "rename", rename)
    with pytest.raises(update.UpdateFehler, match="von Hand"):
        update.spiele_ein(vorbereitet, tmp_path / "sperre", frist=1)
    update.raeume_auf(vorbereitet)
    assert (vorbereitet / "_update" / "alt" / update.PROGRAMM).read_text() == "alt"


def test_waehrend_des_einspielens_wird_nicht_aufgeraeumt(vorbereitet, monkeypatch):
    monkeypatch.setattr(update, "starte", lambda *a: None)
    update.uebergib(vorbereitet, [])
    update.raeume_auf(vorbereitet)
    assert (vorbereitet / "_update" / "neu" / update.PROGRAMM).exists()
    with pytest.raises(update.UpdateFehler, match="gerade eingespielt"):
        update.bereite_vor(None, vorbereitet, None)
    merkdatei = vorbereitet / "_update" / update.MERKDATEI
    vorhin = time.time() - update.MERKFRIST - 1
    os.utime(merkdatei, (vorhin, vorhin))
    update.raeume_auf(vorbereitet)
    assert not (vorbereitet / "_update").exists()


def test_haengender_probestart_wird_beendet(tmp_path, monkeypatch):
    prozesse = []

    def starte(*_):
        p = update.subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
        warten = p.wait
        p.wait = lambda frist=None: warten(0.3 if frist else None)
        prozesse.append(p)
        return p

    monkeypatch.setattr(update, "starte", starte)
    with pytest.raises(update.UpdateFehler, match="startet auf diesem PC nicht"):
        update._probestart(tmp_path, tmp_path, "9.0.0")
    assert prozesse[0].poll() is not None


@pytest.mark.parametrize("weg", ["knopf", "esc"])
def test_haengende_suche_laesst_sich_sofort_abbrechen(server, fenster, weg):
    anzeige = UpdateAnzeige(fenster)
    anzeige.show()
    QTimer.singleShot(200, lambda: (
        QTest.keyClick(anzeige, Qt.Key.Key_Escape) if weg == "esc"
        else anzeige.findChild(QPushButton).click()))
    beginn = time.monotonic()
    with pytest.raises(update.Abgebrochen):
        update.suche(server.adresse + "haengt", abbrechen=anzeige.canceled)
    assert time.monotonic() - beginn < 2
    anzeige.deleteLater()


def test_entpacken_laesst_sich_nicht_wegklicken(fenster):
    anzeige = UpdateAnzeige(fenster)
    anzeige.show()
    anzeige.sperre()
    QTest.keyClick(anzeige, Qt.Key.Key_Escape)
    anzeige.close()
    QApplication.processEvents()
    assert anzeige.isVisible() and not anzeige.wasCanceled()
    anzeige.gesperrt = False
    anzeige.close()
    assert not anzeige.isVisible()
    anzeige.deleteLater()


def test_ablauf_im_fenster(fenster, text_pdf, installation, monkeypatch):
    gesagt, uebergeben = [], []
    fenster.informiere = gesagt.append
    fenster.suche_update()
    assert "nur für die gebaute" in gesagt.pop()

    monkeypatch.setattr(update, "programmordner", lambda: installation)
    monkeypatch.setattr(update, "suche", lambda **_: None)
    fenster.suche_update()
    assert "ist aktuell" in gesagt.pop()

    def laden(_fassung, _ordner, melde, _abbrechen):
        assert melde(1, 2) and melde(0, 0)
        fenster.suche_update()  # zweiter Aufruf währenddessen: ohne Wirkung
        fenster.oeffne_spaeter(["spaeter.pdf"])

    neu = update.Fassung("9.0.0", "", "", 50_000_000)
    monkeypatch.setattr(update, "suche", lambda **_: neu)
    monkeypatch.setattr(update, "bereite_vor", laden)
    monkeypatch.setattr(update, "uebergib", lambda o, d: uebergeben.append((o, d)))
    fenster.oeffne(text_pdf)
    fenster.frage_update = lambda f: False
    fenster.suche_update()
    assert uebergeben == [] and fenster.isVisible()
    fenster.frage_update = lambda f: True
    fenster.suche_update()
    assert uebergeben == [(installation, [text_pdf, "spaeter.pdf"])]
    assert not fenster.isVisible()
