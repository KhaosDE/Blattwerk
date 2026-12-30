# Blattwerk

PDF-Programm für Windows 11. Kein Konto; ins Internet geht es nur, wenn du nach einem Update suchst. Version 0.4.0 liest und druckt PDFs, ordnet Seiten und setzt Markierungen, Notizen und Text.

## Einrichtung auf Windows 11

1. Die [neueste Fassung](https://github.com/KhaosDE/Blattwerk/releases/latest) öffnen.
2. Unter **Assets** auf **Blattwerk-Windows.zip** klicken.
3. Rechtsklick auf die ZIP-Datei → **Eigenschaften**. Steht unten **Zulassen**, Haken setzen und mit **OK** bestätigen.
4. Einen festen Ordner für das Programm anlegen, zum Beispiel `%LOCALAPPDATA%\Programs\Blattwerk`, und den **ganzen** Inhalt der ZIP-Datei hineinkopieren. `Blattwerk.exe` läuft nur zusammen mit dem Ordner `_internal`.
5. `Blattwerk.exe` doppelklicken.

Einstellungen liegen in `%LOCALAPPDATA%\Blattwerk`.

## Seiten ordnen

Seiten in der Vorschau links markieren (mehrere mit Strg oder Umschalt, alle mit Strg+A) und mit der Maus verschieben. Drehen, Löschen, Einfügen und Trennen: Menü **Seiten** oder Rechtsklick in der Vorschau.

- **Zusammenfügen:** Seiten → PDF am Ende anfügen …
- **Trennen:** Seiten → Auswahl als neue PDF speichern … oder In mehrere PDFs trennen …

Geändert wird die Datei erst mit **Speichern**. Beim ersten Speichern legt Blattwerk daneben eine Kopie des Originals an: „Name (Sicherung Datum Uhrzeit).pdf“. Brauchst du sie nicht mehr, lösche sie selbst. Gelöschte Seiten stehen dort noch drin.

## Markieren und Notizen

- **Markieren:** in der Leiste einschalten, dann Text mit gedrückter Maustaste überstreichen. Bleibt an, bis du es ausschaltest oder Esc drückst.
- **Notiz** und **Text:** einschalten, Stelle anklicken, schreiben. Eine Notiz liest du, indem du mit der Maus darauf zeigst.
- **Ändern:** Doppelklick auf Notiz oder Text.
- **Löschen:** anklicken und Entf, oder Rechtsklick → Anmerkung löschen.

Auf einem Scan gibt es keinen Text zum Markieren; Notiz und Text gehen auch dort.

## Update

**Hilfe → Nach Update suchen …** Blattwerk fragt bei GitHub nach, lädt die neue Fassung nach Rückfrage, prüft sie, startet neu und öffnet deine Reiter wieder. Startet die neue Fassung auf deinem PC nicht, bleibt die alte.

Startet Blattwerk nach einem Stromausfall mitten im Update nicht mehr: Im Programmordner liegen die alten Dateien unter `_update\alt`; von dort `Blattwerk.exe` und `_internal` zurückkopieren.

### Wenn Windows den Start verhindert

Blattwerk ist nicht signiert.

- **„Der Computer wurde durch Windows geschützt“** (SmartScreen): **Weitere Informationen** → **Trotzdem ausführen**.
- **Smart App Control** blockiert ohne diese Auswahl und kennt keine Ausnahme für einzelne Programme. Bitte nicht abschalten, sondern die Meldung notieren; dann braucht Blattwerk eine Signatur.

## Als Standard-App für PDF wählen

1. Rechtsklick auf eine beliebige PDF-Datei → **Öffnen mit** → **Andere App auswählen**.
2. Steht Blattwerk nicht in der Liste: nach unten blättern, **App auf dem PC auswählen** und `Blattwerk.exe` in deinem Programmordner angeben.
3. Blattwerk markieren und **Immer** wählen.

Die Beschriftungen können je nach Windows-Version leicht abweichen.

## Tasten

| Taste | Wirkung |
|---|---|
| Strg+O, Strg+P, Strg+W | Öffnen, Drucken, Reiter schließen |
| Strg+S, Strg+Umschalt+S | Speichern, Speichern unter |
| Strg+Z, Strg+Y | Rückgängig, Wiederholen |
| Strg+R, Strg+Umschalt+R | Nach rechts, links drehen |
| Strg+Umschalt+Pfeil hoch, runter | Seiten verschieben |
| Strg+H, Strg+M, Strg+T | Markieren, Notiz, Text |
| Entf | In der Vorschau: Seiten löschen; auf der Seite: angeklickte Anmerkung löschen |
| Strg+F, dann Eingabe | Suchen |
| F3, Umschalt+F3 | Nächster, voriger Treffer |
| Strg+Bild ab, Strg+Bild auf | Nächste, vorige Seite |
| Strg+Mausrad, Strg++, Strg+- | Zoom |
| Strg+0, Strg+1, Strg+2 | Ganze Seite, 100 %, Seitenbreite |
| F4 | Seitenvorschau ein/aus |

## Entwicklung

Prüfen und Bauen: siehe `CLAUDE.md` und `.github/workflows/windows.yml`.
