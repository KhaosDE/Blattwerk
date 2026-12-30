"""Hauptfenster mit Reitern."""

import json
import os
from pathlib import Path

from PySide6.QtCore import QRectF, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QAction, QDesktopServices, QKeySequence
from PySide6.QtWidgets import (QApplication, QComboBox, QDialog, QDialogButtonBox, QFileDialog,
                               QFormLayout, QInputDialog, QLabel, QLineEdit, QMainWindow, QMenu,
                               QMessageBox, QPlainTextEdit, QProgressDialog, QSpinBox, QSplitter,
                               QStackedWidget, QStatusBar, QTabWidget, QToolBar)

from blattwerk import __version__
from blattwerk.ansicht import Seitenansicht, Zoomart
from blattwerk.dokument import KennwortNoetig, LeseFehler, aus_daten, lade_quelle
from blattwerk.speichern import SpeicherFehler, freier_name, speichere, stand
from blattwerk.vorschau import Vorschau

ZULETZT_ANZAHL = 10
ERLAUBTE_LINKS = {"http", "https", "mailto"}


class UpdateAnzeige(QProgressDialog):
    """Fortschritt, der sich beim Entpacken und Prüfen nicht wegklicken lässt."""

    def __init__(self, parent):
        super().__init__("GitHub wird nach einer neuen Fassung gefragt …", "Abbrechen",
                         0, 0, parent)
        self.gesperrt = False
        self.setWindowTitle("Update")
        self.setWindowModality(Qt.WindowModality.ApplicationModal)
        self.setAutoClose(False)
        self.setAutoReset(False)

    def sperre(self):
        self.gesperrt = True
        self.setCancelButton(None)

    def reject(self):
        if not self.gesperrt:
            self.cancel()
            self.canceled.emit()

    def closeEvent(self, ereignis):
        if self.gesperrt:
            ereignis.ignore()
        else:
            super().closeEvent(ereignis)


class Reiter(QSplitter):
    def __init__(self, pfad, quelle, dokument, vorschau_sichtbar):
        from blattwerk.bearbeiten import Bearbeitung

        super().__init__(Qt.Orientation.Horizontal)
        self.pfad = pfad
        self.stand = quelle.stand
        self.quelle = quelle
        self.dokument = dokument
        self.bearbeitung = Bearbeitung(quelle, dokument.pageCount())
        self.gezeigt = self.bearbeitung.seiten
        self.freigegeben = set()  # wofür Schutz und Signatur schon geprüft sind
        self.gesichert = False  # die Datei unter „pfad“ stammt von Blattwerk
        dokument.setParent(self)
        self.vorschau = Vorschau(dokument, self.bearbeitung.seiten)
        self.ansicht = Seitenansicht(dokument)
        self.addWidget(self.vorschau)
        self.addWidget(self.ansicht)
        self.setStretchFactor(1, 1)
        self.setSizes([self.vorschau.minimumWidth(), 1000])
        self.vorschau.setVisible(vorschau_sichtbar)
        self.vorschau.seite_gewaehlt.connect(self.ansicht.gehe_zu)
        self.ansicht.seite_geaendert.connect(self.vorschau.zeige_seite)
        self.vorschau.zeige_seite(0)
        self.ansicht.hole_anmerkungen = self._anmerkungen

    def _anmerkungen(self, nr):
        from blattwerk.anmerkungen import NOTIZ, TEXT
        from blattwerk.bearbeiten import BearbeitungsFehler

        try:
            lage = self.bearbeitung.lage(nr, self.dokument.pagePointSize(nr))
            return [(kennung, [lage.rechteck(e) for e in a.ecken], a.text,
                     a.art in (NOTIZ, TEXT) and getattr(a, "eigen", True))
                    for kennung, a in self.bearbeitung.anmerkungen(nr)]
        except BearbeitungsFehler:
            return []  # lesen geht trotzdem

    def geaendert(self):
        return self.bearbeitung.geaendert

    def auswahl(self):
        """Markierte Seiten der Vorschau; ist sie ausgeblendet, die angezeigte Seite."""
        gewaehlt = [] if self.vorschau.isHidden() else self.vorschau.auswahl()
        return gewaehlt or [self.ansicht.seite()]

    def zeige_stand(self, auswahl, seite):
        """Baut die Anzeige nach einer Änderung neu auf."""
        from blattwerk.bearbeiten import BearbeitungsFehler, baue

        b = self.bearbeitung
        neu = aus_daten(baue(b.quellen, b.seiten, anzeige=True), parent=self)
        if neu.pageCount() != len(b.seiten):
            neu.deleteLater()
            raise BearbeitungsFehler("Diese PDF lässt sich nicht bearbeiten: Die geänderte "
                                     "Fassung wäre nicht lesbar.")
        altes, self.dokument = self.dokument, neu
        self.vorschau.setze_dokument(neu, b.seiten, auswahl)
        plaetze = {s[:3]: i for i, s in enumerate(self.gezeigt)}
        self.ansicht.setze_dokument(neu, seite, [plaetze.get(s[:3]) for s in b.seiten])
        self.gezeigt = b.seiten
        self.vorschau.zeige_seite(self.ansicht.seite())
        altes.deleteLater()

    def schliessen(self):
        self.vorschau.schliessen()
        self.ansicht.schliessen()
        self.deleteLater()


