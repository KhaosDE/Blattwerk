import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from PySide6.QtGui import QIcon

from blattwerk.app import SYMBOL
from blattwerk.instanz import Instanz

WURZEL = Path(__file__).parent.parent


@pytest.fixture
def umgebung(tmp_path):
    ordner = tmp_path / "daten"
    return {**os.environ, "BLATTWERK_DATEN": str(ordner), "PYTHONPATH": str(WURZEL)}, ordner


def programm(umgebung, *argumente):
    return subprocess.Popen([sys.executable, "-m", "blattwerk", *map(str, argumente)],
                            env=umgebung[0], cwd=WURZEL)


def test_zweiter_start_reicht_dateien_weiter(umgebung, text_pdf, warte):
    ordner = umgebung[1]
    ordner.mkdir()
    erste = Instanz(ordner)
    empfangen = []
    erste.dateien.connect(empfangen.append)
    assert erste.werde_erste()
    starts = [programm(umgebung, text_pdf) for _ in range(3)]
    try:
        warte(lambda: all(p.poll() is not None for p in starts), 30)
    finally:
        for p in starts:
            p.kill()
    assert [p.returncode for p in starts] == [0, 0, 0]
    warte(lambda: len(empfangen) == 3)
    assert empfangen == [[str(text_pdf)]] * 3


def test_programm_startet_und_misst_die_startzeit(umgebung, text_pdf, tmp_path):
    ergebnis = tmp_path / "zeit.json"
    p = programm(umgebung, "--startzeit", ergebnis, text_pdf)
    try:
        assert p.wait(30) == 0
    finally:
        p.kill()
    assert 0 < json.loads(ergebnis.read_text())["sekunden"] < 30


def test_symbol_enthaelt_alle_groessen():
    groessen = {g.width() for g in QIcon(str(SYMBOL)).availableSizes()}
    assert {16, 32, 48, 256} <= groessen
