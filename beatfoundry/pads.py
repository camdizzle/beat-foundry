"""On-screen drum pads, MIDI device setup and recording controls."""
from __future__ import annotations
from PySide6.QtCore import Qt, Signal, QTimer, QRectF
from PySide6.QtGui import QColor, QPainter, QFont, QLinearGradient, QPen
from PySide6.QtWidgets import (QDialog, QWidget, QGridLayout, QVBoxLayout, QHBoxLayout, QLabel,
                               QPushButton, QComboBox, QCheckBox, QSlider)

from . import theme
from .model import INSTRUMENT_NAMES

# (instrument, key, row, column, column span)
LAYOUT = [("crash", "Q", 0, 0, 1), ("ride", "W", 0, 1, 1), ("openhat", "E", 0, 2, 1), ("hihat", "R", 0, 3, 1),
          ("tom1", "A", 1, 0, 1), ("tom2", "S", 1, 1, 1), ("floortom", "D", 1, 2, 1), ("sidestick", "F", 1, 3, 1),
          ("kick", "Z", 2, 0, 2), ("snare", "X", 2, 2, 2)]
KEYS = {getattr(Qt, "Key_" + k): inst for inst, k, *_ in LAYOUT}


class Pad(QWidget):
    hit = Signal(str)

    def __init__(self, inst, key):
        super().__init__()
        self.inst, self.key = inst, key
        self.glow = 0.0
        self.selected = False
        self.note = ""
        self.setMinimumSize(96, 84)
        self.setCursor(Qt.PointingHandCursor)
        self._t = QTimer(self); self._t.setInterval(30); self._t.timeout.connect(self._fade)

    def flash(self):
        self.glow = 1.0
        self._t.start()
        self.update()

    def _fade(self):
        self.glow *= 0.78
        if self.glow < 0.03:
            self.glow = 0.0
            self._t.stop()
        self.update()

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.hit.emit(self.inst)

    def paintEvent(self, _):
        g = QPainter(self)
        g.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(3, 3, -3, -3)
        col = QColor(theme.INST_COLORS[self.inst])
        base = QColor(theme.RAISED)
        mix = lambda a, b, t: QColor(int(a.red() + (b.red() - a.red()) * t), int(a.green() + (b.green() - a.green()) * t),
                                     int(a.blue() + (b.blue() - a.blue()) * t))
        top = mix(base.lighter(125), col, 0.18 + 0.82 * self.glow)
        bot = mix(base, col, 0.08 + 0.7 * self.glow)
        grad = QLinearGradient(r.topLeft(), r.bottomLeft()); grad.setColorAt(0, top); grad.setColorAt(1, bot)
        g.setBrush(grad)
        g.setPen(QPen(QColor(theme.TEXT) if self.selected else col, 2.5 if self.selected else 1.5))
        g.drawRoundedRect(r, 12, 12)
        f = QFont(self.font()); f.setBold(True); f.setPointSizeF(10.5); g.setFont(f)
        g.setPen(QColor(theme.ON_SECTION) if self.glow > 0.5 else QColor(theme.TEXT))
        g.drawText(r, Qt.AlignCenter, INSTRUMENT_NAMES[self.inst])
        f.setPointSizeF(8); f.setBold(False); g.setFont(f)
        g.setPen(QColor(theme.ON_SECTION) if self.glow > 0.5 else QColor(theme.DIM))
        g.drawText(r.adjusted(9, 6, -9, -6), Qt.AlignTop | Qt.AlignLeft, self.key)
        if self.note:
            g.drawText(r.adjusted(9, 6, -9, -6), Qt.AlignBottom | Qt.AlignRight, self.note)


