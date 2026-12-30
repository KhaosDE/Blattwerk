"""Hauptfenster mit Reitern."""

import json
import os
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QAction, QDesktopServices, QKeySequence
from PySide6.QtWidgets import (QApplication, QComboBox, QFileDialog, QInputDialog, QLabel,
                               QLineEdit, QMainWindow, QMessageBox, QProgressDialog, QSpinBox,
                               QSplitter, QStackedWidget, QTabWidget, QToolBar)

from blattwerk import __version__
from blattwerk.ansicht import Seitenansicht, Zoomart
from blattwerk.dokument import KennwortNoetig, LeseFehler, lade
from blattwerk.vorschau import Vorschau

ZULETZT_ANZAHL = 10
ERLAUBTE_LINKS = {"http", "https", "mailto"}


def _stand(pfad):
    try:
        daten = os.stat(pfad)
        return daten.st_mtime_ns, daten.st_size
    except OSError:
        return None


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
    def __init__(self, pfad, dokument, vorschau_sichtbar):
        super().__init__(Qt.Orientation.Horizontal)
        self.pfad = pfad
        self.stand = _stand(pfad)
        self.dokument = dokument
        dokument.setParent(self)
        self.vorschau = Vorschau(dokument)
        self.ansicht = Seitenansicht(dokument)
        self.addWidget(self.vorschau)
        self.addWidget(self.ansicht)
        self.setStretchFactor(1, 1)
        self.setSizes([self.vorschau.minimumWidth(), 1000])
        self.vorschau.setVisible(vorschau_sichtbar)
        self.vorschau.seite_gewaehlt.connect(self.ansicht.gehe_zu)
        self.ansicht.seite_geaendert.connect(self.vorschau.zeige_seite)
        self.vorschau.zeige_seite(0)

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
        datei.addAction(drucken)
        datei.addSeparator()
        datei.addActions([zu, ende])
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
        leiste.addActions([oeffnen, drucken, self.vorschau])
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
        leiste.addWidget(self.suchfeld)
        leiste.addActions([davor, weiter])
        leiste.addWidget(self.suchstand)
        self._nur_mit_dokument = [drucken, zu, zurueck, vor, kleiner, groesser, self.breite,
                                  self.ganz, hundert, suchen, weiter, davor, self.seitenfeld,
                                  self.zoomfeld, self.suchfeld]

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

    # --- Dateien -----------------------------------------------------------

    def aktuell(self):
        return self.reiter.currentWidget()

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
        alt = next((r for r in map(self.reiter.widget, range(self.reiter.count()))
                    if os.path.normcase(r.pfad) == os.path.normcase(pfad)), None)
        if alt is not None and alt.stand == _stand(pfad):
            self.reiter.setCurrentWidget(alt)
            return True
        dokument = self._lade_mit_kennwort(pfad)
        if dokument is None:
            return False
        neu = Reiter(pfad, dokument, self.vorschau.isChecked())
        ansicht = neu.ansicht
        ansicht.seite_geaendert.connect(self._aktualisiere)
        ansicht.zoom_geaendert.connect(self._aktualisiere)
        ansicht.suche_geaendert.connect(self._aktualisiere)
        ansicht.weblink.connect(self.oeffne_link)
        ansicht.erste_seite_gezeigt.connect(self.erste_seite_gezeigt)
        nr = self.reiter.addTab(neu, pfad.name.replace("&", "&&"))
        self.reiter.setTabToolTip(nr, str(pfad))
        self.reiter.setCurrentIndex(nr)
        if alt is not None:  # Datei wurde inzwischen geändert: alten Stand ersetzen
            self.schliesse_reiter(self.reiter.indexOf(alt))
        self._merke(pfad)
        ansicht.setFocus()
        return True

    def _lade_mit_kennwort(self, pfad):
        kennwort, falsch = "", False
        while True:
            try:
                return lade(pfad, kennwort, self)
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
        if reiter is not None:
            self.reiter.removeTab(nr)
            reiter.schliessen()

    def closeEvent(self, ereignis):
        while self.reiter.count():
            self.schliesse_reiter(0)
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
            if not self.frage_update(fassung):
                return
            anzeige.reset()
            anzeige.setLabelText(f"Blattwerk {fassung.version} wird geladen …")
            anzeige.show()
            update.bereite_vor(fassung, ordner, fortschritt, anzeige.canceled)
            offen = [self.reiter.widget(i).pfad for i in range(self.reiter.count())]
            update.uebergib(ordner, [*offen, *self._warteschlange])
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
        for i in range(self.reiter.count()):
            self.reiter.widget(i).vorschau.setVisible(an)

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
        self.setWindowTitle(f"{reiter.pfad.name} – Blattwerk" if reiter else "Blattwerk")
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
                          "Anzeige: Qt PDF (PDFium), Formularfelder: pypdf\n"
                          "Kein Konto. Internet nur, wenn du nach einem Update suchst.")
