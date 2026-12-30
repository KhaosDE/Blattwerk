"""Nur ein laufendes Programm: weitere Starts reichen ihre Dateien weiter.

Die Verbindung läuft über einen lokalen Kanal des Betriebssystems (unter Windows eine
Named Pipe), nicht über das Netzwerk.
"""

import hashlib
import json
import sys
import time

from PySide6.QtCore import QLockFile, QObject, QTimer, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket


class Instanz(QObject):
    dateien = Signal(list)

    def __init__(self, ordner, parent=None):
        super().__init__(parent)
        self._name = "blattwerk-" + hashlib.sha256(str(ordner).encode()).hexdigest()[:16]
        self._sperre = QLockFile(str(ordner / "instanz.lock"))
        self._sperre.setStaleLockTime(0)
        self._server = None

    def werde_erste(self):
        """True, wenn noch kein Blattwerk läuft."""
        if not self._sperre.tryLock(0):
            return False
        QLocalServer.removeServer(self._name)
        self._server = QLocalServer(self)
        self._server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        self._server.newConnection.connect(self._verbunden)
        self._server.listen(self._name)
        return True

    def sende(self, pfade, frist=5.0):
        """Reicht Dateien an das laufende Programm weiter. False, wenn es nicht antwortet."""
        if sys.platform == "win32":
            import ctypes
            # erlaubt dem laufenden Programm, sein Fenster nach vorn zu holen
            ctypes.windll.user32.AllowSetForegroundWindow(-1)
        ende = time.monotonic() + frist
        while time.monotonic() < ende:
            leitung = QLocalSocket()
            leitung.connectToServer(self._name)
            if leitung.waitForConnected(500):
                leitung.write(json.dumps([str(p) for p in pfade]).encode() + b"\n")
                leitung.flush()
                rest = max(1, int((ende - time.monotonic()) * 1000))
                return leitung.waitForReadyRead(rest) and leitung.readAll().data() == b"ok"
            time.sleep(0.05)  # das erste Programm startet vielleicht gerade noch
        return False

    def _verbunden(self):
        while leitung := self._server.nextPendingConnection():
            leitung.readyRead.connect(lambda l=leitung: self._lies(l))
            leitung.disconnected.connect(leitung.deleteLater)
            self._lies(leitung)

    def _lies(self, leitung):
        if not leitung.canReadLine():
            return
        try:
            pfade = [str(p) for p in json.loads(leitung.readLine().data())]
        except (ValueError, TypeError):
            leitung.abort()
            return
        leitung.write(b"ok")
        leitung.flush()
        # erst antworten, dann öffnen: Eine Kennwortabfrage hielte den Absender sonst auf
        QTimer.singleShot(0, self, lambda: self.dateien.emit(pfade))
