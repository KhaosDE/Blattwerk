# Blattwerk

PDF-Programm für Windows 11 (Python, PySide6, Qt PDF, pypdf). Zweck, feste Regeln und Technik: `docs/entscheidungen.md`. Aufträge: `IDEEN.md`. Stand: `STAND.md`. Chronik: `SITZUNGEN.md`.

## Prüfen

Einmal je Sitzung einrichten:

```bash
python -m pip install -r requirements-dev.txt
```

Tests, im Projektordner:

```bash
python -m pytest -q
```

- Unter Linux laufen die Tests ohne Bildschirm. Fehlt `libEGL.so.1`: `apt-get install -y libegl1 libgl1 libxkbcommon0 libdbus-1-3 libfontconfig1`.
- Die Windows-Fassung baut und prüft der Workflow `.github/workflows/windows.yml` (Tests, Programmordner, Startzeit, ein Fenster bei mehreren Starts).
- Hier nicht prüfbar: Doppelklick, Druck auf Papier, Smart App Control und Startzeit auf dem echten PC. Immer „ungeprüft“ nennen, bis Tobi sie bestätigt.

## Projektregeln

- Gebaut wird nur, was in `IDEEN.md` auf `Status: bereit` steht, ein Schritt pro Sitzung, auf einem Zweig mit Pull Request nach `main`. Zusammenführen macht Tobi.
- Das Repository ist öffentlich. Jede Änderung am Programm bekommt eine neue `__version__` in `blattwerk/__init__.py`; nach dem Zusammenführen veröffentlicht der Workflow sie als Update.
- Die festen Regeln in `docs/entscheidungen.md` gelten immer.
- Test-PDFs werden in `tests/pdfs.py` erzeugt. Keine echten Dokumente im Repository.
