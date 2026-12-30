# Entscheidungen

## Zweck (Tobi, 30.12.2026)

Blattwerk ist ein eigenes PDF-Programm für Windows 11. Es ersetzt ein gekauftes Programm, das ständig eine Anmeldung verlangt und PDFs nicht zuverlässig öffnet. Ein weiteres Programm wird nicht gekauft.

## Feste Regeln (Vorschlag aus dem Planungs-Chat, 30.12.2026)

1. Kein Konto, keine Internetverbindung, keine Datenübertragung durch das Programm. Einzige Ausnahme (Tobi, 30.12.2026): die Update-Funktion, und nur auf Klick.
2. Das Original geht nie verloren: Sicherungskopie anlegen, in eine Zwischendatei schreiben, diese prüfen, erst dann ersetzen.
3. In PDFs enthaltene Skripte und eingebettete Programme werden nie ausgeführt. Weblinks öffnen erst nach Rückfrage im Standardbrowser.
4. Digital signierte PDFs: vor dem Ändern warnen, weil die Signatur ungültig wird.
5. Im Repository nur erzeugte Testdateien, nie echte Dokumente, Namen oder Unterschriften.
6. PDF-Bausteine aktuell halten, weil PDFs aus fremden Quellen Schadcode enthalten können.

## Technik (Vorschlag aus dem Planungs-Chat, 30.12.2026)

- Python mit PySide6. Anzeige über Qt PDF (nutzt PDFium), Ändern der Dateien über pypdf.
- Auslieferung als Programmordner, weil eine Einzeldatei sich bei jedem Start entpackt und langsamer startet.
- Gebaut wird die Windows-Fassung über GitHub Actions, weil Cloud-Sitzungen unter Linux laufen.

### Beim Bau von Schritt 1 festgelegt (30.12.2026)

- Eigene Seitenansicht statt der fertigen Qt-Komponente `QPdfView`: Diese zeigt keine Stempel und Anmerkungen.
- Qt PDF zeichnet Formularfelder nicht. Blattwerk erzeugt deshalb nur im Arbeitsspeicher eine Kopie, in der die Felder als Stempel gelten (pypdf). Die Datei auf der Platte bleibt unberührt. Schritt 4 muss mit den echten Feldern der Datei arbeiten, nicht mit dieser Kopie. Felder ohne gespeichertes Aussehen (`/AP`) bleiben unsichtbar.
- PDFs werden ganz in den Speicher gelesen, damit Windows die Datei nicht sperrt, solange sie angezeigt wird.
- Suche fragt Qt seitenweise ab, weil `QPdfSearchModel` von selbst nur etwa zehn Seiten je Sekunde schafft.
- Weblinks: nur `http`, `https` und `mailto`, nach Rückfrage. Andere Ziele (Dateien, Programme) werden nie geöffnet.
- Druck: Originalgröße, zu große Seiten auf den bedruckbaren Bereich verkleinert, Querseiten gedreht.
- Symbol: Seite mit Blatt und Band „PDF“, gezeichnet von `tools/symbol_erzeugen.py`. Unter 40 Bildpunkten ohne Schrift, weil sie dort unlesbar wäre.
- Pakete `PySide6_Essentials` und `PySide6_Pdf` statt `PySide6`: spart den mitgelieferten Browser. Versionen sind festgeschrieben.

### Update-Funktion (Tobi, 30.12.2026)

- Update übers Internet statt aus einer von Hand geladenen ZIP. Das Repository ist dafür öffentlich, so braucht Blattwerk keinen Zugangsschlüssel. Keine selbsttätige Suche beim Start.
- Quelle sind die GitHub-Releases dieses Repositorys. Der Workflow veröffentlicht nach dem Zusammenführen nach `main`, wenn `__version__` neu ist.
- Vor dem Austausch: Prüfsumme von GitHub vergleichen und die neue Fassung zur Probe starten. Blockiert Windows sie, bleibt die alte unverändert. Die Prüfsumme erkennt Übertragungsfehler; wer das GitHub-Konto übernimmt, könnte trotzdem ein falsches Update veröffentlichen. Dagegen hülfe nur eine Signatur.
- Den Austausch macht die neue Fassung aus `_update/neu`, weil Windows laufende Programmdateien nicht ersetzen lässt. Ersetzt werden nur `Blattwerk.exe` und `_internal`. Nach dem Austausch startet sie noch einmal zur Probe; scheitert das, kommt die alte zurück.