class PadWindow(QDialog):
    padHit = Signal(str, float)          # instrument, velocity (from mouse or keys)
    recordToggled = Signal(bool)
    deviceChosen = Signal(str)
    refreshRequested = Signal()
    learnPicked = Signal(str)            # instrument waiting for a MIDI note ("" = cancelled)
    optionsChanged = Signal()
    clearRequested = Signal()
    playToggled = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Drum pads")
        self.setWindowFlag(Qt.Tool, True)
        self.setMinimumWidth(470)
        v = QVBoxLayout(self); v.setContentsMargins(16, 14, 16, 14); v.setSpacing(10)

        row = QHBoxLayout(); row.setSpacing(8)
        self.b_rec = QPushButton("●  Record"); self.b_rec.setCheckable(True)
        self.b_rec.setToolTip("Record what you play on the pads, your keyboard or your MIDI controller while the song plays")
        self.b_rec.setStyleSheet("QPushButton:checked{background:#e5484d;color:#fff;border-color:#e5484d;}")
        self.b_rec.toggled.connect(self.recordToggled)
        self.l_state = QLabel("Play along, or press Record to keep what you play."); self.l_state.setObjectName("dim")
        self.l_state.setWordWrap(True)
        row.addWidget(self.b_rec); row.addWidget(self.l_state, 1)
        v.addLayout(row)

        grid = QGridLayout(); grid.setSpacing(6)
        self.pads = {}
        for inst, key, r, c, span in LAYOUT:
            p = Pad(inst, key)
            p.hit.connect(self._pad_clicked)
            self.pads[inst] = p
            grid.addWidget(p, r, c, 1, span)
        v.addLayout(grid, 1)

        row = QHBoxLayout()
        lab = QLabel("Touch"); lab.setObjectName("dim")
        self.s_vel = QSlider(Qt.Horizontal); self.s_vel.setRange(10, 100); self.s_vel.setValue(80)
        self.s_vel.setToolTip("How hard mouse clicks and computer keys hit. MIDI pads use their own velocity.")
        row.addWidget(lab); row.addWidget(self.s_vel, 1)
        v.addLayout(row)

        self.c_snap = QCheckBox("Tidy my timing to the grid"); self.c_snap.setChecked(True)
        self.c_snap.setToolTip("Snap recorded hits to the nearest sixteenth (or triplet) of your own tempo")
        self.c_replace = QCheckBox("My playing replaces the drummer in those bars")
        self.c_replace.setToolTip("Off: your hits are added on top. On: the drummer sits out any bar you played in.")
        for c in (self.c_snap, self.c_replace):
            c.clicked.connect(lambda _=False: self.optionsChanged.emit())
            v.addWidget(c)

        h = QLabel("MIDI CONTROLLER"); h.setObjectName("h"); v.addSpacing(4); v.addWidget(h)
        row = QHBoxLayout(); row.setSpacing(8)
        self.c_dev = QComboBox(); self.c_dev.activated.connect(lambda _: self.deviceChosen.emit(self.c_dev.currentText()))
        b = QPushButton("Rescan"); b.clicked.connect(self.refreshRequested)
        row.addWidget(self.c_dev, 1); row.addWidget(b)
        v.addLayout(row)
        row = QHBoxLayout(); row.setSpacing(8)
        self.b_learn = QPushButton("Assign a pad"); self.b_learn.setCheckable(True)
        self.b_learn.setToolTip("Click this, click an on-screen pad, then hit the pad on your controller that should play it")
        self.b_learn.toggled.connect(self._learn_toggled)
        self.b_clear = QPushButton("Erase everything I played")
        self.b_clear.clicked.connect(self.clearRequested)
        row.addWidget(self.b_learn); row.addWidget(self.b_clear); row.addStretch()
        v.addLayout(row)
        self.l_midi = QLabel(""); self.l_midi.setObjectName("dim"); self.l_midi.setWordWrap(True)
        v.addWidget(self.l_midi)
        self._learn_inst = ""
        for w in self.findChildren(QWidget):      # keep the computer keys for the pads
            w.setFocusPolicy(Qt.NoFocus)
        self.setFocusPolicy(Qt.StrongFocus)

    # ---- helpers used by the main window -------------------------------------
    def velocity(self):
        return self.s_vel.value() / 100.0

    def flash(self, inst):
        if inst in self.pads:
            self.pads[inst].flash()

    def set_devices(self, names, current, message=""):
        self.c_dev.blockSignals(True)
        self.c_dev.clear()
        self.c_dev.addItem("No MIDI device")
        self.c_dev.addItems(names)
        self.c_dev.setCurrentText(current if current in names else "No MIDI device")
        self.c_dev.blockSignals(False)
        self.l_midi.setText(message or ("Connected to " + current if current else
                                        ("Choose your controller above." if names else
                                         "No MIDI devices found. Plug one in and press Rescan.")))

    def set_note_labels(self, note_map):
        for inst, p in self.pads.items():
            notes = sorted(n for n, i in note_map.items() if i == inst)
            p.note = ("MIDI " + ",".join(map(str, notes[:2])) + ("…" if len(notes) > 2 else "")) if notes else ""
            p.update()

    def end_learn(self, text=""):
        self._learn_inst = ""
        for p in self.pads.values():
            p.selected = False; p.update()
        self.b_learn.blockSignals(True); self.b_learn.setChecked(False); self.b_learn.blockSignals(False)
        if text:
            self.l_midi.setText(text)

    def _learn_toggled(self, on):
        if on:
            self.l_midi.setText("Click the on-screen pad you want to assign.")
        else:
            self.end_learn()
            self.learnPicked.emit("")

    def _pad_clicked(self, inst):
        if self.b_learn.isChecked():
            for p in self.pads.values():
                p.selected = p.inst == inst; p.update()
            self._learn_inst = inst
            self.l_midi.setText(f"Now hit the pad on your controller for {INSTRUMENT_NAMES[inst]}.")
            self.learnPicked.emit(inst)
            return
        self.padHit.emit(inst, self.velocity())

    def keyPressEvent(self, e):
        if e.isAutoRepeat():
            return
        if e.key() == Qt.Key_Space:
            self.playToggled.emit()
        elif e.key() in KEYS and not (e.modifiers() & (Qt.ControlModifier | Qt.AltModifier | Qt.MetaModifier)):
            self.padHit.emit(KEYS[e.key()], self.velocity())
        elif e.key() == Qt.Key_Escape:
            self.close()
        else:
            super().keyPressEvent(e)
