"""Draws the Beat Foundry icon and writes PNG, ICO (Windows) and ICNS (macOS)."""
import os, sys
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import Qt, QRectF, QPointF
from PySide6.QtGui import QGuiApplication, QImage, QPainter, QColor, QLinearGradient, QPen, QRadialGradient

out = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets")
os.makedirs(out, exist_ok=True)
app = QGuiApplication.instance() or QGuiApplication(sys.argv)
S = 1024
img = QImage(S, S, QImage.Format_ARGB32); img.fill(Qt.transparent)
g = QPainter(img); g.setRenderHint(QPainter.Antialiasing)
bg = QLinearGradient(0, 0, 0, S); bg.setColorAt(0, QColor("#2a2420")); bg.setColorAt(1, QColor("#121110"))
g.setPen(Qt.NoPen); g.setBrush(bg); g.drawRoundedRect(QRectF(40, 40, S - 80, S - 80), 210, 210)
c = QPointF(S / 2, S / 2 + 20)
glow = QRadialGradient(c, 380); glow.setColorAt(0, QColor(255, 122, 26, 90)); glow.setColorAt(1, QColor(255, 122, 26, 0))
g.setBrush(glow); g.drawEllipse(c, 380, 380)
ring = QLinearGradient(0, 200, 0, 840); ring.setColorAt(0, QColor("#ffb347")); ring.setColorAt(1, QColor("#ff5a0a"))
g.setBrush(Qt.NoBrush); g.setPen(QPen(ring, 64)); g.drawEllipse(c, 270, 270)        # drum hoop
g.setPen(Qt.NoPen); g.setBrush(QColor("#efe8de")); g.drawEllipse(c, 205, 205)       # drum head
g.setBrush(QColor("#ff7a1a")); g.drawEllipse(c, 46, 46)
g.setPen(QPen(QColor("#121110"), 46, Qt.SolidLine, Qt.RoundCap))                    # sticks
g.drawLine(QPointF(250, 200), QPointF(600, 590)); g.drawLine(QPointF(774, 200), QPointF(424, 590))
g.setPen(QPen(QColor("#ffb347"), 30, Qt.SolidLine, Qt.RoundCap))
g.drawLine(QPointF(250, 200), QPointF(600, 590)); g.drawLine(QPointF(774, 200), QPointF(424, 590))
g.end()
img.save(os.path.join(out, "icon.png"))
try:
    from PIL import Image
    im = Image.open(os.path.join(out, "icon.png"))
    im.save(os.path.join(out, "icon.ico"), sizes=[(s, s) for s in (16, 24, 32, 48, 64, 128, 256)])
    im.save(os.path.join(out, "icon.icns"))
except Exception as e:
    print("Pillow not available, wrote PNG only:", e)
print("icons written to", out)