### Beim Bau von Schritt 2 festgelegt (30.12.2026)

- Änderungen sind eine Liste von Seiten im Arbeitsspeicher; erst beim Speichern entsteht daraus mit pypdf eine neue Datei. Rückgängig geht deshalb auch nach dem Speichern, solange der Reiter offen ist.
- Sicherungskopie „Name (Sicherung Datum Uhrzeit).pdf“ im selben Ordner, einmal je geöffneter Datei: beim ersten Speichern, weil nur da das Original ersetzt wird. Blattwerk löscht Sicherungen nie.
- Hat ein anderes Programm die Datei inzwischen geändert, überschreibt Blattwerk sie nicht.
- Inhalte gelöschter Seiten (Text, Formularwerte, Lesezeichen, Textbeschreibungen) stehen nicht mehr in der gespeicherten Datei. In der Sicherungskopie stehen sie weiter.
- Kennwortschutz bleibt beim Speichern erhalten. Wurde die Datei mit dem Besitzerkennwort geöffnet, ist das andere Kennwort unbekannt und gilt danach nicht mehr; Blattwerk warnt vorher. Hat der Ersteller Änderungen ausgeschlossen, ändert Blattwerk die Datei nicht.
- Beim Einfügen bekommen gleichnamige Formularfelder eine Nummer, und Links der eingefügten Datei zeigen direkt auf ihre Seite statt auf einen Namen. Sonst würden Felder verschmelzen und Links ins falsche Dokument führen.
- Beim Löschen von Seiten fällt die Vorlesestruktur (Tags für Vorleseprogramme) der ganzen Datei weg, weil sie Texte gelöschter Seiten enthält. Beim Umordnen entfallen eigene Seitennummern (`/PageLabels`).

### Beim Bau von Schritt 3 festgelegt (30.12.2026)

- pypdf reicht für Markierung, Notiz und freien Text. Geprüft in allen Drehungen und auf beschnittenen Seiten, gezeichnet von Qt PDF und zur Gegenprobe von Poppler.
- Jede Anmerkung bringt ihr Aussehen mit (`/AP`), weil Qt PDF sie sonst nicht zeigt und andere Programme sie unterschiedlich zeichnen.
- Anmerkungen stehen in der Seitenliste von Schritt 2. Rückgängig, Speichern und Sicherungskopie gelten damit ohne eigenen Weg.
- Kein Verfassername in den Anmerkungen; gespeichert werden nur Text, Zeitpunkt und eine zufällige Kennung.
- Freier Text nutzt die eingebaute Schrift Helvetica mit westeuropäischen Zeichen. Andere Zeichen (Emojis, polnische oder griechische Buchstaben) meldet Blattwerk; in Notizen gehen sie.
- Kommentare anderer Programme lassen sich löschen, samt Sprechblase und Antworten (nach Rückfrage), aber nicht bearbeiten. Beim Bearbeiten eigener Notizen bleiben Antworten anderer erhalten. Gesperrte bleiben. Links, Formularfelder und Anhänge gelten nicht als Kommentare.
- Eine Markierung reicht nur über eine Seite. Auf Scans ohne Text geht sie erst nach der Texterkennung (Schritt 5).

## Bekannte Hürden auf dem Ziel-PC

- Smart App Control kann nicht signierte Programme blockieren; Zustand auf dem PC noch nicht abgelesen. Nicht zum Abschalten raten.
- Der überwachte Ordnerzugriff kann das Speichern in geschützten Ordnern verhindern. Lösung ist eine Ausnahme nur für Blattwerk.

## Nicht vorgesehen

- Vorhandenen Text ändern wie in Word: PDF speichert meist nur Zeichen an festen Positionen, keine Absätze.
