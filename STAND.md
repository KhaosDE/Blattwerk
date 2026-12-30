# Stand

Version 0.2.0, 30.12.2026.

## Was läuft

Schritt 1 „PDFs lesen“ ist gebaut: Reiter, Blättern, Zoom, Suche, Seitenvorschau, Drucken, zuletzt geöffnete Dateien, Kennwortabfrage, Meldungen bei beschädigten Dateien, Windows-Fassung über GitHub Actions. Einrichtung: `README.md`.

Auf Tobis PC bestätigt (30.12.2026): Das Programm startet.

Update-Funktion: Hilfe → Nach Update suchen. Findet erst etwas, wenn der Pull Request in `main` ist und danach eine höhere Version erscheint.

## Ungeprüft (nur auf Tobis PC möglich)

- Doppelklick auf eine PDF, auch bei schon laufendem Blattwerk (Fenster kommt nach vorn)
- Druck auf Papier
- Ein echtes Update von GitHub (geprüft sind Laden, Prüfsumme und Austausch einzeln, der Austausch auch unter Windows auf GitHub)
- Startzeit (Ziel unter 2 Sekunden), ablesbar unter Hilfe → Über Blattwerk

## Offen

- Ist nur eine einzelne Seite einer PDF kaputt, meldet Blattwerk die ganze Datei als beschädigt, weil Qt PDF sie so einstuft. Die übrigen Seiten ließen sich nur über eine reparierte Kopie im Speicher zeigen.
- `CLAUDE.md` enthält noch nicht den Abschnitt „Arbeitsweise“ des Standards KhaosDE, und `.claude/` mit der Notiz-Prüfung fehlt.

## Nächster Schritt

Schritt 2 aus `IDEEN.md`, sobald Schritt 1 in `main` ist.
