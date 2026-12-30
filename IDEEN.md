# Ideen für Blattwerk

Nur offene Ideen. Gebaut wird nur, was auf `Status: bereit` steht; neue Einfälle bekommen `Status: in Klärung`. Erledigtes wird gelöscht (Zeile in `SITZUNGEN.md`), Verworfenes steht mit Grund in `docs/entscheidungen.md`.

Am 30.12.2026 hat Tobi alle fünf Schritte freigegeben. Reihenfolge: von oben nach unten, ein Schritt pro Sitzung. Der nächste Schritt beginnt erst, wenn der vorige in `main` ist. Die festen Regeln in `docs/entscheidungen.md` gelten für jede Idee.

## Schritt 2: Seiten ordnen
Status: bereit

- PDFs zusammenfügen und trennen; Seiten drehen, löschen, verschieben; rückgängig machen.
- Sicheres Speichern nach den festen Regeln, dazu „Speichern unter“.

Fertig, wenn: Tests Seitenzahl, Reihenfolge und Drehung bestätigen und ein abgebrochenes Speichern das Original nachweislich nicht verändert. Verhindert Windows das Speichern (überwachter Ordnerzugriff), erscheint eine verständliche Meldung und die Änderungen bleiben im Programm erhalten.

## Schritt 3: Markieren und Notizen
Status: bereit

- Text markieren, Notiz anheften, freien Text auf die Seite schreiben; alles wieder löschbar.
- Zuerst an Testdateien prüfen, ob pypdf dafür reicht. Reicht es nicht: anhalten und Alternativen mit Lizenz nennen.

Fertig, wenn: Tests die Anmerkungen in der gespeicherten Datei finden. Ob Microsoft Edge sie richtig zeigt, prüft Tobi.

## Schritt 4: Formulare und Unterschriftsbild
Status: bereit

- Formularfelder ausfüllen (Text, Kästchen, Auswahl). Unterschrift als Bild einsetzen, verschieben, Größe ändern.
- Hinweis im Programm: Das Bild hat keinen Beweiswert.
- Vorher prüfen, was sich aus `KhaosDE/Unterschrift` übernehmen lässt (Repository dafür zur Sitzung hinzufügen).
- Unterschriftsbilder bleiben auf dem PC und kommen nie ins Repository.

Fertig, wenn: Tests die eingetragenen Werte in der gespeicherten Datei finden. Die Anzeige in Edge prüft Tobi.

## Schritt 5: Texterkennung für Scans
Status: bereit

- Aus einem Scan eine durchsuchbare Kopie erzeugen, Sprache Deutsch, vollständig auf dem PC (Tesseract). Das Original bleibt unverändert.
- Festlegen, ob Tesseract mitgeliefert oder getrennt installiert wird; Größe und Lizenz nennen.

Fertig, wenn: ein erzeugter Testscan danach über die Suche gefunden wird.
