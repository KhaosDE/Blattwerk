"""Zeichnet das Programmsymbol und schreibt blattwerk/symbol.ico.

Aufruf im Projektordner, nur nach einer Änderung am Entwurf: python tools/symbol_erzeugen.py
"""

import os
import struct
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QBuffer, QIODevice, QPointF, QRectF, Qt  # noqa: E402
from PySide6.QtGui import (QColor, QGuiApplication, QImage, QPainter, QPainterPath,  # noqa: E402
                           QPen)

GROESSEN = (16, 20, 24, 32, 40, 48, 64, 128, 256)
GRUEN, HELLGRUEN, RAND = QColor("#1f7a4d"), QColor("#5fbf7f"), QColor("#7b8794")
# „PDF“ aus Linien statt Schrift, damit das Symbol überall gleich aussieht (Feld 0..1)
BUCHSTABEN = "P", "D", "F"


def buchstabe(name, x, y, b, h):
    p = QPainterPath(QPointF(x, y + h))
    p.lineTo(x, y)
    if name == "F":
        p.lineTo(x + b, y)
        p.moveTo(x, y + h * 0.48)
        p.lineTo(x + b * 0.8, y + h * 0.48)
        return p
    unten = y + (h * 0.55 if name == "P" else h)
    r = (unten - y) / 2
    p.lineTo(x + b - r * 0.9, y)
    p.cubicTo(x + b + r * 0.25, y, x + b + r * 0.25, unten, x + b - r * 0.9, unten)
    p.lineTo(x, unten)
    return p


def blatt(mitte_x, oben, breite, hoehe):
    p = QPainterPath(QPointF(mitte_x, oben))
    p.cubicTo(mitte_x + breite * 0.7, oben + hoehe * 0.3, mitte_x + breite * 0.55,
              oben + hoehe * 0.85, mitte_x, oben + hoehe)
    p.cubicTo(mitte_x - breite * 0.55, oben + hoehe * 0.85, mitte_x - breite * 0.7,
              oben + hoehe * 0.3, mitte_x, oben)
    return p


def zeichne(n):
    bild = QImage(n, n, QImage.Format.Format_ARGB32)
    bild.fill(Qt.GlobalColor.transparent)
    m = QPainter(bild)
    m.setRenderHint(QPainter.RenderHint.Antialiasing)
    m.scale(n / 256, n / 256)
    klein = n < 40  # Schrift wäre hier nicht lesbar

    seite = QPainterPath(QPointF(40, 8))
    for x, y in ((156, 8), (216, 68), (216, 248), (40, 248)):
        seite.lineTo(x, y)
    seite.closeSubpath()
    m.setPen(QPen(RAND, 16 if klein else 7, j=Qt.PenJoinStyle.RoundJoin))
    m.setBrush(Qt.GlobalColor.white)
    m.drawPath(seite)
    ecke = QPainterPath(QPointF(156, 8))
    ecke.lineTo(156, 68)
    ecke.lineTo(216, 68)
    ecke.closeSubpath()
    m.setBrush(QColor("#d5dbe1"))
    m.drawPath(ecke)

    m.save()
    m.translate(128, 158 if klein else 104)
    m.rotate(35)
    b, h = (118, 168) if klein else (78, 118)
    m.setPen(Qt.PenStyle.NoPen)
    m.setBrush(GRUEN if klein else HELLGRUEN)
    m.drawPath(blatt(0, -h / 2, b, h))
    m.setPen(QPen(Qt.GlobalColor.white if klein else GRUEN, 12 if klein else 6,
                  c=Qt.PenCapStyle.RoundCap))
    m.drawLine(QPointF(0, -h * 0.22), QPointF(0, h * (0.5 if klein else 0.62)))
    m.restore()

    if not klein:
        m.setPen(Qt.PenStyle.NoPen)
        m.setBrush(GRUEN)
        m.drawRoundedRect(QRectF(14, 172, 228, 64), 10, 10)
        m.setBrush(Qt.BrushStyle.NoBrush)
        m.setPen(QPen(Qt.GlobalColor.white, 11, c=Qt.PenCapStyle.FlatCap,
                      j=Qt.PenJoinStyle.MiterJoin))
        for i, name in enumerate(BUCHSTABEN):
            m.drawPath(buchstabe(name, 66 + i * 48, 186, 28, 36))
    m.end()
    return bild


def als_png(bild):
    puffer = QBuffer()
    puffer.open(QIODevice.OpenModeFlag.WriteOnly)
    bild.save(puffer, "PNG")
    return puffer.data().data()


def main():
    app = QGuiApplication([])  # noqa: F841
    bilder = [als_png(zeichne(n)) for n in GROESSEN]
    versatz = 6 + 16 * len(bilder)
    kopf = struct.pack("<HHH", 0, 1, len(bilder))
    for n, png in zip(GROESSEN, bilder):
        kopf += struct.pack("<BBBBHHII", n % 256, n % 256, 0, 0, 1, 32, len(png), versatz)
        versatz += len(png)
    ziel = Path(__file__).parent.parent / "blattwerk" / "symbol.ico"
    ziel.write_bytes(kopf + b"".join(bilder))


if __name__ == "__main__":
    main()
