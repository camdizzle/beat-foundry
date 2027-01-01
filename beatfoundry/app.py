"""Beat Foundry main window."""
from __future__ import annotations
import copy
import json
import os
import sys
import time
import traceback
import numpy as np
from PySide6.QtCore import Qt, QThread, Signal, QTimer, QSettings, QPointF, QRectF, QSize
from PySide6.QtGui import (QAction, QColor, QFont, QIcon, QKeySequence, QPainter, QPixmap,
                           QPolygonF, QShortcut, QPen)
from PySide6.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
                               QGridLayout, QLabel, QPushButton, QComboBox, QSlider, QCheckBox,
                               QFileDialog, QMessageBox, QScrollBar, QDialog, QProgressBar,
                               QScrollArea, QFrame, QLineEdit, QSizePolicy)

from . import APP_NAME, __version__, theme, analysis, drummer, render, chords, keys
from .audio import Player
from .midi import MidiInput, DEFAULT_NOTE_MAP
from .pads import PadWindow
from .kit import builtin_kit, load_sample_kit, KITS, DEFAULT_KIT
from .model import (Project, SR, INSTRUMENTS, INSTRUMENT_NAMES, METERS, CHANNELS, KEY_SOUNDS, KEY_STYLES)
from .timeline import Timeline, GUTTER

AUDIO_FILTER = "Audio (*.wav *.mp3 *.flac *.ogg *.m4a *.aac *.aif *.aiff *.wma *.mp4 *.mov);;All files (*)"
PROJECT_FILTER = "Beat Foundry project (*.bfproj)"


def resource(name):
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    return os.path.join(base, "assets", name)


# ---- background work --------------------------------------------------------
class LoadThread(QThread):
    progress = Signal(int, str)
    done = Signal(object, object, object)
    failed = Signal(str)

    def __init__(self, path, project=None):
        super().__init__()
        self.path, self.project = path, project

    def run(self):
        try:
            self.progress.emit(2, "Opening the recording")
            song = render.load_audio(self.path)
            if len(song) < SR * 4:
                raise ValueError("The recording is shorter than four seconds.")
            say = lambda v, t: self.progress.emit(v, t)
            if self.project is None:
                p, f = analysis.analyze(self.path, song, lambda v, t: say(int(v * 0.7), t))
            else:
                p, f = self.project, analysis.Features(song, lambda v, t: say(int(v * 0.7), t))
            if len(p.chords) != len(p.beats) - 1:       # new recording, or a project from before 1.3
                r = chords.detect_chords(p, f.y, lambda v, t: say(70 + int(v * 0.3), t))
                p.chords, p.key = r["beats"], r["key"]
            self.done.emit(song, p, f)
        except Exception as e:
            traceback.print_exc()
            self.failed.emit(str(e) or e.__class__.__name__)


class RenderThread(QThread):
    done = Signal(object, object, int)

    def __init__(self, project, hits, kit, n, token, key_notes=()):
        super().__init__()
        self.args, self.token, self.key_notes = (project, hits, kit, n), token, list(key_notes)

    def run(self):
        stems = render.render_stems(*self.args)
        kit = self.args[2]
        room = render.render_room(stems, decay=kit.room_decay, gain=kit.room_gain)
        if self.key_notes:
            stems["keys"] = keys.render_keys(self.args[0], self.key_notes, self.args[3])
        self.done.emit(stems, room, self.token)


class ExportThread(QThread):
    progress = Signal(int, str)
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, args, kw):
        super().__init__()
        self.a, self.kw = args, kw

    def run(self):
        try:
            self.done.emit(render.export_all(*self.a, progress=lambda v, t: self.progress.emit(v, t), **self.kw))
        except Exception as e:
            traceback.print_exc()
            self.failed.emit(str(e))


# ---- small widgets ------------------------------------------------------------
def icon(kind, color=None, size=22):
    color = color or theme.TEXT
    pm = QPixmap(size * 2, size * 2)
    pm.setDevicePixelRatio(2)
    pm.fill(Qt.transparent)
    g = QPainter(pm)
    g.setRenderHint(QPainter.Antialiasing)
    g.setPen(Qt.NoPen)
    g.setBrush(QColor(color))
    s = size
    if kind == "play":
        g.drawPolygon(QPolygonF([QPointF(s * .32, s * .2), QPointF(s * .82, s * .5), QPointF(s * .32, s * .8)]))
    elif kind == "pause":
        g.drawRoundedRect(QRectF(s * .26, s * .2, s * .17, s * .6), 2, 2)
        g.drawRoundedRect(QRectF(s * .57, s * .2, s * .17, s * .6), 2, 2)
    elif kind == "stop":
        g.drawRoundedRect(QRectF(s * .27, s * .27, s * .46, s * .46), 2, 2)
    elif kind == "record":
        g.drawEllipse(QPointF(s * .5, s * .5), s * .24, s * .24)
    elif kind == "start":
        g.drawRoundedRect(QRectF(s * .22, s * .24, s * .1, s * .52), 1, 1)
        g.drawPolygon(QPolygonF([QPointF(s * .78, s * .24), QPointF(s * .36, s * .5), QPointF(s * .78, s * .76)]))
    g.end()
    return QIcon(pm)


class Meter(QWidget):
    def __init__(self):
        super().__init__()
        self.level = 0.0
        self.setFixedSize(120, 8)
        self.setToolTip("Output level")

    def paintEvent(self, _):
        g = QPainter(self)
        g.setRenderHint(QPainter.Antialiasing)
        g.setPen(Qt.NoPen)
        g.setBrush(QColor(theme.RAISED))
        g.drawRoundedRect(self.rect(), 4, 4)
        v = 0 if self.level <= 1e-4 else float(np.clip((20 * np.log10(self.level) + 48) / 48, 0, 1))
        if v > 0:
            g.setBrush(QColor(theme.RECORD if self.level > 0.97 else theme.ACCENT))
            g.drawRoundedRect(QRectF(0, 0, self.width() * v, self.height()), 4, 4)


class DeviceCombo(QComboBox):
    """Combo box that asks for a fresh device list each time it is opened."""
    aboutToOpen = Signal()

    def showPopup(self):
        self.aboutToOpen.emit()
        super().showPopup()


class Knob(QWidget):
    """Labelled slider with a live value read-out."""
    changed = Signal(float)
    pressed = Signal()

    def __init__(self, label, tip, lo=0.0, hi=1.0, fmt=None):
        super().__init__()
        self.lo, self.hi = lo, hi
        self.fmt = fmt or (lambda v: f"{round(v * 100)}%")
        lay = QVBoxLayout(self); lay.setContentsMargins(0, 0, 0, 0); lay.setSpacing(3)
        row = QHBoxLayout()
        self.name = QLabel(label)
        self.val = QLabel(""); self.val.setObjectName("val")
        row.addWidget(self.name); row.addStretch(); row.addWidget(self.val)
        self.s = QSlider(Qt.Horizontal); self.s.setRange(0, 200)
        self.s.valueChanged.connect(self._on)
        self.s.sliderPressed.connect(self.pressed)
        lay.addLayout(row); lay.addWidget(self.s)
        self.setToolTip(tip)

    def value(self):
        return self.lo + (self.hi - self.lo) * self.s.value() / 200

    def set(self, v):
        self.s.blockSignals(True)
        self.s.setValue(int(round((v - self.lo) / (self.hi - self.lo) * 200)))
        self.s.blockSignals(False)
        self.val.setText(self.fmt(self.value()))

    def _on(self, _):
        self.val.setText(self.fmt(self.value()))
        self.changed.emit(self.value())


