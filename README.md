# Blattwerk

PDF-Programm für Windows 11. Kein Konto, keine Internetverbindung. Version 0.1.0 liest und druckt PDFs; ändern kann sie noch nichts.

## Einrichtung auf Windows 11

1. Auf GitHub im Repository **Actions** → **Windows-Fassung** öffnen und den obersten Lauf mit grünem Haken anklicken.
2. Unten auf der Seite unter **Artifacts** auf **Blattwerk-Windows** klicken. Es wird eine ZIP-Datei geladen. Dafür musst du bei GitHub angemeldet sein; GitHub löscht den Download nach einiger Zeit (voreingestellt 90 Tage).
3. Rechtsklick auf die ZIP-Datei → **Eigenschaften**. Steht unten **Zulassen**, Haken setzen und mit **OK** bestätigen.
4. Im Explorer in die Adresszeile `%LOCALAPPDATA%\Programs` eingeben. Dort einen Ordner `Blattwerk` anlegen und den **ganzen** Inhalt der ZIP-Datei hineinkopieren. `Blattwerk.exe` läuft nur zusammen mit dem Ordner `_internal`.
5. `Blattwerk.exe` doppelklicken.

Neue Fassung: Blattwerk schließen, Inhalt des Ordners löschen, neuen Inhalt hineinkopieren. Einstellungen bleiben erhalten, sie liegen in `%LOCALAPPDATA%\Blattwerk`.

### Wenn Windows den Start verhindert

Blattwerk ist nicht signiert.

- **„Der Computer wurde durch Windows geschützt“** (SmartScreen): **Weitere Informationen** → **Trotzdem ausführen**.
- **Smart App Control** blockiert ohne diese Auswahl und kennt keine Ausnahme für einzelne Programme. Bitte nicht abschalten, sondern die Meldung notieren; dann braucht Blattwerk eine Signatur.

## Als Standard-App für PDF wählen

1. Rechtsklick auf eine beliebige PDF-Datei → **Öffnen mit** → **Andere App auswählen**.
2. Steht Blattwerk nicht in der Liste: nach unten blättern, **App auf dem PC auswählen** und `%LOCALAPPDATA%\Programs\Blattwerk\Blattwerk.exe` angeben.
3. Blattwerk markieren und **Immer** wählen.

Die Beschriftungen können je nach Windows-Version leicht abweichen.

## Tasten

| Taste | Wirkung |
|---|---|
| Strg+O, Strg+P, Strg+W | Öffnen, Drucken, Reiter schließen |
| Strg+F, dann Eingabe | Suchen |
| F3, Umschalt+F3 | Nächster, voriger Treffer |
| Strg+Bild ab, Strg+Bild auf | Nächste, vorige Seite |
| Strg+Mausrad, Strg++, Strg+- | Zoom |
| Strg+0, Strg+1, Strg+2 | Ganze Seite, 100 %, Seitenbreite |
| F4 | Seitenvorschau ein/aus |

## Entwicklung

Prüfen und Bauen: siehe `CLAUDE.md` und `.github/workflows/windows.yml`.
