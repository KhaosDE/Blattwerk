# Stand

Version 0.4.0, 30.12.2026.

## Was läuft

Schritt 1 „PDFs lesen“, Schritt 2 „Seiten ordnen“ und Schritt 3 „Markieren und Notizen“ sind gebaut: Text markieren, Notizen und freien Text setzen, bearbeiten und löschen; Seiten drehen, löschen, verschieben, PDFs einfügen und trennen, rückgängig machen, sicheres Speichern mit Sicherungskopie. Bedienung und Einrichtung: `README.md`.

Auf Tobis PC bestätigt (30.12.2026): Das Programm startet.

Update-Funktion: Hilfe → Nach Update suchen. 0.2.0 ist die erste veröffentlichte Fassung; das erste echte Update ist 0.3.0.

## Ungeprüft (nur auf Tobis PC möglich)

- Doppelklick auf eine PDF, auch bei schon laufendem Blattwerk (Fenster kommt nach vorn)
- Druck auf Papier
- Seiten mit der Maus in der Vorschau verschieben
- Speichern in einem Ordner, den der überwachte Ordnerzugriff schützt
- Gespeicherte Dateien in Microsoft Edge: Reihenfolge und Drehung, Markierungen, Notizen und freier Text
- Ein echtes Update von GitHub (geprüft sind Laden, Prüfsumme und Austausch einzeln, der Austausch auch unter Windows auf GitHub)
- Startzeit (Ziel unter 2 Sekunden), ablesbar unter Hilfe → Über Blattwerk

## Offen

- Ist nur eine einzelne Seite einer PDF kaputt, meldet Blattwerk die ganze Datei als beschädigt, weil Qt PDF sie so einstuft. Die übrigen Seiten ließen sich nur über eine reparierte Kopie im Speicher zeigen.
- `CLAUDE.md` enthält noch nicht den Abschnitt „Arbeitsweise“ des Standards KhaosDE, und `.claude/` mit der Notiz-Prüfung fehlt.

## Nächster Schritt

Schritt 4 aus `IDEEN.md`, sobald Schritt 3 in `main` ist. Dafür das Repository `KhaosDE/Unterschrift` zur Sitzung hinzufügen.