class Section(QWidget):
    """A titled block of the side panel that folds away when its heading is clicked."""
    toggled = Signal(bool)

    def __init__(self, title, open_=True):
        super().__init__()
        self.title, self.summary = title, ""
        v = QVBoxLayout(self); v.setContentsMargins(0, 0, 0, 0); v.setSpacing(8)
        self.head = QPushButton(); self.head.setObjectName("sechead"); self.head.setFocusPolicy(Qt.NoFocus)
        self.head.setCursor(Qt.PointingHandCursor)
        self.head.setToolTip("Click to fold this section away or open it again")
        self.head.clicked.connect(lambda: self.set_open(not self.is_open()))
        self.content = QWidget()
        self.body = QVBoxLayout(self.content); self.body.setContentsMargins(0, 0, 0, 4); self.body.setSpacing(11)
        v.addWidget(self.head); v.addWidget(self.content)
        self.set_open(open_)

    def is_open(self):
        return not self.content.isHidden()

    def set_open(self, on):
        self.content.setVisible(on)
        self._label()
        self.toggled.emit(on)

    def set_summary(self, text):
        self.summary = text
        self._label()

    def _label(self):
        on = self.is_open()
        self.head.setText(("▾  " if on else "▸  ") + self.title + ("" if on or not self.summary else "   ·   " + self.summary))


class Strip(QWidget):
    """One mixer channel."""
    changed = Signal()
    pressed = Signal()

    def __init__(self, key, name, color):
        super().__init__()
        self.key = key
        self.ch = None
        self.setFixedWidth(66)
        lay = QVBoxLayout(self); lay.setContentsMargins(4, 2, 4, 2); lay.setSpacing(3)
        self.title = QLabel(name); self.title.setAlignment(Qt.AlignCenter)
        self.recolor(color)
        lay.addWidget(self.title)
        self.pan = QSlider(Qt.Horizontal); self.pan.setRange(-50, 50); self.pan.setToolTip("Pan (double-click a fader or pan to reset)")
        self.pan.setObjectName("pan")
        self.fader = QSlider(Qt.Vertical); self.fader.setRange(-480, 60); self.fader.setMinimumHeight(48)
        self.fader.setToolTip("Volume")
        self.db = QLabel("0.0"); self.db.setObjectName("dim"); self.db.setAlignment(Qt.AlignCenter)
        self.m = QPushButton("M"); self.s = QPushButton("S")
        for b, tip in ((self.m, "Mute"), (self.s, "Solo")):
            b.setCheckable(True); b.setObjectName("tiny"); b.setToolTip(tip)
        self.s.setObjectName("solo")
        if key == "master":
            for w in (self.pan, self.m, self.s):
                sp = w.sizePolicy(); sp.setRetainSizeWhenHidden(True); w.setSizePolicy(sp)
                w.setVisible(False)
        lay.addWidget(self.pan)
        fr = QHBoxLayout(); fr.addStretch(); fr.addWidget(self.fader); fr.addStretch()
        lay.addLayout(fr, 1)
        lay.addWidget(self.db)
        br = QHBoxLayout(); br.setSpacing(4); br.addWidget(self.m); br.addWidget(self.s)
        lay.addLayout(br)
        self.fader.valueChanged.connect(self._on); self.pan.valueChanged.connect(self._on)
        self.m.toggled.connect(self._on); self.s.toggled.connect(self._on)
        self.fader.sliderPressed.connect(self.pressed); self.pan.sliderPressed.connect(self.pressed)
        self.m.pressed.connect(self.pressed); self.s.pressed.connect(self.pressed)

    def recolor(self, color):
        self.title.setStyleSheet(f"font-size:11px;font-weight:700;color:{color};")

    def mouseDoubleClickEvent(self, e):
        self.pressed.emit()
        from .model import DEFAULT_MIX
        self.fader.setValue(int(DEFAULT_MIX[self.key][0] * 10)); self.pan.setValue(int(DEFAULT_MIX[self.key][1] * 50))

    def bind(self, ch):
        self.ch = None
        self.fader.setValue(int(round(max(ch.volume_db, -48) * 10))); self.pan.setValue(int(round(ch.pan * 50)))
        self.m.setChecked(ch.mute); self.s.setChecked(ch.solo)
        self.ch = ch
        self._label()

    def _label(self):
        v = self.fader.value() / 10
        self.db.setText("-inf" if v <= -48 else f"{v:+.1f}")

    def _on(self, *_):
        self._label()
        if self.ch is None:
            return
        v = self.fader.value() / 10
        self.ch.volume_db = -120.0 if v <= -48 else v
        self.ch.pan = self.pan.value() / 50
        self.ch.mute, self.ch.solo = self.m.isChecked(), self.s.isChecked()
        self.changed.emit()


class ExportDialog(QDialog):
    def __init__(self, parent, folder, name):
        super().__init__(parent)
        self.setWindowTitle("Export")
        self.setMinimumWidth(460)
        lay = QVBoxLayout(self); lay.setContentsMargins(22, 20, 22, 18); lay.setSpacing(10)
        h = QLabel("WHAT TO EXPORT"); h.setObjectName("h"); lay.addWidget(h)
        self.mix = QCheckBox("Complete song with drums")
        self.drums = QCheckBox("Drums only")
        self.stems = QCheckBox("Individual drum stems (one file per drum)")
        self.keys = QCheckBox("Keyboard part on its own")
        self.midi = QCheckBox("MIDI files with tempo map (for your own drum and keyboard sounds in a DAW)")
        for c in (self.mix, self.drums, self.keys, self.stems, self.midi):
            c.setChecked(True); lay.addWidget(c)
        h = QLabel("FORMAT AND LOCATION"); h.setObjectName("h"); lay.addSpacing(8); lay.addWidget(h)
        self.fmt = QComboBox(); self.fmt.addItems(list(render.FORMATS)); lay.addWidget(self.fmt)
        self.name = QLineEdit(name); self.name.setToolTip("File name prefix"); lay.addWidget(self.name)
        row = QHBoxLayout()
        self.folder = QLineEdit(folder); b = QPushButton("Browse")
        b.clicked.connect(self._browse)
        row.addWidget(self.folder, 1); row.addWidget(b); lay.addLayout(row)
        row = QHBoxLayout(); row.addStretch()
        c = QPushButton("Cancel"); c.clicked.connect(self.reject)
        ok = QPushButton("Export"); ok.setObjectName("primary"); ok.clicked.connect(self.accept); ok.setDefault(True)
        row.addWidget(c); row.addWidget(ok); lay.addSpacing(8); lay.addLayout(row)

    def _browse(self):
        d = QFileDialog.getExistingDirectory(self, "Export folder", self.folder.text())
        if d:
            self.folder.setText(d)


