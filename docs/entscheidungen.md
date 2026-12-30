# Entscheidungen

## Zweck (Tobi, 30.12.2026)

Blattwerk ist ein eigenes PDF-Programm für Windows 11. Es ersetzt ein gekauftes Programm, das ständig eine Anmeldung verlangt und PDFs nicht zuverlässig öffnet. Ein weiteres Programm wird nicht gekauft.

## Feste Regeln (Vorschlag aus dem Planungs-Chat, 30.12.2026)

1. Kein Konto, keine Internetverbindung, keine Datenübertragung durch das Programm.
2. Das Original geht nie verloren: Sicherungskopie anlegen, in eine Zwischendatei schreiben, diese prüfen, erst dann ersetzen.
3. In PDFs enthaltene Skripte und eingebettete Programme werden nie ausgeführt. Weblinks öffnen erst nach Rückfrage im Standardbrowser.
4. Digital signierte PDFs: vor dem Ändern warnen, weil die Signatur ungültig wird.
5. Im Repository nur erzeugte Testdateien, nie echte Dokumente, Namen oder Unterschriften.
6. PDF-Bausteine aktuell halten, weil PDFs aus fremden Quellen Schadcode enthalten können.

## Technik (Vorschlag aus dem Planungs-Chat, 30.12.2026)

- Python mit PySide6. Anzeige über Qt PDF (nutzt PDFium), Ändern der Dateien über pypdf.
- Auslieferung als Programmordner, weil eine Einzeldatei sich bei jedem Start entpackt und langsamer startet.
- Gebaut wird die Windows-Fassung über GitHub Actions, weil Cloud-Sitzungen unter Linux laufen.

## Bekannte Hürden auf dem Ziel-PC

- Smart App Control kann nicht signierte Programme blockieren; Zustand auf dem PC noch nicht abgelesen. Nicht zum Abschalten raten.
- Der überwachte Ordnerzugriff kann das Speichern in geschützten Ordnern verhindern. Lösung ist eine Ausnahme nur für Blattwerk.

## Nicht vorgesehen

- Vorhandenen Text ändern wie in Word: PDF speichert meist nur Zeichen an festen Positionen, keine Absätze.