class Hauptfenster(QMainWindow):
    erste_seite_gezeigt = Signal()

    def __init__(self, einstellungen):
        super().__init__()
        self._einstellungen = einstellungen
        self.startzeit = None
        self._warteschlange = []
        self._beschaeftigt = False
        self._ohne_nachfrage = False
        self.setWindowTitle("Blattwerk")
        self.resize(1200, 900)
        self.setAcceptDrops(True)

        self.reiter = QTabWidget()
        self.reiter.setDocumentMode(True)
        self.reiter.setTabsClosable(True)
        self.reiter.setMovable(True)
        self.reiter.tabCloseRequested.connect(self.schliesse_reiter)
        self.reiter.currentChanged.connect(self._reiter_gewechselt)
        leer = QLabel("PDF hierher ziehen oder mit Strg+O öffnen")
        leer.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._stapel = QStackedWidget()
        self._stapel.addWidget(leer)
        self._stapel.addWidget(self.reiter)
        self.setCentralWidget(self._stapel)
        meldezeile = QStatusBar()
        meldezeile.messageChanged.connect(lambda text: meldezeile.setVisible(bool(text)))
        self.setStatusBar(meldezeile)
        meldezeile.hide()

        self._baue_bedienung()
        self._aktualisiere()

    # --- Aufbau ------------------------------------------------------------

    def _aktion(self, text, ziel, tasten=None, hinweis=None):
        aktion = QAction(text, self)
        aktion.triggered.connect(lambda *_: ziel())
        if tasten:
            aktion.setShortcuts([QKeySequence(t) for t in tasten])
            hinweis = f"{hinweis or text.replace('&', '')} ({tasten[0].replace('Ctrl', 'Strg')})"
        aktion.setToolTip(hinweis or text.replace("&", ""))
        return aktion

    def _baue_bedienung(self):
        a = self._aktion
        oeffnen = a("Öffnen …", self.waehle_dateien, ["Ctrl+O"])
        self.speichern = a("Speichern", self.speichere, ["Ctrl+S"])
        speichern_unter = a("Speichern unter …", self.speichere_unter, ["Ctrl+Shift+S"])
        self.rueckgaengig = a("Rückgängig", lambda: self._schritt("rueckgaengig"), ["Ctrl+Z"])
        self.wiederholen = a("Wiederholen", lambda: self._schritt("wiederhole"),
                             ["Ctrl+Y", "Ctrl+Shift+Z"])
        rechts = a("Nach rechts drehen", lambda: self.drehe(90), ["Ctrl+R"])
        links = a("Nach links drehen", lambda: self.drehe(-90), ["Ctrl+Shift+R"])
        hoch = a("Nach oben schieben", lambda: self.schiebe(-1), ["Ctrl+Shift+Up"])
        runter = a("Nach unten schieben", lambda: self.schiebe(1), ["Ctrl+Shift+Down"])
        loeschen = a("Löschen", self.loesche_seiten)
        einfuegen = a("PDF nach der Auswahl einfügen …", self.fuege_nach_auswahl_ein)
        anhaengen = a("PDF am Ende anfügen …", self.haenge_an)
        auszug = a("Auswahl als neue PDF speichern …", self.speichere_auszug)
        trennen = a("In mehrere PDFs trennen …", self.trenne)
        self._seitenaktionen = [rechts, links, hoch, runter, loeschen, None, einfuegen,
                                anhaengen, None, auszug, trennen]
        self.werkzeuge = {}
        for name, text, taste, hinweis in (
                ("markieren", "Markieren", "Ctrl+H", "Text mit der Maus gelb markieren"),
                ("notiz", "Notiz", "Ctrl+M", "Notiz an eine Stelle heften"),
                ("text", "Text", "Ctrl+T", "Text auf die Seite schreiben")):
            aktion = a(text, lambda n=name: self._werkzeug_gewaehlt(n), [taste], hinweis)
            aktion.setCheckable(True)
            self.werkzeuge[name] = aktion
        drucken = a("Drucken …", self.drucke, ["Ctrl+P"])
        zu = a("Reiter schließen", lambda: self.schliesse_reiter(self.reiter.currentIndex()),
               ["Ctrl+W", "Ctrl+F4"])
        ende = a("Beenden", self.close, ["Ctrl+Q"])
        zurueck = a("◀", lambda: self._blaettere(-1), ["Ctrl+PgUp"], "Vorige Seite")
        vor = a("▶", lambda: self._blaettere(1), ["Ctrl+PgDown"], "Nächste Seite")
        kleiner = a("−", lambda: self.aktuell().ansicht.kleiner(), ["Ctrl+-"], "Kleiner")
        groesser = a("+", lambda: self.aktuell().ansicht.groesser(), ["Ctrl++", "Ctrl+="],
                     "Größer")
        self.breite = a("Seitenbreite",
                        lambda: self.aktuell().ansicht.setze_zoomart(Zoomart.BREITE), ["Ctrl+2"])
        self.ganz = a("Ganze Seite",
                      lambda: self.aktuell().ansicht.setze_zoomart(Zoomart.SEITE), ["Ctrl+0"])
        hundert = a("100 %", lambda: self.aktuell().ansicht.setze_zoom(1.0), ["Ctrl+1"])
        self.vorschau = QAction("Seitenvorschau", self, checkable=True)
        self.vorschau.setShortcut(QKeySequence("F4"))
        self.vorschau.setChecked(
            self._einstellungen.value("vorschau", "true") in ("true", True))
        self.vorschau.toggled.connect(self._vorschau_umgeschaltet)
        suchen = a("Suchen", self._suche_anspringen, ["Ctrl+F"])
        weiter = a("▼", lambda: self._treffer(1), ["F3"], "Nächster Treffer")
        davor = a("▲", lambda: self._treffer(-1), ["Shift+F3"], "Voriger Treffer")
        for aktion in (self.breite, self.ganz):
            aktion.setCheckable(True)

        datei = self.menuBar().addMenu("&Datei")
        datei.addAction(oeffnen)
        self.zuletzt_menue = datei.addMenu("Zuletzt geöffnet")
        self.zuletzt_menue.aboutToShow.connect(self._fuelle_zuletzt)
        datei.addActions([self.speichern, speichern_unter, drucken])
        datei.addSeparator()
        datei.addActions([zu, ende])
        bearbeiten = self.menuBar().addMenu("&Bearbeiten")
        bearbeiten.addActions([self.rueckgaengig, self.wiederholen])
        bearbeiten.addSeparator()
        bearbeiten.addActions(list(self.werkzeuge.values()))
        self._fuelle_seitenmenue(self.menuBar().addMenu("&Seiten"))
        ansicht = self.menuBar().addMenu("&Ansicht")
        ansicht.addActions([self.vorschau, self.breite, self.ganz, hundert])
        ansicht.addSeparator()
        ansicht.addAction(suchen)
        hilfe = self.menuBar().addMenu("&Hilfe")
        hilfe.addAction(a("Nach Update suchen …", self.suche_update))
        hilfe.addAction(a("Über Blattwerk", self._ueber))

        self.seitenfeld = QSpinBox()
        self.seitenfeld.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
        self.seitenfeld.setKeyboardTracking(False)
        self.seitenfeld.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.seitenfeld.setAccessibleName("Seite")
        self.seitenfeld.valueChanged.connect(self._seite_eingegeben)
        self.seitenzahl = QLabel()
        self.zoomfeld = QComboBox()
        self.zoomfeld.setEditable(True)
        self.zoomfeld.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.zoomfeld.setCompleter(None)  # ergänzt sonst „12“ zu „125 %“
        self.zoomfeld.setAccessibleName("Zoom")
        self.zoomfeld.addItems([f"{z} %" for z in (50, 75, 100, 125, 150, 200, 300, 400)])
        self.zoomfeld.activated.connect(lambda *_: self._zoom_eingegeben())
        self.zoomfeld.lineEdit().returnPressed.connect(self._zoom_eingegeben)
        self.suchfeld = QLineEdit()
        self.suchfeld.setPlaceholderText("Im Text suchen")
        self.suchfeld.setAccessibleName("Im Text suchen")
        self.suchfeld.setClearButtonEnabled(True)
        self.suchfeld.setMaximumWidth(220)
        self.suchfeld.returnPressed.connect(lambda: self._treffer(1))
        self.suchfeld.textChanged.connect(self._suchtext_geaendert)
        self.suchstand = QLabel()

        leiste = QToolBar("Werkzeuge")
        leiste.setMovable(False)
        leiste.setContextMenuPolicy(Qt.ContextMenuPolicy.PreventContextMenu)
        self.addToolBar(leiste)
        leiste.addActions([oeffnen, self.speichern, drucken, self.vorschau])
        leiste.addSeparator()
        leiste.addAction(zurueck)
        leiste.addWidget(self.seitenfeld)
        leiste.addWidget(self.seitenzahl)
        leiste.addAction(vor)
        leiste.addSeparator()
        leiste.addAction(kleiner)
        leiste.addWidget(self.zoomfeld)
        leiste.addActions([groesser, self.breite, self.ganz])
        leiste.addSeparator()
        leiste.addActions(list(self.werkzeuge.values()))
        leiste.addSeparator()
        leiste.addWidget(self.suchfeld)
        leiste.addActions([davor, weiter])
        leiste.addWidget(self.suchstand)
        self._nur_mit_dokument = [drucken, zu, zurueck, vor, kleiner, groesser, self.breite,
                                  self.ganz, hundert, suchen, weiter, davor, self.seitenfeld,
                                  self.zoomfeld, self.suchfeld, speichern_unter,
                                  *filter(None, self._seitenaktionen),
                                  *self.werkzeuge.values()]

    def _fuelle_seitenmenue(self, menue):
        for aktion in self._seitenaktionen:
            if aktion is None:
                menue.addSeparator()
            else:
                menue.addAction(aktion)

    def _zeige_seitenmenue(self, punkt):
        menue = QMenu(self)
        self._fuelle_seitenmenue(menue)
        menue.exec(self.aktuell().vorschau.viewport().mapToGlobal(punkt))
        menue.deleteLater()

    # --- Meldungen und Abfragen (in Tests ersetzt) ---------------------------

    def melde(self, text):
        QMessageBox.warning(self, "Blattwerk", text)

    def frage_kennwort(self, name, falsch):
        text = f"„{name}“ ist mit einem Kennwort geschützt."
        if falsch:
            text = "Das Kennwort stimmt nicht.\n" + text
        kennwort, ok = QInputDialog.getText(self, "Kennwort", text + "\nKennwort:",
                                            QLineEdit.EchoMode.Password)
        return kennwort if ok else None

    def frage_link(self, adresse):
        frage = QMessageBox(QMessageBox.Icon.Question, "Link öffnen",
                            "Diese Adresse außerhalb von Blattwerk öffnen?", parent=self)
        frage.setInformativeText(adresse)
        frage.setTextFormat(Qt.TextFormat.PlainText)
        ja = frage.addButton("Öffnen", QMessageBox.ButtonRole.AcceptRole)
        nein = frage.addButton("Abbrechen", QMessageBox.ButtonRole.RejectRole)
        frage.setDefaultButton(nein)
        frage.exec()
        return frage.clickedButton() is ja

    def _frage(self, titel, text, zusatz, ja_text):
        frage = QMessageBox(QMessageBox.Icon.Warning, titel, text, parent=self)
        frage.setInformativeText(zusatz)
        frage.setTextFormat(Qt.TextFormat.PlainText)
        ja = frage.addButton(ja_text, QMessageBox.ButtonRole.AcceptRole)
        nein = frage.addButton("Abbrechen", QMessageBox.ButtonRole.RejectRole)
        frage.setDefaultButton(nein)
        frage.exec()
        return frage.clickedButton() is ja

    def frage_signatur(self, name):
        return self._frage("Digitale Signatur", f"„{name}“ ist digital signiert.",
                           "Nach einer Änderung ist die Signatur in der gespeicherten Datei "
                           "ungültig.", "Trotzdem ändern")

    def frage_besitzerkennwort(self, name):
        return self._frage("Kennwortschutz", f"„{name}“ hat zwei Kennwörter, und du hast das "
                           "des Besitzers eingegeben.",
                           "Nach dem Speichern öffnet nur noch dieses Kennwort die Datei. Wer "
                           "bisher das andere benutzt, ist ausgesperrt.", "Trotzdem ändern")

    def frage_antworten(self, anzahl):
        return self._frage("Anmerkung löschen", "Zu dieser Anmerkung gibt es "
                           + ("eine Antwort." if anzahl == 1 else f"{anzahl} Antworten."),
                           "Sie werden mit gelöscht. Blattwerk zeigt Antworten nicht immer an.",
                           "Alles löschen")

    def frage_schutz_entfaellt(self, name):
        return self._frage("Kennwortschutz", f"„{name}“ ist geschützt.",
                           "Die eingefügten Seiten wären in dieser PDF ohne diesen Schutz "
                           "gespeichert.", "Trotzdem einfügen")

    def frage_speichern(self, name):
        """„speichern“, „verwerfen“ oder None für Abbrechen."""
        frage = QMessageBox(QMessageBox.Icon.Question, "Blattwerk",
                            f"Änderungen an „{name}“ speichern?", parent=self)
        frage.setTextFormat(Qt.TextFormat.PlainText)
        ja = frage.addButton("Speichern", QMessageBox.ButtonRole.AcceptRole)
        nein = frage.addButton("Nicht speichern", QMessageBox.ButtonRole.DestructiveRole)
        frage.addButton("Abbrechen", QMessageBox.ButtonRole.RejectRole)
        frage.setDefaultButton(ja)
        frage.exec()
        return {ja: "speichern", nein: "verwerfen"}.get(frage.clickedButton())

    def frage_ziel(self, vorschlag):
        pfad, _ = QFileDialog.getSaveFileName(self, "Speichern unter", str(vorschlag),
                                              "PDF-Dateien (*.pdf)")
        return pfad

    def frage_quellen(self):
        ordner = str(self.aktuell().pfad.parent)
        return QFileDialog.getOpenFileNames(self, "PDF einfügen", ordner,
                                            "PDF-Dateien (*.pdf);;Alle Dateien (*)")[0]

    def frage_trennung(self, seitenzahl):
        """Seiten je Datei und Zielordner oder None."""
        je_datei, ok = QInputDialog.getInt(self, "PDF trennen", "Seiten je Datei:", 1, 1,
                                           seitenzahl - 1)
        if not ok:
            return None
        ordner = QFileDialog.getExistingDirectory(self, "Ordner für die neuen PDFs",
                                                  str(self.aktuell().pfad.parent))
        return (je_datei, ordner) if ordner else None

    def frage_text(self, titel, text="", groesse=None):
        """Text und Schriftgröße (falls eine vorgegeben ist) oder None."""
        dialog = QDialog(self)
        dialog.setWindowTitle(titel)
        feld = QPlainTextEdit(text)
        feld.setTabChangesFocus(True)
        feld.setAccessibleName(titel)
        knoepfe = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                                   | QDialogButtonBox.StandardButton.Cancel)
        knoepfe.accepted.connect(dialog.accept)
        knoepfe.rejected.connect(dialog.reject)
        anordnung = QFormLayout(dialog)
        anordnung.addRow(feld)
        zahl = QSpinBox()
        zahl.setRange(6, 72)
        if groesse is not None:
            zahl.setValue(round(groesse))
            anordnung.addRow("Schriftgröße:", zahl)
        anordnung.addRow(knoepfe)
        feld.setFocus()
        angenommen = dialog.exec() == QDialog.DialogCode.Accepted
        ergebnis = feld.toPlainText(), zahl.value()
        dialog.deleteLater()
        return ergebnis if angenommen and ergebnis[0].strip() else None

    # --- Anmerkungen -------------------------------------------------------------

    def _werkzeug_gewaehlt(self, name):
        self._setze_werkzeug(name if self.werkzeuge[name].isChecked() else None)

    def _setze_werkzeug(self, name):
        for eigener, aktion in self.werkzeuge.items():
            aktion.setChecked(eigener == name)
        if self.aktuell():
            self.aktuell().ansicht.setze_werkzeug(
                {"notiz": "ort", "text": "ort"}.get(name, name))
            if name:
                self.aktuell().ansicht.setFocus()  # damit Esc ankommt
        hinweis = {"markieren": "Text mit gedrückter Maustaste überstreichen. Esc beendet.",
                   "notiz": "Stelle für die Notiz anklicken. Esc bricht ab.",
                   "text": "Stelle für den Text anklicken. Esc bricht ab."}
        self.statusBar().showMessage(hinweis.get(name, ""))

    def _markiere(self, nr, rechtecke):
        from blattwerk.anmerkungen import MARKIERUNG, neue

        dokument = self.aktuell().dokument

        def aenderung(b):
            lage = b.lage(nr, dokument.pagePointSize(nr))
            b.merke_an(nr, neue(MARKIERUNG, map(lage.ecken, rechtecke)))
        self._aendere(aenderung, "anmerken")

    def _kein_text(self):
        self.statusBar().showMessage("Hier ist kein Text zum Markieren. Bei einem Scan ist die "
                                     "Seite nur ein Bild.", 8000)

    def _setze_an_ort(self, nr, ort):
        from blattwerk.anmerkungen import NOTIZ, TEXT

        art = TEXT if self.werkzeuge["text"].isChecked() else NOTIZ
        self._setze_werkzeug(None)
        if self._darf_aendern(self.aktuell(), "anmerken"):
            self._schreibe_text(nr, ort, art)

    def _bearbeite_anmerkung(self, nr, kennung):
        reiter = self.aktuell()
        alte = dict(reiter.bearbeitung.anmerkungen(nr))[kennung]
        if self._darf_aendern(reiter, "anmerken"):
            lage = reiter.bearbeitung.lage(nr, reiter.dokument.pagePointSize(nr))
            self._schreibe_text(nr, lage.rechteck(alte.ecken[0]).topLeft(), alte.art, alte.text,
                                alte.groesse, kennung)

    def _schreibe_text(self, nr, ort, art, text="", groesse=12, statt=None):
        """Fragt nach dem Text und setzt ihn als Notiz oder direkt auf die Seite."""
        from blattwerk.anmerkungen import (NOTIZGROESSE, TEXT, neue, nicht_darstellbar,
                                           textflaeche)

        frei = art == TEXT
        seite = self.aktuell().dokument.pagePointSize(nr)
        while True:  # nach einer Meldung geht es mit derselben Eingabe weiter
            antwort = self.frage_text("Text auf die Seite schreiben" if frei else "Notiz", text,
                                      groesse if frei else None)
            if antwort is None:
                return
            text = antwort[0]
            if not frei:
                flaeche = QRectF(max(0, min(ort.x(), seite.width() - NOTIZGROESSE)),
                                 max(0, min(ort.y(), seite.height() - NOTIZGROESSE)),
                                 NOTIZGROESSE, NOTIZGROESSE)
                break
            groesse = antwort[1]
            if fehlend := nicht_darstellbar(text):
                self.melde("Diese Zeichen lassen sich nicht auf die Seite schreiben: "
                           f"{' '.join(fehlend)}\nIn einer Notiz geht es.")
                continue
            flaeche = textflaeche(text, groesse, ort, seite)
            if flaeche.height() <= seite.height() and flaeche.width() <= seite.width():
                break
            self.melde("Der Text passt in dieser Größe nicht auf die Seite. Bitte kürzen oder "
                       "eine kleinere Schriftgröße wählen.")
        self._aendere(lambda b: b.merke_an(
            nr, neue(art, [b.lage(nr, seite).ecken(flaeche)], text, groesse), statt), "anmerken")

    def _loesche_anmerkung(self, nr, kennung):
        antworten = self.aktuell().bearbeitung.antworten(nr, kennung)
        if antworten and not self.frage_antworten(antworten):
            return
        self._aendere(lambda b: b.loesche_anmerkung(nr, kennung), "anmerken")

    # --- Seiten ordnen ---------------------------------------------------------

    def _darf_aendern(self, reiter, zweck="ordnen"):
        """Prüft vor der ersten Änderung Einschränkungen und Signatur."""
        from blattwerk.bearbeiten import (BearbeitungsFehler, darf_bearbeitet_werden,
                                          ist_signiert, sperrt_andere_aus)

        if zweck in reiter.freigegeben:
            return True
        name = reiter.pfad.name
        try:
            if not darf_bearbeitet_werden(reiter.quelle, anmerken=zweck == "anmerken"):
                self.melde(f"Der Ersteller von „{name}“ hat Änderungen ausgeschlossen.")
                return False
            if reiter.freigegeben:  # Signatur und Kennwort sind schon geklärt
                reiter.freigegeben.add(zweck)
                return True
            if ist_signiert(reiter.quelle) and not self.frage_signatur(name):
                return False
            if sperrt_andere_aus(reiter.quelle) and not self.frage_besitzerkennwort(name):
                return False
        except BearbeitungsFehler as fehler:
            self.melde(str(fehler))
            return False
        reiter.freigegeben.add(zweck)
        return True

    def _aendere(self, aenderung, zweck="ordnen"):
        """aenderung: ändert die Bearbeitung und gibt die danach markierten Seiten zurück
        (None: keine besondere Auswahl)."""
        from blattwerk.bearbeiten import BearbeitungsFehler

        reiter = self.aktuell()
        if reiter is None or self._beschaeftigt or not self._darf_aendern(reiter, zweck):
            return
        b = reiter.bearbeitung
        vorher, seiten = b.stand(), b.seiten
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        fehlertext = None
        try:
            auswahl = aenderung(b)
            if b.seiten != seiten:
                seite = reiter.ansicht.seite()
                if auswahl and seite not in auswahl:
                    seite = auswahl[0]
                seite = min(seite, len(b.seiten) - 1)
                reiter.zeige_stand(auswahl or [seite], seite)
        except BearbeitungsFehler as fehler:
            b.stelle_her(vorher)
            fehlertext = str(fehler)
        finally:
            QApplication.restoreOverrideCursor()
        if fehlertext:
            self.melde(fehlertext)
        self._aktualisiere()

    def _schritt(self, name):
        erlaubt = self.aktuell().freigegeben
        if erlaubt:  # ohne vorherige Änderung gibt es nichts rückgängig zu machen
            self._aendere(lambda b: getattr(b, name)(), next(iter(erlaubt)))

    def drehe(self, grad):
        gewaehlt = self.aktuell().auswahl()

        def aenderung(b):
            b.drehe(set(gewaehlt), grad)
            return gewaehlt
        self._aendere(aenderung)

    def loesche_seiten(self):
        gewaehlt = self.aktuell().auswahl()

        def aenderung(b):
            b.loesche(set(gewaehlt))
            return [min(gewaehlt[0], len(b.seiten) - 1)]
        self._aendere(aenderung)

    def verschiebe(self, seiten, vor):
        self._aendere(lambda b: b.verschiebe(seiten, vor))

    def schiebe(self, schritt):
        gewaehlt = self.aktuell().auswahl()
        vor = gewaehlt[0] - 1 if schritt < 0 else gewaehlt[-1] + 2
        if 0 <= vor <= len(self.aktuell().bearbeitung.seiten):
            self.verschiebe(gewaehlt, vor)

    def fuege_nach_auswahl_ein(self):
        self._fuege_ein(self.aktuell().auswahl()[-1] + 1)

    def haenge_an(self):
        self._fuege_ein(len(self.aktuell().bearbeitung.seiten))

    def _fuege_ein(self, vor):
        from blattwerk.bearbeiten import (BearbeitungsFehler, darf_bearbeitet_werden,
                                          ist_geschuetzt)

        reiter = self.aktuell()
        if self._beschaeftigt or not self._darf_aendern(reiter):
            return
        neue = []
        for pfad in map(Path, self.frage_quellen()):
            geladen = self._lade_mit_kennwort(pfad)
            if geladen is None:
                return
            quelle, dokument = geladen
            seitenzahl = dokument.pageCount()
            dokument.deleteLater()
            try:
                if not darf_bearbeitet_werden(quelle):
                    self.melde(f"Der Ersteller von „{pfad.name}“ hat Änderungen "
                               "ausgeschlossen. Es wurde nichts eingefügt.")
                    return
                if ist_geschuetzt(quelle) and not self.frage_schutz_entfaellt(pfad.name):
                    return
            except BearbeitungsFehler as fehler:
                self.melde(f"„{pfad.name}“: {fehler}")
                return
            neue.append((quelle, seitenzahl))
        if neue:
            self._aendere(lambda b: b.fuege_ein(neue, vor))

    # --- Speichern ---------------------------------------------------------------

    def _schreibe(self, reiter, ziel, seiten=None, **angaben):
        """Schreibt die Seiten (sonst alle) nach „ziel“. Gibt False zurück, wenn es nicht
        ging, sonst den Pfad der Sicherungskopie oder None."""
        from blattwerk.bearbeiten import BearbeitungsFehler, baue

        b = reiter.bearbeitung
        auszug = seiten is not None
        seiten = seiten or b.seiten

        def pruefe(zwischendatei):
            probe = aus_daten(zwischendatei.read_bytes(), reiter.quelle.kennwort)
            gelesen = probe.pageCount()
            probe.deleteLater()
            if gelesen != len(seiten):
                raise SpeicherFehler("Die neue Fassung ließ sich zur Probe nicht lesen und "
                                     "wurde nicht gespeichert. Das Original ist unverändert.")

        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            if b.wie_geoeffnet and not auszug:
                daten = reiter.quelle.daten  # unverändert, samt gültiger Signatur
            else:
                daten = baue(b.quellen, seiten, auszug=auszug)
            return speichere(ziel, daten, pruefe, **angaben)
        except (BearbeitungsFehler, SpeicherFehler) as fehler:
            fehlertext = str(fehler)
        finally:
            QApplication.restoreOverrideCursor()
        self.melde(fehlertext)
        return False

    def speichere(self, reiter=None):
        reiter = reiter or self.aktuell()
        if reiter is None or not reiter.geaendert():
            return True
        sicherung = self._schreibe(reiter, reiter.pfad, sichern=not reiter.gesichert,
                                   erwartet=reiter.stand)
        if sicherung is False:
            return False
        self._ist_gespeichert(reiter, reiter.pfad, sicherung)
        return True

    def speichere_unter(self):
        reiter = self.aktuell()
        ziel = self._ziel(reiter.pfad)
        if ziel is None:
            return False
        if os.path.normcase(ziel) == os.path.normcase(reiter.pfad):
            return self.speichere(reiter)
        sicherung = self._schreibe(reiter, ziel)
        if sicherung is False:
            return False
        self._ist_gespeichert(reiter, ziel, sicherung)
        self._merke(ziel)
        return True

    def _ist_gespeichert(self, reiter, pfad, sicherung):
        reiter.pfad = pfad
        reiter.stand = stand(pfad)
        reiter.gesichert = True
        reiter.bearbeitung.ist_gespeichert()
        text = f"Gespeichert: {pfad.name}"
        if sicherung:
            text += f"   Sicherungskopie der vorigen Fassung: {sicherung.name}"
        self.statusBar().showMessage(text, 10000)
        self._aktualisiere()

    def _ziel(self, vorschlag):
        """Zielpfad oder None. Eine in einem anderen Reiter offene Datei ist gesperrt."""
        ziel = self.frage_ziel(vorschlag)
        if not ziel:
            return None
        ziel = Path(os.path.abspath(ziel))
        if ziel.suffix.lower() != ".pdf":
            ziel = freier_name(ziel.with_name(ziel.name + ".pdf"))
        offen = self._reiter_mit(ziel)
        if offen is not None and offen is not self.aktuell():
            self.melde(f"„{ziel.name}“ ist in einem anderen Reiter geöffnet. Bitte einen "
                       "anderen Namen wählen.")
            return None
        return ziel

    def speichere_auszug(self):
        reiter = self.aktuell()
        if not self._darf_entnehmen(reiter):
            return
        seiten = tuple(reiter.bearbeitung.seiten[i] for i in reiter.auswahl())
        vorschlag = freier_name(reiter.pfad.with_name(f"{reiter.pfad.stem} - Auszug.pdf"))
        ziel = self._ziel(vorschlag)
        if ziel is None:
            return
        if os.path.normcase(ziel) == os.path.normcase(reiter.pfad):
            self.melde("Der Auszug würde das geöffnete Dokument ersetzen. Bitte einen anderen "
                       "Namen wählen.")
            return
        if self._schreibe(reiter, ziel, seiten) is not False:
            self.statusBar().showMessage(f"Gespeichert: {ziel.name}", 10000)

    def trenne(self):
        reiter = self.aktuell()
        seiten = reiter.bearbeitung.seiten
        if len(seiten) < 2:
            self.melde("Diese PDF hat nur eine Seite.")
            return
        if not self._darf_entnehmen(reiter):
            return
        antwort = self.frage_trennung(len(seiten))
        if antwort is None:
            return
        je_datei, ordner = antwort
        teile = [seiten[i:i + je_datei] for i in range(0, len(seiten), je_datei)]
        stellen = max(2, len(str(len(teile))))
        for n, teil in enumerate(teile, 1):
            ziel = freier_name(Path(ordner) / f"{reiter.pfad.stem} - Teil {n:0{stellen}}.pdf")
            if self._schreibe(reiter, ziel, teil) is False:
                if n > 1:
                    self.melde(f"Geschrieben wurden {n - 1} von {len(teile)} Dateien.")
                return
        self.statusBar().showMessage(f"{len(teile)} PDFs gespeichert in {ordner}", 10000)

    def _darf_entnehmen(self, reiter):
        from blattwerk.bearbeiten import BearbeitungsFehler, darf_bearbeitet_werden

        try:
            if darf_bearbeitet_werden(reiter.quelle):
                return True
            self.melde(f"Der Ersteller von „{reiter.pfad.name}“ hat Änderungen ausgeschlossen.")
        except BearbeitungsFehler as fehler:
            self.melde(str(fehler))
        return False

    def _darf_schliessen(self, reiter):
        """Fragt bei ungespeicherten Änderungen nach."""
        if not reiter.geaendert():
            return True
        self.reiter.setCurrentWidget(reiter)
        antwort = self.frage_speichern(reiter.pfad.name)
        if antwort == "speichern":
            return self.speichere(reiter)
        return antwort == "verwerfen"

    def _alle_duerfen_schliessen(self):
        return all(self._darf_schliessen(r) for r in self._alle_reiter())

    # --- Dateien -----------------------------------------------------------

    def aktuell(self):
        return self.reiter.currentWidget()

    def _alle_reiter(self):
        return [self.reiter.widget(i) for i in range(self.reiter.count())]

    def _reiter_mit(self, pfad):
        return next((r for r in self._alle_reiter()
                     if os.path.normcase(r.pfad) == os.path.normcase(pfad)), None)

    def waehle_dateien(self):
        ordner = str(self.aktuell().pfad.parent) if self.aktuell() else ""
        pfade, _ = QFileDialog.getOpenFileNames(self, "PDF öffnen", ordner,
                                                "PDF-Dateien (*.pdf);;Alle Dateien (*)")
        self.oeffne_alle(pfade)

    def oeffne_alle(self, pfade):
        for pfad in pfade:
            self.oeffne(pfad)

    def oeffne_spaeter(self, pfade):
        """Für Dateien, die von außen kommen: öffnet sie, sobald kein Dialog offen ist
        und kein Druck läuft."""
        self._warteschlange.extend(pfade)
        QTimer.singleShot(0, self, self._arbeite_ab)

    def _arbeite_ab(self):
        if not self._warteschlange:
            return
        if self._beschaeftigt or QApplication.activeModalWidget():
            QTimer.singleShot(200, self, self._arbeite_ab)
            return
        self._beschaeftigt = True
        try:
            while self._warteschlange:
                self.oeffne(self._warteschlange.pop(0))
        finally:
            self._beschaeftigt = False

    def oeffne(self, pfad):
        pfad = Path(os.path.abspath(pfad))
        alt = self._reiter_mit(pfad)
        if alt is not None and (alt.geaendert() or alt.stand == stand(pfad)):
            self.reiter.setCurrentWidget(alt)
            if alt.stand != stand(pfad):
                self.melde(f"„{pfad.name}“ wurde außerhalb von Blattwerk geändert. Dieser "
                           "Reiter zeigt weiter deine ungespeicherten Änderungen.")
            return True
        geladen = self._lade_mit_kennwort(pfad)
        if geladen is None:
            return False
        neu = Reiter(pfad, *geladen, self.vorschau.isChecked())
        neu.vorschau.verschoben.connect(self.verschiebe)
        neu.vorschau.loeschen.connect(self.loesche_seiten)
        neu.vorschau.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        neu.vorschau.customContextMenuRequested.connect(self._zeige_seitenmenue)
        ansicht = neu.ansicht
        ansicht.seite_geaendert.connect(self._aktualisiere)
        ansicht.zoom_geaendert.connect(self._aktualisiere)
        ansicht.suche_geaendert.connect(self._aktualisiere)
        ansicht.weblink.connect(self.oeffne_link)
        ansicht.text_markiert.connect(self._markiere)
        ansicht.kein_text.connect(self._kein_text)
        ansicht.ort_gewaehlt.connect(self._setze_an_ort)
        ansicht.werkzeug_beendet.connect(lambda: self._setze_werkzeug(None))
        ansicht.anmerkung_loeschen.connect(self._loesche_anmerkung)
        ansicht.anmerkung_bearbeiten.connect(self._bearbeite_anmerkung)
        ansicht.erste_seite_gezeigt.connect(self.erste_seite_gezeigt)
        self.reiter.setCurrentIndex(self.reiter.addTab(neu, ""))
        if alt is not None:  # Datei wurde inzwischen geändert: alten Stand ersetzen
            self.schliesse_reiter(self.reiter.indexOf(alt))
        self._merke(pfad)
        ansicht.setFocus()
        return True

    def _lade_mit_kennwort(self, pfad):
        kennwort, falsch = "", False
        while True:
            try:
                return lade_quelle(pfad, kennwort, self)
            except LeseFehler as fehler:
                self.melde(str(fehler))
                return None
            except KennwortNoetig:
                kennwort = self.frage_kennwort(pfad.name, falsch)
                if kennwort is None:
                    return None
                falsch = True

    def schliesse_reiter(self, nr):
        reiter = self.reiter.widget(nr)
        if reiter is not None and self._darf_schliessen(reiter):
            self._entferne(reiter)

    def _entferne(self, reiter):
        self.reiter.removeTab(self.reiter.indexOf(reiter))
        reiter.schliessen()

    def closeEvent(self, ereignis):
        if not self._ohne_nachfrage and not self._alle_duerfen_schliessen():
            ereignis.ignore()
            return
        while self.reiter.count():
            self._entferne(self.reiter.widget(0))
        super().closeEvent(ereignis)

    def zuletzt(self):
        try:
            liste = json.loads(self._einstellungen.value("zuletzt", "[]"))
            return [str(p) for p in liste][:ZULETZT_ANZAHL]
        except (ValueError, TypeError):
            return []

    def _merke(self, pfad):
        liste = [str(pfad)] + [p for p in self.zuletzt()
                               if os.path.normcase(p) != os.path.normcase(pfad)]
        self._einstellungen.setValue("zuletzt", json.dumps(liste[:ZULETZT_ANZAHL]))

    def _fuelle_zuletzt(self):
        self.zuletzt_menue.clear()
        for pfad in self.zuletzt():
            aktion = self.zuletzt_menue.addAction(pfad.replace("&", "&&"))
            aktion.triggered.connect(lambda *_, p=pfad: self.oeffne(p))
        if self.zuletzt_menue.isEmpty():
            self.zuletzt_menue.addAction("(leer)").setEnabled(False)
            return
        self.zuletzt_menue.addSeparator()
        self.zuletzt_menue.addAction("Liste leeren").triggered.connect(
            lambda *_: self._einstellungen.setValue("zuletzt", "[]"))

    def nach_vorn(self):
        self.setWindowState(self.windowState() & ~Qt.WindowState.WindowMinimized)
        self.show()
        self.raise_()
        self.activateWindow()

    # --- Ziehen ins Fenster --------------------------------------------------

    @staticmethod
    def _gezogene_dateien(ereignis):
        return [u.toLocalFile() for u in ereignis.mimeData().urls() if u.isLocalFile()]

    def _nimm_als_kopie(self, ereignis):
        """Nie „Verschieben“ bestätigen: Der Explorer würde das Original danach löschen."""
        if (not self._gezogene_dateien(ereignis)
                or not ereignis.possibleActions() & Qt.DropAction.CopyAction):
            ereignis.ignore()
            return False
        ereignis.setDropAction(Qt.DropAction.CopyAction)
        ereignis.accept()
        return True

    def dragEnterEvent(self, ereignis):
        self._nimm_als_kopie(ereignis)

    def dragMoveEvent(self, ereignis):
        self._nimm_als_kopie(ereignis)

    def dropEvent(self, ereignis):
        if self._nimm_als_kopie(ereignis):
            self.oeffne_spaeter(self._gezogene_dateien(ereignis))

    # --- Links ---------------------------------------------------------------

    def oeffne_link(self, adresse):
        url = QUrl(adresse)
        if url.scheme().lower() not in ERLAUBTE_LINKS:
            self.melde("Dieser Link wird nicht geöffnet, weil er nicht ins Web führt:\n" + adresse)
        elif self.frage_link(adresse):
            QDesktopServices.openUrl(url)

    # --- Drucken ---------------------------------------------------------------

    def drucke(self):
        self._beschaeftigt = True  # der Reiter darf währenddessen nicht ersetzt werden
        try:
            self._drucke()
        finally:
            self._beschaeftigt = False

    def _drucke(self):
        # erst hier laden, das hält den Programmstart kurz
        from PySide6.QtPrintSupport import QAbstractPrintDialog, QPrintDialog, QPrinter

        from blattwerk.drucken import AUFLOESUNG, DruckFehler, drucke, seitenfolge

        reiter = self.aktuell()
        anzahl = reiter.dokument.pageCount()
        drucker = QPrinter(QPrinter.PrinterMode.HighResolution)
        drucker.setResolution(AUFLOESUNG)
        drucker.setDocName(reiter.pfad.name)
        drucker.setFromTo(1, anzahl)
        dialog = QPrintDialog(drucker, self)
        dialog.setMinMax(1, anzahl)
        dialog.setOption(QAbstractPrintDialog.PrintDialogOption.PrintPageRange)
        dialog.setOption(QAbstractPrintDialog.PrintDialogOption.PrintCurrentPage)
        dialog.setPrintRange(QAbstractPrintDialog.PrintRange.AllPages)
        if dialog.exec() != QPrintDialog.DialogCode.Accepted:
            return
        seiten = seitenfolge(drucker, anzahl, reiter.ansicht.seite())
        anzeige = QProgressDialog("Seiten werden an den Drucker gesendet …", "Abbrechen",
                                  0, len(seiten), self)
        anzeige.setWindowTitle("Drucken")
        anzeige.setWindowModality(Qt.WindowModality.ApplicationModal)

        def fortschritt(n):
            anzeige.setValue(n)
            QApplication.processEvents()
            return not anzeige.wasCanceled()

        try:
            drucke(reiter.dokument, drucker, seiten, fortschritt)
        except DruckFehler as fehler:
            self.melde(str(fehler))
        finally:
            anzeige.close()

    # --- Update ----------------------------------------------------------------

    def informiere(self, text):
        QMessageBox.information(self, "Blattwerk", text)

    def frage_update(self, fassung):
        frage = QMessageBox(QMessageBox.Icon.Question, "Update",
                            f"Blattwerk {fassung.version} ist verfügbar, "
                            f"installiert ist {__version__}.", parent=self)
        frage.setInformativeText(f"Jetzt laden ({fassung.groesse / 1e6:.0f} MB) und einspielen? "
                                 "Blattwerk startet danach neu und öffnet deine Reiter wieder.")
        ja = frage.addButton("Update einspielen", QMessageBox.ButtonRole.AcceptRole)
        frage.addButton("Später", QMessageBox.ButtonRole.RejectRole)
        frage.exec()
        return frage.clickedButton() is ja

    def suche_update(self):
        from blattwerk import update

        if self._beschaeftigt:
            return
        ordner = update.programmordner()
        if ordner is None:
            self.informiere("Updates gibt es nur für die gebaute Windows-Fassung.")
            return
        self._beschaeftigt = True
        anzeige = UpdateAnzeige(self)

        def fortschritt(da, alle):
            if alle > 0:
                anzeige.setMaximum(100)
                anzeige.setValue(da * 100 // alle)
            else:  # Entpacken und Probestart
                anzeige.setMaximum(0)
                anzeige.setLabelText("Update wird entpackt und geprüft …")
                if not anzeige.wasCanceled():
                    anzeige.sperre()
            return not anzeige.wasCanceled()

        try:
            anzeige.show()
            fassung = update.suche(abbrechen=anzeige.canceled)
            if anzeige.wasCanceled():
                return
            anzeige.hide()
            if fassung is None:
                self.informiere(f"Blattwerk {__version__} ist aktuell.")
                return
            if not self.frage_update(fassung) or not self._alle_duerfen_schliessen():
                return
            anzeige.reset()
            anzeige.setLabelText(f"Blattwerk {fassung.version} wird geladen …")
            anzeige.show()
            update.bereite_vor(fassung, ordner, fortschritt, anzeige.canceled)
            update.uebergib(ordner, [*(r.pfad for r in self._alle_reiter()),
                                     *self._warteschlange])
            self._warteschlange.clear()
        except update.Abgebrochen:
            return
        except update.UpdateFehler as fehler:
            anzeige.gesperrt = False
            anzeige.hide()
            self.melde(str(fehler))
            return
        finally:
            anzeige.gesperrt = False
            anzeige.close()
            anzeige.deleteLater()
            self._beschaeftigt = False
        self._ohne_nachfrage = True  # gefragt wurde schon vor dem Laden
        self.close()

    def raeume_update_auf(self):
        from blattwerk import update

        if not self._beschaeftigt:
            update.raeume_auf(update.programmordner())

    # --- Bedienung -------------------------------------------------------------

    def _blaettere(self, schritt):
        self.aktuell().ansicht.gehe_zu(self.aktuell().ansicht.seite() + schritt)

    def _seite_eingegeben(self, nr):
        if self.aktuell():
            self.aktuell().ansicht.gehe_zu(nr - 1)

    def _zoom_eingegeben(self):
        try:
            wert = float(self.zoomfeld.currentText().replace("%", "").replace(",", ".").strip())
        except ValueError:
            wert = 0
        if wert > 0 and self.aktuell():
            self.aktuell().ansicht.setze_zoom(wert / 100)
        self._aktualisiere()

    def _vorschau_umgeschaltet(self, an):
        self._einstellungen.setValue("vorschau", "true" if an else "false")
        for reiter in self._alle_reiter():
            reiter.vorschau.setVisible(an)

    def _suche_anspringen(self):
        self.suchfeld.setFocus()
        self.suchfeld.selectAll()

    def _suchtext_geaendert(self, text):
        if not text and self.aktuell():
            self.aktuell().ansicht.suche("")

    def _treffer(self, schritt):
        """Neuer Suchtext: suchen. Gleicher Suchtext: zum nächsten Treffer."""
        ansicht = self.aktuell().ansicht
        text = self.suchfeld.text()
        if text != ansicht.suchtext():
            ansicht.suche(text)
        else:
            ansicht.naechster_treffer(schritt)

    def _reiter_gewechselt(self, _nr):
        for reiter in self._alle_reiter():
            reiter.ansicht.setze_werkzeug(None)
        self._setze_werkzeug(None)
        if self.aktuell():
            text = self.aktuell().ansicht.suchtext()
            self.suchfeld.blockSignals(True)
            self.suchfeld.setText(text)
            self.suchfeld.blockSignals(False)
        self._aktualisiere()

    def _aktualisiere(self, *_):
        reiter = self.aktuell()
        self._stapel.setCurrentIndex(1 if reiter else 0)
        for teil in self._nur_mit_dokument:
            teil.setEnabled(reiter is not None)
        for i, r in enumerate(self._alle_reiter()):
            stern = "* " if r.geaendert() else ""
            self.reiter.setTabText(i, stern + r.pfad.name.replace("&", "&&"))
            self.reiter.setTabToolTip(i, str(r.pfad))
        geaendert = reiter is not None and reiter.geaendert()
        self.speichern.setEnabled(geaendert)
        self.rueckgaengig.setEnabled(reiter is not None and reiter.bearbeitung.kann_zurueck())
        self.wiederholen.setEnabled(reiter is not None and reiter.bearbeitung.kann_vor())
        self.setWindowTitle(f"{'* ' if geaendert else ''}{reiter.pfad.name} – Blattwerk"
                            if reiter else "Blattwerk")
        self.seitenfeld.blockSignals(True)
        self.seitenfeld.setRange(1, reiter.ansicht.seitenzahl() if reiter else 1)
        self.seitenfeld.setValue(reiter.ansicht.seite() + 1 if reiter else 1)
        self.seitenfeld.blockSignals(False)
        self.seitenzahl.setText(f" von {reiter.ansicht.seitenzahl()} " if reiter else "")
        self.suchstand.setText(self._suchstand(reiter.ansicht) if reiter else "")
        if reiter:
            self.zoomfeld.setEditText(f"{round(reiter.ansicht.zoom * 100)} %")
            self.breite.setChecked(reiter.ansicht.zoomart == Zoomart.BREITE)
            self.ganz.setChecked(reiter.ansicht.zoomart == Zoomart.SEITE)

    @staticmethod
    def _suchstand(ansicht):
        if not ansicht.suchtext():
            return ""
        if ansicht.sucht:
            return " Suche läuft …"
        if not ansicht.treffer:
            return " Keine Treffer"
        return f" {ansicht.treffer_nr + 1} von {len(ansicht.treffer)}"

    def _ueber(self):
        zeit = ("nicht gemessen" if self.startzeit is None
                else f"{self.startzeit:.1f} Sekunden".replace(".", ","))
        QMessageBox.about(self, "Über Blattwerk",
                          f"Blattwerk {__version__}\n\nStartzeit dieser Sitzung: {zeit}\n\n"
                          "Anzeige: Qt PDF (PDFium), Bearbeiten: pypdf\n"
                          "Kein Konto. Internet nur, wenn du nach einem Update suchst.")