# ---- main window ---------------------------------------------------------------
class MainWindow(QMainWindow):
    midiNote = Signal(int, float, float)      # note, velocity, song time (sent from the MIDI thread)

    def __init__(self):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.resize(1440, 900)
        self.setMinimumSize(1240, 640)
        self.setAcceptDrops(True)
        self.settings = QSettings("BeatFoundry", "BeatFoundry")
        self.project = None
        self.song = None
        self.features = None
        self.hits = []
        self.key_notes = []
        self.stems = None
        self.room = None
        self.kit = builtin_kit()
        self.path = ""
        self.dirty = False
        self.undo, self.redo = [], []
        self._last_undo = ("", 0.0)
        self._threads = []
        self._render_token = 0
        self._rendering = False
        self._render_again = False
        self.player = Player()
        self.player.kit = self.kit
        self.recording = False
        self._take_undo = False
        self._take_hits = 0
        self._learn_inst = ""
        self.note_map = dict(DEFAULT_NOTE_MAP)
        try:
            saved = json.loads(self.settings.value("midi_map", "") or "{}")
            self.note_map.update({int(k): v for k, v in saved.items() if v in INSTRUMENTS})
        except Exception:
            pass
        self.midi = MidiInput(self._midi_from_thread)
        self.midiNote.connect(self._midi_note)

        self._build()
        self._build_pads()
        self._shortcuts()
        self.regen_timer = QTimer(self); self.regen_timer.setSingleShot(True)
        self.regen_timer.timeout.connect(self.regenerate)
        self.tick = QTimer(self); self.tick.timeout.connect(self._tick); self.tick.start(33)
        self._refresh()
        want = self.settings.value("audio_device", "")
        if want and want in self.player.output_devices():
            self.player.open(want)
        self._fill_outputs(False)
        if self.player.stream is None:
            self.status.setText("No audio output device found. You can still edit and export.")

    # ---- construction -----------------------------------------------------------
    def _build(self):
        root = QWidget(); self.setCentralWidget(root)
        v = QVBoxLayout(root); v.setContentsMargins(0, 0, 0, 0); v.setSpacing(0)

        top = QWidget(); top.setObjectName("topbar"); top.setFixedHeight(68)
        t = QHBoxLayout(top); t.setContentsMargins(18, 0, 18, 0); t.setSpacing(8)
        b1 = QLabel("BEAT"); b1.setObjectName("brand"); b2 = QLabel("FOUNDRY"); b2.setObjectName("brand2")
        t.addWidget(b1); t.addWidget(b2); t.addSpacing(18)
        self.b_import = self._btn("Import recording", self.import_audio, "Start a new project from an audio file (Ctrl+I)")
        self.b_open = self._btn("Open", self.open_project, "Open a saved project (Ctrl+O)")
        self.b_save = self._btn("Save", self.save_project, "Save the project (Ctrl+S)")
        for b in (self.b_import, self.b_open, self.b_save):
            t.addWidget(b)
        t.addStretch()
        self.b_start = QPushButton(); self.b_start.setObjectName("round"); self.b_start.setIcon(icon("start"))
        self.b_start.setToolTip("Back to start (Home)"); self.b_start.clicked.connect(lambda: self.seek(0))
        self.b_play = QPushButton(); self.b_play.setObjectName("play"); self.b_play.setIcon(icon("play", theme.ON_ACCENT, 26))
        self.b_play.setIconSize(QSize(26, 26)); self.b_play.setToolTip("Play / pause (Space)"); self.b_play.clicked.connect(self.toggle_play)
        self.b_stop = QPushButton(); self.b_stop.setObjectName("round"); self.b_stop.setIcon(icon("stop"))
        self.b_stop.setToolTip("Stop"); self.b_stop.clicked.connect(self.stop)
        self.b_rec = QPushButton(); self.b_rec.setObjectName("round"); self.b_rec.setCheckable(True)
        self.b_rec.setIcon(icon("record", "#e5484d"))
        self.b_rec.setToolTip("Record your own drum hits from the pads or a MIDI controller while the song plays")
        self.b_rec.setStyleSheet("QPushButton:checked{background:#e5484d;border-color:#e5484d;}")
        self.b_rec.clicked.connect(lambda c: self.set_recording(c))
        self.b_rec.setFocusPolicy(Qt.NoFocus)
        for b in (self.b_start, self.b_play, self.b_stop, self.b_rec):
            t.addWidget(b)
        t.addSpacing(12)
        col = QVBoxLayout(); col.setSpacing(4); col.setContentsMargins(0, 12, 0, 12)
        self.l_time = QLabel("0:00.0"); self.l_time.setObjectName("big"); self.l_time.setMinimumWidth(96)
        self.meter = Meter()
        col.addWidget(self.l_time); col.addWidget(self.meter)
        t.addLayout(col)
        self.l_pos = QLabel(""); self.l_pos.setObjectName("dim"); self.l_pos.setMinimumWidth(150)
        t.addWidget(self.l_pos)
        t.addStretch()
        self.b_pads = self._btn("Drum pads", self.show_pads, "Open the on-screen drum pads and MIDI controller setup (Ctrl+P)")
        t.addWidget(self.b_pads)
        self.b_undo = self._btn("Undo", self.do_undo, "Undo (Ctrl+Z)")
        self.b_redo = self._btn("Redo", self.do_redo, "Redo (Ctrl+Shift+Z)")
        self.b_export = self._btn("Export", self.export, "Export audio, stems and MIDI (Ctrl+E)")
        self.b_export.setObjectName("primary")
        for b in (self.b_undo, self.b_redo, self.b_export):
            t.addWidget(b)
        v.addWidget(top)

        body = QHBoxLayout(); body.setContentsMargins(12, 12, 12, 0); body.setSpacing(12)
        left = QVBoxLayout(); left.setSpacing(12)

        # timeline panel
        tp = QWidget(); tp.setObjectName("panel")
        tl = QVBoxLayout(tp); tl.setContentsMargins(1, 1, 1, 6); tl.setSpacing(0)
        bar = QHBoxLayout(); bar.setContentsMargins(12, 9, 12, 7); bar.setSpacing(8)
        h = QLabel("ARRANGEMENT"); h.setObjectName("h"); bar.addWidget(h); bar.addSpacing(10)
        self.l_bpm = QLabel(""); self.l_bpm.setObjectName("val"); bar.addWidget(self.l_bpm)
        bar.addStretch()
        lab = QLabel("Time signature"); lab.setObjectName("dim"); bar.addWidget(lab)
        self.c_meter = QComboBox(); self.c_meter.addItems(list(METERS))
        self.c_meter.setToolTip("Correct the time signature if Beat Foundry heard it wrong")
        self.c_meter.activated.connect(self._meter_changed); bar.addWidget(self.c_meter)
        self.b_half = self._btn("½ tempo", lambda: self.grid_edit("Half tempo", analysis.halve), "Count the song half as fast", tiny=True)
        self.b_double = self._btn("2× tempo", lambda: self.grid_edit("Double tempo", analysis.double), "Count the song twice as fast", tiny=True)
        self.b_dl = self._btn("◀ Beat 1", lambda: self.grid_edit("Move downbeat", lambda p: setattr(p, "downbeat", p.downbeat - 1 if p.downbeat > 0 else p.beats_per_bar - 1)), "Move the bar lines one beat earlier", tiny=True)
        self.b_dr = self._btn("Beat 1 ▶", lambda: self.grid_edit("Move downbeat", lambda p: setattr(p, "downbeat", p.downbeat + 1)), "Move the bar lines one beat later", tiny=True)
        self.b_re = self._btn("Listen again", self.reanalyze, "Re-run the automatic analysis and discard manual corrections", tiny=True)
        for b in (self.b_half, self.b_double, self.b_dl, self.b_dr, self.b_re):
            bar.addWidget(b)
        bar.addSpacing(10)
        self.b_zo = self._btn("−", lambda: self.timeline.zoom(1 / 1.4), "Zoom out (Ctrl+-)", tiny=True)
        self.b_zf = self._btn("Fit", lambda: self.timeline.fit(), "Show the whole song", tiny=True)
        self.b_zi = self._btn("+", lambda: self.timeline.zoom(1.4), "Zoom in (Ctrl++)", tiny=True)
        for b in (self.b_zo, self.b_zf, self.b_zi):
            bar.addWidget(b)
        tl.addLayout(bar)
        self.timeline = Timeline()
        self.timeline.seek.connect(self.seek)
        self.timeline.aboutToEdit.connect(self.push_undo)
        self.timeline.edited.connect(self._timeline_edited)
        self.timeline.viewChanged.connect(self._sync_scroll)
        self.timeline.importRequested.connect(self.import_audio)
        tl.addWidget(self.timeline, 1)
        self.hscroll = QScrollBar(Qt.Horizontal)
        self.hscroll.valueChanged.connect(lambda x: self.timeline.scroll_to(x / 100.0) if not self._syncing else None)
        self._syncing = False
        tl.addWidget(self.hscroll)
        self.progress = QProgressBar(); self.progress.setFixedHeight(4); self.progress.setVisible(False)
        tl.addWidget(self.progress)
        left.addWidget(tp, 1)

        # mixer panel
        mp = self.mixer_panel = QWidget(); mp.setObjectName("panel")
        ml = QVBoxLayout(mp); ml.setContentsMargins(12, 7, 12, 5); ml.setSpacing(2)
        mh = QHBoxLayout(); mh.setSpacing(8)
        h = QLabel("MIXER"); h.setObjectName("h"); mh.addWidget(h)
        self.b_mixer = QPushButton("Hide"); self.b_mixer.setObjectName("mini"); self.b_mixer.setFocusPolicy(Qt.NoFocus)
        self.b_mixer.setToolTip("Hide or show the mixer to give the arrangement more room (Ctrl+M)")
        self.b_mixer.clicked.connect(lambda: self.set_mixer_visible(not self.mixer_body.isVisible()))
        mh.addWidget(self.b_mixer); mh.addStretch()
        lab = QLabel("Play through"); lab.setObjectName("dim"); mh.addWidget(lab)
        self.c_out = DeviceCombo(); self.c_out.setMinimumWidth(250)
        self.c_out.setObjectName("mini")
        self.c_out.setToolTip("Where Beat Foundry plays: speakers, headphones, Bluetooth or an audio interface. "
                              "Open this list after connecting a new device.")
        self.c_out.setFocusPolicy(Qt.NoFocus)
        self.c_out.aboutToOpen.connect(lambda: self._fill_outputs(True))
        self.c_out.activated.connect(self._output_chosen)
        mh.addWidget(self.c_out)
        ml.addLayout(mh)
        row = QHBoxLayout(); row.setSpacing(2)
        self.strips = {}
        for key in CHANNELS:
            name = {"song": "Your take", "room": "Room", "keys": "Keys", "master": "Master"}.get(key) or INSTRUMENT_NAMES[key]
            color = theme.KEYS_COLOR if key == "keys" else theme.INST_COLORS.get(key, theme.TEXT)
            s = Strip(key, name, color)
            s.changed.connect(self._mixer_changed)
            s.pressed.connect(lambda: self.push_undo("Mixer"))
            self.strips[key] = s
            if key in ("kick", "room", "keys", "master"):
                sep = QFrame(); sep.setFixedWidth(1); sep.setObjectName("sep")
                row.addSpacing(6); row.addWidget(sep); row.addSpacing(6)
            row.addWidget(s)
        row.addStretch()
        self.mixer_body = QWidget(); self.mixer_body.setLayout(row); row.setContentsMargins(0, 0, 0, 0)
        ml.addWidget(self.mixer_body, 1)
        left.addWidget(mp)
        self.set_mixer_visible(str(self.settings.value("mixer_visible", "true")).lower() != "false")
        body.addLayout(left, 1)

        # drummer panel
        dp = QWidget(); dp.setObjectName("panel"); dp.setFixedWidth(312)
        outer = QVBoxLayout(dp); outer.setContentsMargins(1, 1, 1, 1)
        sa = QScrollArea(); sa.setWidgetResizable(True); sa.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        inner = QWidget(); inner.setObjectName("inner"); inner.setStyleSheet("#inner{background:transparent;}")
        sa.viewport().setObjectName("vp"); sa.viewport().setStyleSheet("#vp{background:transparent;}")
        col = QVBoxLayout(inner); col.setContentsMargins(15, 10, 15, 12); col.setSpacing(10)
        self.sections = {}

        def section(key, title):
            s = Section(title, str(self.settings.value("open_" + key, "true")).lower() != "false")
            s.toggled.connect(lambda on, key=key: self.settings.setValue("open_" + key, "true" if on else "false"))
            self.sections[key] = s
            col.addWidget(s)
            return s.body
        d = section("drummer", "YOUR DRUMMER")
        self.c_style = QComboBox()
        for name, dr in drummer.DRUMMERS.items():        # shown as "Drummer  ·  Band"; the name is the item's data
            self.c_style.addItem(f"{name}  ·  {dr['band']}", name)
        self.c_style.setMaxVisibleItems(22)
        self.c_style.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.c_style.setMinimumContentsLength(20)       # long names must not widen the panel
        self.c_style.view().setMinimumWidth(350)        # but the open list shows them in full
        self.c_style.setToolTip("Choose a drummer. The groove and the performance sliders change to play in their manner; adjust anything afterwards.")
        for i, (name, dr) in enumerate(drummer.DRUMMERS.items()):
            self.c_style.setItemData(i, dr["desc"], Qt.ToolTipRole)
        self.c_style.activated.connect(self._style_changed); d.addWidget(self.c_style)
        self.l_style = QLabel(""); self.l_style.setObjectName("dim"); self.l_style.setWordWrap(True); d.addWidget(self.l_style)
        pct = None
        self.knobs = {}
        spec = [
            ("intensity", "Intensity", "How hard the drummer plays overall", 0, 1, pct),
            ("complexity", "Complexity", "Simple and supportive, or busy and syncopated", 0, 1, pct),
            ("fills", "Fills", "How often the drummer plays fills and transitions", 0, 1, pct),
            ("ghost", "Ghost notes", "Quiet snare notes between the backbeats", 0, 1, pct),
            ("dynamics", "Follow my dynamics", "Play softer when you play softly and build when you build", 0, 1, pct),
            ("follow", "Follow my strumming", "Let the kick drum lock on to your strumming accents", 0, 1, pct),
            ("swing", "Swing", "Straight eighths at 0%, full triplet shuffle at 100%", 0, 1, pct),
            ("humanize", "Human feel", "Natural variation in timing and touch", 0, 1, pct),
            ("feel", "Backbeat placement", "Negative pushes the snare ahead, positive lays it back", -25, 25,
             lambda v: "on the beat" if abs(v) < 0.5 else (f"{abs(v):.0f} ms " + ("laid back" if v > 0 else "pushed"))),
        ]
        h = QLabel("PERFORMANCE"); h.setObjectName("h"); d.addSpacing(4); d.addWidget(h)
        for key, label, tip, lo, hi, fmt in spec:
            k = Knob(label, tip, lo, hi, fmt)
            k.changed.connect(lambda val, key=key: self._knob(key, val))
            k.pressed.connect(lambda key=key: self.push_undo("Adjust " + key))
            self.knobs[key] = k
            d.addWidget(k)
        self.c_end = QCheckBox("End together on my last strum")
        self.c_end.setToolTip("Finish with a crash on your final chord instead of playing on")
        self.c_end.clicked.connect(lambda c: self.edit("Ending", lambda p: setattr(p.drummer, "ending", c)))
        d.addWidget(self.c_end)
        self.b_take = QPushButton("Play it differently"); self.b_take.setObjectName("primary")
        self.b_take.setToolTip("Same settings, a fresh performance with different fills and variations")
        self.b_take.clicked.connect(lambda: self.edit("New take", lambda p: setattr(p.drummer, "seed", p.drummer.seed + 1)))
        d.addWidget(self.b_take)
        d = section("keys", "KEYBOARD PLAYER")
        self.c_keys_on = QCheckBox("Play keyboard along with the song")
        self.c_keys_on.setToolTip("A keyboard player follows your chords, tempo and dynamics")
        self.c_keys_on.clicked.connect(lambda c: self.edit("Keyboard on/off", lambda p: setattr(p.keys, "enabled", c)))
        d.addWidget(self.c_keys_on)
        self.c_keys_sound = QComboBox(); self.c_keys_sound.addItems(KEY_SOUNDS)
        self.c_keys_sound.setToolTip("The instrument the keyboard player uses")
        self.c_keys_sound.activated.connect(lambda _: self.edit("Keyboard sound", lambda p: setattr(p.keys, "sound", self.c_keys_sound.currentText())))
        self.c_keys_style = QComboBox(); self.c_keys_style.addItems(KEY_STYLES)
        self.c_keys_style.setToolTip("How the keyboard player plays the chords")
        self.c_keys_style.activated.connect(lambda _: self.edit("Keyboard style", lambda p: setattr(p.keys, "style", self.c_keys_style.currentText())))
        self.c_keys_reg = QComboBox(); self.c_keys_reg.addItems(["Low register", "Middle register", "High register"])
        self.c_keys_reg.setToolTip("Move the keyboard out of the way of your guitar or voice")
        self.c_keys_reg.activated.connect(lambda i: self.edit("Keyboard register", lambda p: setattr(p.keys, "register", i - 1)))
        d.addWidget(self.c_keys_sound); d.addWidget(self.c_keys_style); d.addWidget(self.c_keys_reg)
        self.key_knobs = {}
        for key, label, tip in (("intensity", "Presence", "How strongly the keyboard plays; it still follows your dynamics"),
                                ("busy", "Busyness", "Sparse and supportive, or active and rhythmic")):
            kn = Knob(label, tip)
            kn.changed.connect(lambda val, key=key: self._key_knob(key, val))
            kn.pressed.connect(lambda key=key: self.push_undo("Adjust keys " + key))
            self.key_knobs[key] = kn
            d.addWidget(kn)
        self.l_key = QLabel(""); self.l_key.setObjectName("dim"); self.l_key.setWordWrap(True); d.addWidget(self.l_key)
        d = section("kit", "DRUM KIT")
        self.c_kit = QComboBox(); self.c_kit.addItems(list(KITS)); self.c_kit.setMaxVisibleItems(20)
        self.c_kit.setToolTip("The sound of the drums. Each kit is tuned, damped and miked for its genre.")
        for i, (name, kd) in enumerate(KITS.items()):
            self.c_kit.setItemData(i, kd["desc"], Qt.ToolTipRole)
        self.c_kit.activated.connect(self._kit_chosen)
        d.addWidget(self.c_kit)
        self.l_kit = QLabel(""); self.l_kit.setObjectName("dim"); self.l_kit.setWordWrap(True); d.addWidget(self.l_kit)
        b = self._btn("Use my own samples", self.load_kit, "Use a folder of your own drum samples: kick.wav, snare.wav, hihat.wav, openhat.wav, ride.wav, crash.wav, tom1.wav, tom2.wav, floortom.wav, sidestick.wav. Several files per drum are rotated.", tiny=True)
        d.addWidget(b)
        self.kit_buttons = (b, self.c_kit)
        col.addStretch()
        sa.setWidget(inner); outer.addWidget(sa)
        body.addWidget(dp)
        v.addLayout(body, 1)

        self.status = QLabel("Import a recording to begin.")
        self.status.setContentsMargins(10, 0, 0, 0)
        self.statusBar().addWidget(self.status, 1)
        lab = QLabel("Theme")
        self.c_theme = QComboBox(); self.c_theme.setObjectName("mini"); self.c_theme.addItems(list(theme.THEMES))
        self.c_theme.setCurrentText(theme.CURRENT)
        self.c_theme.setToolTip("Colour theme for the whole application")
        self.c_theme.setFocusPolicy(Qt.NoFocus)
        self.c_theme.activated.connect(lambda _: self.set_theme(self.c_theme.currentText()))
        self.statusBar().addPermanentWidget(lab); self.statusBar().addPermanentWidget(self.c_theme)
        self.statusBar().addPermanentWidget(QLabel(f"v{__version__}"))
        self.statusBar().setSizeGripEnabled(False)

    def _btn(self, text, fn, tip="", tiny=False):
        b = QPushButton(text)
        b.clicked.connect(lambda: fn())
        b.setToolTip(tip)
        if tiny:
            b.setStyleSheet("padding:5px 9px;font-size:12px;")
        b.setFocusPolicy(Qt.NoFocus)
        return b

    def _shortcuts(self):
        for seq, fn in (("Space", self.toggle_play), ("Home", lambda: self.seek(0)),
                        ("Ctrl+I", self.import_audio), ("Ctrl+O", self.open_project),
                        ("Ctrl+S", self.save_project), ("Ctrl+Shift+S", lambda: self.save_project(True)),
                        ("Ctrl+E", self.export), ("Ctrl+P", self.show_pads),
                        ("Ctrl+M", lambda: self.set_mixer_visible(not self.mixer_body.isVisible())), ("Ctrl+Z", self.do_undo), ("Ctrl+Shift+Z", self.do_redo),
                        ("Ctrl+Y", self.do_redo), ("Ctrl+=", lambda: self.timeline.zoom(1.4)),
                        ("Ctrl++", lambda: self.timeline.zoom(1.4)), ("Ctrl+-", lambda: self.timeline.zoom(1 / 1.4)),
                        ("Ctrl+0", lambda: self.timeline.fit())):
            QShortcut(QKeySequence(seq), self, activated=fn)

    # ---- state -> UI ---------------------------------------------------------------
    def _refresh(self):
        p = self.project
        has = p is not None
        for w in (self.b_save, self.b_export, self.b_play, self.b_stop, self.b_start, self.c_meter,
                  self.b_half, self.b_double, self.b_dl, self.b_dr, self.b_re, self.b_zo, self.b_zf,
                  self.b_zi, self.c_style, self.c_end, self.b_take, self.b_rec, *self.knobs.values(),
                  *self.strips.values(), *self.kit_buttons, self.c_keys_on, self.c_keys_sound,
                  self.c_keys_style, self.c_keys_reg, *self.key_knobs.values()):
            w.setEnabled(has)
        self.b_undo.setEnabled(bool(self.undo)); self.b_redo.setEnabled(bool(self.redo))
        name = os.path.basename(self.path or (p.audio_path if p else "")) if has else ""
        self.setWindowTitle((name + ("*" if self.dirty else "") + "  ·  " if name else "") + APP_NAME)
        if not has:
            return
        d = p.drummer
        if d.style in drummer.DRUMMERS:
            self.c_style.setCurrentIndex(self.c_style.findData(d.style))
            self.l_style.setText(drummer.DRUMMERS[d.style]["desc"])
        else:                                   # a project saved with a version 1.0 style
            self.c_style.setCurrentIndex(-1)
            self.c_style.setPlaceholderText(d.style)
            self.l_style.setText(drummer.GROOVES.get(d.style, {}).get("desc", ""))
        kk = p.keys
        self.c_keys_on.setChecked(kk.enabled)
        self.c_keys_sound.setCurrentText(kk.sound); self.c_keys_style.setCurrentText(kk.style)
        self.c_keys_reg.setCurrentIndex(int(np.clip(kk.register, -1, 1)) + 1)
        for kname, w in self.key_knobs.items():
            w.set(getattr(kk, kname))
        for w in (self.c_keys_sound, self.c_keys_style, self.c_keys_reg, *self.key_knobs.values()):
            w.setEnabled(kk.enabled)
        self.l_key.setText((f"Heard the song in {p.key}. " if p.key else "") +
                           "Right-click the CHORDS lane to correct any chord.")
        self.sections["drummer"].set_summary(d.style)
        self.sections["keys"].set_summary(kk.sound if kk.enabled else "off")
        self.sections["kit"].set_summary("My samples" if p.kit_path else p.kit_name)
        self.pads.c_replace.setChecked(p.user_replace)
        self.pads.b_clear.setEnabled(bool(p.user_hits))
        for k, w in self.knobs.items():
            w.set(getattr(d, k))
        self.knobs["swing"].setEnabled(p.subdivision == 2)
        self.c_end.setChecked(d.ending)
        self.c_meter.setCurrentText(p.meter)
        self.l_bpm.setText(f"{p.bpm():.0f} BPM  ·  {p.meter}  ·  {p.n_bars} bars")
        for k, s in self.strips.items():
            s.bind(p.mixer[k])
        if p.kit_path:
            self.c_kit.setCurrentIndex(-1)
            self.c_kit.setPlaceholderText("My samples: " + self.kit.name)
            self.l_kit.setText("Playing your own samples. Pick a kit above to go back to the built-in sounds.")
        else:
            self.c_kit.setCurrentText(p.kit_name if p.kit_name in KITS else DEFAULT_KIT)
            self.l_kit.setText(KITS.get(p.kit_name, KITS[DEFAULT_KIT])["desc"])
        self._push_gains()
        self.timeline.update()

    def _push_gains(self):
        if self.project:
            self.player.gains = render.gains(self.project)
            self.player.master = render.db(self.project.mixer["master"].volume_db)

    def _sync_scroll(self):
        p = self.project
        if not p:
            return
        self._syncing = True
        vis = (self.timeline.width() - GUTTER) / self.timeline.pps
        self.hscroll.setRange(0, int(max(0, p.duration - vis * 0.9) * 100))
        self.hscroll.setPageStep(int(vis * 100))
        self.hscroll.setValue(int(self.timeline.t0 * 100))
        self._syncing = False

    def _tick(self):
        p = self.project
        self.meter.level = self.player.peak if self.player.playing else self.meter.level * 0.8
        self.meter.update()
        if not p:
            return
        t = self.player.time()
        if self.player.playing or abs(t - self.timeline.playhead) > 1e-3:
            self.timeline.set_playhead(t, follow=self.player.playing)
        self.l_time.setText(f"{int(t // 60)}:{t % 60:04.1f}")
        if p.n_bars:
            pos = float(p.time_to_pos(t)) - p.downbeat
            bar = int(np.floor(pos / p.beats_per_bar))
            beat = int(np.floor(pos - bar * p.beats_per_bar)) + 1
            if 0 <= bar < p.n_bars:
                from .model import SECTION_NAMES
                kind = p.sections[p.section_at_bar(bar)].kind if p.sections else "verse"
                self.l_pos.setText(f"Bar {bar + 1}  ·  Beat {beat}\n{SECTION_NAMES[kind]}")
            else:
                self.l_pos.setText("")
        playing = self.player.playing
        if self.recording and not playing:
            self.set_recording(False)
        if playing != getattr(self, "_was_playing", None):
            self._was_playing = playing
            self.b_play.setIcon(icon("pause" if playing else "play", theme.ON_ACCENT, 26))

    # ---- transport -----------------------------------------------------------------
    def toggle_play(self):
        if not self.project:
            return
        if not self.player.playing and self.player.pos >= self.player.length - SR // 10:
            self.player.seek(0)
        self.player.playing = not self.player.playing

    def stop(self):
        self.player.playing = False
        self.player.seek(0)

    def seek(self, t):
        self.player.seek(t)
        self.timeline.set_playhead(self.player.time())

    # ---- editing -------------------------------------------------------------------
    def push_undo(self, name="Edit"):
        if not self.project:
            return
        now = time.time()
        if name == self._last_undo[0] and now - self._last_undo[1] < 0.8 and name.startswith(("Adjust", "Mixer")):
            self._last_undo = (name, now)
            return
        self._last_undo = (name, now)
        self.undo.append(json.dumps(self.project.to_dict()))
        del self.undo[:-80]
        self.redo.clear()
        self.b_undo.setEnabled(True); self.b_redo.setEnabled(False)

    def edit(self, name, fn):
        if not self.project:
            return
        self.push_undo(name)
        fn(self.project)
        self._changed()

    def grid_edit(self, name, mutate):
        if not self.project or self.features is None:
            return
        self.push_undo(name)
        analysis.regrid(self.project, self.features, mutate)
        self._changed()

    def _changed(self, regen=True):
        self.dirty = True
        self._refresh()
        if regen:
            self.regen_timer.start(140)

    def _timeline_edited(self, grid):
        if grid:
            analysis.regrid(self.project, self.features, self.timeline.pending_grid)
        self._changed()

    def _knob(self, key, val):
        if self.project:
            setattr(self.project.drummer, key, float(val))
            self.dirty = True
            self.regen_timer.start(160)

    def _key_knob(self, key, val):
        if self.project:
            setattr(self.project.keys, key, float(val))
            self.dirty = True
            self.regen_timer.start(160)

    def _style_changed(self, _):
        s = self.c_style.currentData()
        if s not in drummer.DRUMMERS:
            return
        def apply(p):
            p.drummer.style = s
            for k, val in drummer.DRUMMERS[s]["knobs"].items():
                setattr(p.drummer, k, val)
        self.edit("Change drummer", apply)

    def _meter_changed(self, _):
        bpb, sub = METERS[self.c_meter.currentText()]
        def m(p):
            p.beats_per_bar, p.subdivision = bpb, sub
        self.grid_edit("Change time signature", m)

    def _mixer_changed(self):
        self.dirty = True
        self._push_gains()

    def _restore(self, blob):
        kit_was = (self.project.kit_path, self.project.kit_name)
        self.project = Project.from_dict(json.loads(blob))
        self.timeline.project = self.project
        if (self.project.kit_path, self.project.kit_name) != kit_was:
            self._apply_kit(quiet=True)
        self._changed()

    def do_undo(self):
        if self.undo and self.project:
            self.redo.append(json.dumps(self.project.to_dict()))
            self._restore(self.undo.pop())

    def do_redo(self):
        if self.redo and self.project:
            self.undo.append(json.dumps(self.project.to_dict()))
            self._restore(self.redo.pop())

    # ---- generation and rendering -----------------------------------------------------
    def regenerate(self):
        p = self.project
        if not p or self.song is None:
            return
        self.hits = drummer.generate(p)
        gen = [h for h in self.hits if not h.user]
        self.timeline.set_hits(render.hit_times(p, gen), gen)
        self.key_notes = keys.generate_keys(p)
        self.timeline.set_keys(*keys.key_times(p, self.key_notes), self.key_notes)
        if self._rendering:
            self._render_again = True
            return
        self._rendering = True
        self._render_token += 1
        self.timeline.busy_text = "Drummer is playing it through…"
        th = RenderThread(copy.deepcopy(p), list(self.hits), self.kit, len(self.song), self._render_token,
                          self.key_notes)
        th.done.connect(self._rendered)
        self._keep(th)
        th.start()

    def _rendered(self, stems, room, token):
        self._rendering = False
        self.stems, self.room = stems, room
        self.player.set_buffers(self.song, stems, room)
        self.timeline.busy_text = ""
        self.timeline.update()
        if self._render_again:
            self._render_again = False
            self.regenerate()

    def _keep(self, th):
        self._threads.append(th)
        th.finished.connect(lambda: self._threads.remove(th) if th in self._threads else None)

    # ---- files -----------------------------------------------------------------------
    def _confirm_discard(self):
        if not self.dirty or not self.project:
            return True
        r = QMessageBox.question(self, APP_NAME, "Save changes to this project first?",
                                 QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel)
        if r == QMessageBox.Save:
            return self.save_project()
        return r == QMessageBox.Discard

    def _dir(self):
        return self.settings.value("dir", os.path.expanduser("~"))

    def import_audio(self, path=None):
        if not self._confirm_discard():
            return
        if not path:
            path, _ = QFileDialog.getOpenFileName(self, "Import recording", self._dir(), AUDIO_FILTER)
        if path:
            self.settings.setValue("dir", os.path.dirname(path))
            self._load(path, None, "")

    def open_project(self, path=None):
        if not self._confirm_discard():
            return
        if not path:
            path, _ = QFileDialog.getOpenFileName(self, "Open project", self._dir(), PROJECT_FILTER)
        if not path:
            return
        try:
            p = Project.load(path)
        except Exception as e:
            QMessageBox.warning(self, APP_NAME, f"Could not open this project.\n\n{e}")
            return
        if not os.path.exists(p.audio_path):
            QMessageBox.information(self, APP_NAME, "The recording for this project has moved:\n"
                                    f"{p.audio_path}\n\nPlease locate it.")
            a, _ = QFileDialog.getOpenFileName(self, "Locate recording", os.path.dirname(path), AUDIO_FILTER)
            if not a:
                return
            p.audio_path = a
        self.settings.setValue("dir", os.path.dirname(path))
        self._load(p.audio_path, p, path)

    def reanalyze(self):
        if self.project and QMessageBox.question(
                self, APP_NAME, "Listen to the recording again and replace the tempo, bars and sections?\n"
                "Your drummer and mixer settings are kept.") == QMessageBox.Yes:
            self.push_undo("Listen again")
            keep = self.project
            QApplication.setOverrideCursor(Qt.WaitCursor)
            try:
                p, f = analysis.analyze(keep.audio_path, self.song)
            finally:
                QApplication.restoreOverrideCursor()
            self.features = f
            p.drummer, p.mixer, p.kit_path, p.kit_name = keep.drummer, keep.mixer, keep.kit_path, keep.kit_name
            p.user_replace, p.keys = keep.user_replace, keep.keys
            r = chords.detect_chords(p, f.y)
            p.chords, p.key = r["beats"], r["key"]
            self.project = self.timeline.project = p
            self._changed()

    def _load(self, audio, project, proj_path):
        self.player.playing = False
        self.progress.setVisible(True); self.progress.setValue(0)
        self.timeline.busy_text = "Listening…"
        self.timeline.update()
        self.b_import.setEnabled(False); self.b_open.setEnabled(False)
        th = LoadThread(audio, project)
        th.progress.connect(lambda v, t: (self.progress.setValue(v), self.status.setText(t + "…"),
                                          setattr(self.timeline, "busy_text", t + "…"), self.timeline.update()))
        th.done.connect(lambda song, p, f: self._loaded(song, p, f, proj_path))
        th.failed.connect(self._load_failed)
        self._keep(th)
        th.start()

    def _load_failed(self, msg):
        self.progress.setVisible(False)
        self.timeline.busy_text = ""
        self.timeline.update()
        self.b_import.setEnabled(True); self.b_open.setEnabled(True)
        self.status.setText("Import failed.")
        QMessageBox.warning(self, APP_NAME, "Beat Foundry could not read this recording.\n\n" + msg +
                            "\n\nWAV, MP3, FLAC, OGG, AIFF, M4A, AAC and WMA are supported. Protected (DRM) files such as .m4p cannot be opened.")

    def _loaded(self, song, p, f, proj_path):
        self.progress.setVisible(False)
        self.b_import.setEnabled(True); self.b_open.setEnabled(True)
        self.song, self.project, self.features = song, p, f
        self.path = proj_path
        self.dirty = not proj_path
        self.undo.clear(); self.redo.clear()
        self.stems = self.room = None
        self.hits = []
        self.project = p
        self._apply_kit(quiet=True)
        self.player.set_buffers(song, None, None)
        self.player.seek(0)
        self.timeline.project = p
        self.timeline.busy_text = ""
        self.timeline.set_song(song)
        self.timeline.set_hits([], [])
        self.timeline.fit()
        self._refresh()
        self.regenerate()
        kinds = len([s for s in p.sections if s.kind != "break"])
        self.status.setText(f"Heard {p.bpm():.0f} BPM in {p.meter}, {p.key or 'unknown key'}, {p.n_bars} bars, {kinds} sections. "
                            "Right-click the arrangement to correct anything. Press Space to play.")

    def save_project(self, save_as=False):
        if not self.project:
            return False
        path = self.path
        if save_as or not path:
            base = os.path.splitext(self.project.audio_path)[0] + ".bfproj"
            path, _ = QFileDialog.getSaveFileName(self, "Save project", base, PROJECT_FILTER)
            if not path:
                return False
            if not path.lower().endswith(".bfproj"):
                path += ".bfproj"
        try:
            self.project.save(path)
        except Exception as e:
            QMessageBox.warning(self, APP_NAME, f"Could not save the project.\n\n{e}")
            return False
        self.path, self.dirty = path, False
        self._refresh()
        self.status.setText("Saved " + path)
        return True

    def export(self):
        p = self.project
        if not p or self.stems is None or self._rendering:
            if p:
                self.status.setText("The drummer is still playing it through. Try again in a moment.")
            return
        name = os.path.splitext(os.path.basename(p.audio_path))[0]
        folder = self.settings.value("export_dir", os.path.join(os.path.dirname(p.audio_path), name + " - Beat Foundry"))
        dlg = ExportDialog(self, folder, name)
        if dlg.exec() != QDialog.Accepted:
            return
        folder, name = dlg.folder.text().strip(), (dlg.name.text().strip() or name)
        name = "".join(c for c in name if c not in '<>:"/\\|?*')
        self.progress.setVisible(True); self.progress.setValue(0)
        self.b_export.setEnabled(False)
        th = ExportThread((copy.deepcopy(p), self.song, self.stems, self.room, list(self.hits), folder, name),
                          dict(fmt=dlg.fmt.currentText(), mix=dlg.mix.isChecked(), drums=dlg.drums.isChecked(),
                               stem_files=dlg.stems.isChecked(), midi=dlg.midi.isChecked(),
                               room_decay=self.kit.room_decay, room_gain=self.kit.room_gain,
                               keys=dlg.keys.isChecked(), key_notes=list(self.key_notes)))
        th.progress.connect(lambda v, t: (self.progress.setValue(v), self.status.setText("Exporting: " + t)))
        def done(files):
            self.progress.setVisible(False); self.b_export.setEnabled(True)
            self.status.setText(f"Exported {len(files)} files to {folder}")
            QMessageBox.information(self, APP_NAME, f"Exported {len(files)} files to:\n{folder}")
        def failed(msg):
            self.progress.setVisible(False); self.b_export.setEnabled(True)
            QMessageBox.warning(self, APP_NAME, "Export failed.\n\n" + msg)
        th.done.connect(done); th.failed.connect(failed)
        self._keep(th)
        th.start()

    # ---- mixer size -------------------------------------------------------------------
    MIXER_OPEN, MIXER_CLOSED = 196, 42

    def set_mixer_visible(self, show):
        self.mixer_body.setVisible(show)
        self.mixer_panel.setFixedHeight(self.MIXER_OPEN if show else self.MIXER_CLOSED)
        self.b_mixer.setText("Hide" if show else "Show")
        self.settings.setValue("mixer_visible", "true" if show else "false")

    # ---- theme ------------------------------------------------------------------------
    def set_theme(self, name):
        name = theme.apply(name)
        self.settings.setValue("theme", name)
        QApplication.instance().setStyleSheet(theme.QSS)
        self.c_theme.setCurrentText(name)
        for b, kind in ((self.b_start, "start"), (self.b_stop, "stop")):
            b.setIcon(icon(kind))
        self._was_playing = None                    # redraws the play / pause icon in the new colours
        for key, s in self.strips.items():
            s.recolor(theme.KEYS_COLOR if key == "keys" else theme.INST_COLORS.get(key, theme.TEXT))
        self.timeline.update(); self.meter.update()
        for pad in self.pads.pads.values():
            pad.update()

    # ---- audio output -------------------------------------------------------------------
    SYSTEM_DEFAULT = "System default"

    def _fill_outputs(self, rescan):
        names = self.player.rescan() if rescan else self.player.output_devices()
        self.c_out.blockSignals(True)
        self.c_out.clear()
        self.c_out.addItem(self.SYSTEM_DEFAULT)
        self.c_out.addItems(names)
        self.c_out.setCurrentText(self.player.device if self.player.device in names else self.SYSTEM_DEFAULT)
        self.c_out.blockSignals(False)

    def _output_chosen(self, _):
        name = self.c_out.currentText()
        name = "" if name == self.SYSTEM_DEFAULT else name
        ok = self.player.open(name)
        self.settings.setValue("audio_device", self.player.device)
        self._fill_outputs(False)
        if self.player.stream is None:
            self.status.setText("Could not open an audio output: " + self.player.error)
        elif not ok:
            self.status.setText(self.player.error)
        else:
            self.status.setText("Playing through " + (self.player.device or "the system default output") + ".")

    # ---- pads, MIDI and recording ------------------------------------------------------
    def _build_pads(self):
        w = self.pads = PadWindow(self)
        w.padHit.connect(self._pad_hit)
        w.recordToggled.connect(self.set_recording)
        w.playToggled.connect(self.toggle_play)
        w.deviceChosen.connect(self._open_midi)
        w.refreshRequested.connect(lambda: self._refresh_midi(True))
        w.learnPicked.connect(lambda inst: setattr(self, "_learn_inst", inst))
        w.clearRequested.connect(lambda: self.edit("Erase my playing", lambda p: p.user_hits.clear()))
        w.optionsChanged.connect(self._pad_options)
        w.c_snap.setChecked(str(self.settings.value("snap", "true")).lower() != "false")
        w.set_note_labels(self.note_map)
        self._refresh_midi(True)

    def show_pads(self):
        self._refresh_midi(False)
        self.pads.show(); self.pads.raise_(); self.pads.activateWindow()

    def _refresh_midi(self, autoconnect):
        if not self.midi.available:
            self.pads.set_devices([], "", self.midi.error)
            return
        names = self.midi.ports()
        if self.midi.current not in names:
            self.midi.close()
            want = self.settings.value("midi_device", "")
            pick = want if want in names else (names[0] if names and autoconnect else "")
            if pick:
                self.midi.open(pick)
        self.pads.set_devices(names, self.midi.current, self.midi.error)

    def _open_midi(self, name):
        if name in self.midi.ports():
            self.midi.open(name)
            self.settings.setValue("midi_device", name)
        else:
            self.midi.close()
            self.settings.setValue("midi_device", "")
        self.pads.set_devices(self.midi.ports(), self.midi.current, self.midi.error)

    def _pad_options(self):
        self.settings.setValue("snap", "true" if self.pads.c_snap.isChecked() else "false")
        if self.project and self.project.user_replace != self.pads.c_replace.isChecked():
            v = self.pads.c_replace.isChecked()
            self.edit("Replace drummer", lambda p: setattr(p, "user_replace", v))

    def _midi_from_thread(self, note, vel):
        """Runs on the MIDI driver's thread: make the sound at once, then tell the UI."""
        t = self.player.now()
        inst = self.note_map.get(note)
        if inst and not self._learn_inst:
            self.player.trigger(inst, vel)
        self.midiNote.emit(note, vel, t)

    def _midi_note(self, note, vel, t):
        if self._learn_inst:
            inst, self._learn_inst = self._learn_inst, ""
            self.note_map[note] = inst
            self.settings.setValue("midi_map", json.dumps({str(k): v for k, v in self.note_map.items()}))
            self.pads.set_note_labels(self.note_map)
            self.pads.end_learn(f"MIDI note {note} now plays {INSTRUMENT_NAMES[inst]}.")
            self.player.trigger(inst, vel)
            self.pads.flash(inst)
            return
        inst = self.note_map.get(note)
        if inst:
            self.pads.flash(inst)
            self._capture(inst, vel, t)
        elif self.pads.isVisible():
            self.pads.l_midi.setText(f"MIDI note {note} is not assigned. Use \"Assign a pad\" to map it.")

    def _pad_hit(self, inst, vel):
        t = self.player.now()
        self.player.trigger(inst, vel)
        self.pads.flash(inst)
        self._capture(inst, vel, t)

    def _capture(self, inst, vel, t):
        p = self.project
        if not (self.recording and p and self.player.playing and len(p.beats) > 1):
            return
        pos = float(p.time_to_pos(t))
        if self.pads.c_snap.isChecked():
            step = 1.0 / p.steps_per_beat
            pos = round(pos / step) * step
        if not self._take_undo:
            self.push_undo("Record")
            self._take_undo = True
        p.user_hits.append([round(pos, 4), inst, round(float(vel), 3)])
        self._take_hits += 1
        self.dirty = True
        self.pads.b_clear.setEnabled(True)
        self.timeline.update()
        self.regen_timer.start(1200)      # re-render once there is a pause in the playing

    def set_recording(self, on):
        on = bool(on) and self.project is not None
        if on == self.recording:
            self._sync_rec()
            return
        self.recording = on
        if on:
            self._take_undo = False
            self._take_hits = 0
            self.player.playing = True
            self.status.setText("Recording. Play the pads, keys Q W E R / A S D F / Z X, or your MIDI controller.")
        else:
            if self._take_hits:
                self.status.setText(f"Recorded {self._take_hits} hits. Undo removes the whole take.")
                self._refresh()
                self.regen_timer.start(50)
        self._sync_rec()

    def _sync_rec(self):
        for b in (self.b_rec, self.pads.b_rec):
            b.blockSignals(True); b.setChecked(self.recording); b.blockSignals(False)
        self.pads.l_state.setText("Recording: everything you play is kept." if self.recording else
                                  "Play along, or press Record to keep what you play.")

    # ---- kits ------------------------------------------------------------------------
    def _apply_kit(self, quiet=False):
        """Load the kit the project asks for: the user's sample folder, or a built-in kit."""
        p = self.project
        found = []
        if p and p.kit_path and os.path.isdir(p.kit_path):
            self.kit, found = load_sample_kit(p.kit_path)
            if not found:
                if not quiet:
                    QMessageBox.information(self, APP_NAME, "No drum samples were recognised in that folder.\n\n"
                                            "Name the files after the drums: kick.wav, snare.wav, hihat.wav, openhat.wav, "
                                            "ride.wav, crash.wav, tom1.wav, tom2.wav, floortom.wav, sidestick.wav.")
                p.kit_path = ""
        if not found:
            if p:
                p.kit_path = ""
            self.kit = builtin_kit(p.kit_name if p else DEFAULT_KIT)
        self.player.kit = self.kit
        return found

    def _kit_chosen(self, _):
        name = self.c_kit.currentText()
        if not self.project or name not in KITS:
            return
        self.push_undo("Change kit")
        self.project.kit_name, self.project.kit_path = name, ""
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            self._apply_kit()
        finally:
            QApplication.restoreOverrideCursor()
        self._changed()
        self.status.setText(f"Kit: {name}. {KITS[name]['desc']}.")

    def load_kit(self):
        d = QFileDialog.getExistingDirectory(self, "Choose a folder of drum samples", self._dir())
        if not d or not self.project:
            return
        self.push_undo("Change kit")
        self.project.kit_path = d
        found = self._apply_kit()
        self._changed()
        if found:
            self.status.setText(f"Loaded {len(found)} of {len(INSTRUMENTS)} drums from your samples; the rest use the built-in kit.")

    # ---- window events -----------------------------------------------------------------
    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        urls = e.mimeData().urls()
        if urls:
            path = urls[0].toLocalFile()
            (self.open_project if path.lower().endswith(".bfproj") else self.import_audio)(path)

    def closeEvent(self, e):
        if not self._confirm_discard():
            e.ignore()
            return
        self.midi.close()
        self.pads.close()
        self.player.close()
        for th in list(self._threads):
            th.wait(3000)
        e.accept()


def main():
    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setStyle("Fusion")
    f = QFont()
    f.setFamilies(["Segoe UI", "SF Pro Text", "Helvetica Neue", "Inter", "Noto Sans", "DejaVu Sans"])
    f.setPointSizeF(9.5)
    app.setFont(f)
    theme.apply(QSettings("BeatFoundry", "BeatFoundry").value("theme", theme.DEFAULT_THEME))
    app.setStyleSheet(theme.QSS)
    ico = resource("icon.png")
    if os.path.exists(ico):
        app.setWindowIcon(QIcon(ico))
    w = MainWindow()
    w.show()
    for a in sys.argv[1:]:
        if os.path.exists(a):
            (w.open_project if a.lower().endswith(".bfproj") else w.import_audio)(a)
            break
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
