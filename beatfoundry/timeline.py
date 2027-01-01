"""The interactive waveform and arrangement editor."""
from __future__ import annotations
import numpy as np
from PySide6.QtCore import Qt, Signal, QPointF, QRectF
from PySide6.QtGui import QPainter, QColor, QPen, QPolygonF, QFont, QBrush, QLinearGradient, QAction
from PySide6.QtWidgets import QWidget, QMenu

from . import theme
from .model import (INSTRUMENTS, INSTRUMENT_NAMES, SECTION_TYPES, SECTION_NAMES, Section, SR)
from . import chords as chordlib

GUTTER = 84
RULER_H = 30
SEC_H = 36
WAVE_H = 104
CHORD_H = 24
KEYS_H = 44
ROW_H = 16
PAD = 8
PEAK_RATE = 100


class Timeline(QWidget):
    seek = Signal(float)
    aboutToEdit = Signal(str)       # fired before the project is modified (for undo)
    edited = Signal(bool)           # fired after; True if the beat grid changed
    viewChanged = Signal()
    importRequested = Signal()

    def __init__(self):
        super().__init__()
        self.project = None
        self.pk_max = self.pk_min = None
        self.hit_t = np.zeros(0)
        self.hit_i = np.zeros(0, int)
        self.hit_v = np.zeros(0)
        self.pps = 40.0          # pixels per second
        self.t0 = 0.0            # time at the left edge
        self.playhead = 0.0
        self.busy_text = ""
        self._drag = None
        self._hover_bound = -1
        self.setMouseTracking(True)
        self.setAcceptDrops(False)
        self.key_t0 = np.zeros(0); self.key_t1 = np.zeros(0)
        self.key_m = np.zeros(0, int); self.key_v = np.zeros(0)
        self.setMinimumHeight(RULER_H + SEC_H + CHORD_H + 48 + 9 * len(INSTRUMENTS) + 26 + PAD * 3)
        self.setFocusPolicy(Qt.StrongFocus)

    # ---- data --------------------------------------------------------------
    def set_song(self, song):
        if song is None:
            self.pk_max = self.pk_min = None
            return
        mono = song.mean(axis=1)
        hop = SR // PEAK_RATE
        n = len(mono) // hop
        m = mono[: n * hop].reshape(n, hop)
        self.pk_max, self.pk_min = m.max(axis=1), m.min(axis=1)
        s = max(np.abs(self.pk_max).max(), np.abs(self.pk_min).max(), 1e-6)
        self.pk_max, self.pk_min = self.pk_max / s, self.pk_min / s

    def set_hits(self, times, hits):
        self.hit_t = np.asarray(times)
        self.hit_i = np.array([INSTRUMENTS.index(h.inst) for h in hits], int)
        self.hit_v = np.array([h.vel for h in hits])
        self.update()

    def set_keys(self, t0, t1, notes):
        self.key_t0, self.key_t1 = np.asarray(t0), np.asarray(t1)
        self.key_m = np.array([n.midi for n in notes], int)
        self.key_v = np.array([n.vel for n in notes])
        self.update()

    def fit(self):
        if self.project and self.project.duration > 0:
            self.pps = max(4.0, (self.width() - GUTTER - 10) / self.project.duration)
            self.t0 = 0.0
            self.viewChanged.emit()
            self.update()

    def zoom(self, factor, anchor_x=None):
        if not self.project:
            return
        x = anchor_x if anchor_x is not None else (self.width() + GUTTER) / 2
        t = self.x_to_t(x)
        lo = max(2.0, (self.width() - GUTTER - 10) / max(self.project.duration, 1) * 0.9)
        self.pps = float(np.clip(self.pps * factor, lo, 600))
        self.t0 = t - (x - GUTTER) / self.pps
        self._clamp()

    def scroll_to(self, t0):
        self.t0 = t0
        self._clamp()

    def _clamp(self):
        dur = self.project.duration if self.project else 0
        self.t0 = float(np.clip(self.t0, 0, max(0, dur - (self.width() - GUTTER) / self.pps * 0.9)))
        self.viewChanged.emit()
        self.update()

    def t_to_x(self, t):
        return GUTTER + (t - self.t0) * self.pps

    def x_to_t(self, x):
        return self.t0 + (x - GUTTER) / self.pps

    def set_playhead(self, t, follow=False):
        self.playhead = t
        if follow:
            vis = (self.width() - GUTTER) / self.pps
            if t > self.t0 + vis * 0.9 or t < self.t0:
                self.scroll_to(t - vis * 0.1)
        self.update()

    # ---- layout --------------------------------------------------------------
    def _lanes(self):
        """Lane rectangles. The waveform, drum rows and keyboard lane share whatever
        height is left after the fixed lanes, so nothing is ever pushed off the bottom."""
        W, H = self.width(), self.height()
        y = 0
        ruler = QRectF(0, y, W, RULER_H); y += RULER_H
        sec = QRectF(0, y + 2, W, SEC_H - 4); y += SEC_H
        chord = QRectF(0, y + 1, W, CHORD_H - 3); y += CHORD_H + PAD
        rest = max(120.0, H - y - PAD * 2 - 4)
        kh = float(np.clip(rest * 0.11, 24, KEYS_H))
        wh = float(np.clip(rest * 0.30, 44, 190))
        dh = rest - kh - wh
        wave = QRectF(0, y, W, wh); y += wh + PAD
        drums = QRectF(0, y, W, dh); y += dh + PAD
        keys = QRectF(0, y, W, kh)
        return ruler, sec, wave, drums, chord, keys

    def _sec_range(self, i):
        p = self.project
        a = p.sections[i].start_bar
        b = p.sections[i + 1].start_bar if i + 1 < len(p.sections) else p.n_bars
        return a, b

    # ---- painting ------------------------------------------------------------
    def paintEvent(self, _):
        g = QPainter(self)
        g.setRenderHint(QPainter.Antialiasing)
        g.fillRect(self.rect(), QColor(theme.BG))
        p = self.project
        if p is None:
            self._paint_empty(g)
            return
        ruler, sec, wave, drums, chord_r, keys_r = self._lanes()
        bottom = keys_r.bottom()
        W = self.width()
        row_h = drums.height() / len(INSTRUMENTS)
        g.fillRect(QRectF(GUTTER, wave.top(), W, wave.height()), QColor(theme.WAVE_BG))
        for r in range(len(INSTRUMENTS)):
            g.fillRect(QRectF(GUTTER, drums.top() + r * row_h, W, row_h),
                       QColor(theme.LANE_A if r % 2 else theme.LANE_B))
        g.fillRect(QRectF(GUTTER, keys_r.top(), W, keys_r.height()), QColor(theme.KEYS_BG))
        g.setClipRect(QRectF(GUTTER, 0, W - GUTTER, self.height()))
        beats = np.asarray(p.beats)
        bpb = p.beats_per_bar
        vis0, vis1 = self.t0, self.x_to_t(W)

        # bar and beat lines
        nb = p.n_bars
        bar_t = beats[p.downbeat: p.downbeat + (nb + 1) * bpb: bpb]
        bar_px = (np.median(np.diff(bar_t)) * self.pps) if len(bar_t) > 1 else 100
        step = 1
        while bar_px * step < 34:
            step *= 2
        if bar_px / bpb >= 9:
            g.setPen(QPen(QColor(255, 255, 255, 14), 1))
            for t in beats[(beats >= vis0) & (beats <= vis1)]:
                x = self.t_to_x(t)
                g.drawLine(QPointF(x, chord_r.bottom() + 4), QPointF(x, bottom))
        f = QFont(self.font()); f.setPointSizeF(8.5); g.setFont(f)
        for b, t in enumerate(bar_t):
            if t < vis0 - 5 or t > vis1:
                continue
            x = self.t_to_x(t)
            major = b % step == 0
            g.setPen(QPen(QColor(255, 255, 255, 40 if major else 18), 1))
            g.drawLine(QPointF(x, RULER_H - (9 if major else 5)), QPointF(x, bottom))
            if major and b < nb:
                g.setPen(QColor(theme.DIM))
                g.drawText(QPointF(x + 4, 13), str(b + 1))
            ov = p.bar_overrides.get(str(b))
            if ov and b < nb:
                x1 = self.t_to_x(bar_t[b + 1])
                if ov == "fill":
                    g.setPen(Qt.NoPen); g.setBrush(QColor(theme.ACCENT))
                    g.drawRoundedRect(QRectF(x + 3, 17, min(26, x1 - x - 6), 10), 3, 3)
                    g.setPen(QColor(theme.ON_ACCENT)); ff = QFont(f); ff.setPointSizeF(6.5); ff.setBold(True)
                    g.setFont(ff); g.drawText(QRectF(x + 3, 17, min(26, x1 - x - 6), 10), Qt.AlignCenter, "FILL")
                    g.setFont(f)
                else:
                    g.fillRect(QRectF(x, drums.top(), x1 - x, drums.height()), QBrush(QColor(0, 0, 0, 120), Qt.BDiagPattern))
                    g.fillRect(QRectF(x, drums.top(), x1 - x, drums.height()), QColor(0, 0, 0, 90))

        # sections
        fb = QFont(self.font()); fb.setPointSizeF(9.5); fb.setBold(True)
        for i, s in enumerate(p.sections):
            a, b = self._sec_range(i)
            if b <= a:
                continue
            x0, x1 = self.t_to_x(p.bar_time(a)), self.t_to_x(p.bar_time(b))
            if x1 < GUTTER or x0 > W:
                continue
            col = QColor(theme.SECTION_COLORS[s.kind])
            r = QRectF(x0 + 1, sec.top(), x1 - x0 - 2, sec.height())
            grad = QLinearGradient(r.topLeft(), r.bottomLeft())
            grad.setColorAt(0, col.lighter(112)); grad.setColorAt(1, col.darker(118))
            g.setPen(Qt.NoPen); g.setBrush(grad)
            g.drawRoundedRect(r, 6, 6)
            if r.width() > 30:
                g.setFont(fb)
                g.setPen(QColor(theme.ON_SECTION) if s.kind != "break" else QColor(theme.DIM))
                label = SECTION_NAMES[s.kind]
                extra = f"  {b - a} bars" if r.width() > 130 else ""
                if s.intensity > 0.01:
                    extra += "  ▲"
                elif s.intensity < -0.01:
                    extra += "  ▼"
                g.drawText(r.adjusted(9, 0, -4, 0), Qt.AlignVCenter | Qt.AlignLeft, label + extra)
            # tint the waveform lane under this section
            if theme.WAVE_TINT:
                tint = QColor(col); tint.setAlpha(theme.WAVE_TINT)
                g.fillRect(QRectF(x0, wave.top(), x1 - x0, wave.height()), tint)
            if i == self._hover_bound and i > 0:
                g.setPen(QPen(QColor(theme.TEXT), 2))
                g.drawLine(QPointF(x0, sec.top() - 2), QPointF(x0, bottom))

        # chords
        if p.chords:
            fc = QFont(self.font()); fc.setPointSizeF(8.5); fc.setBold(True); g.setFont(fc)
            for i0, name, ln in chordlib.segments(p.chords):
                if name == "N" or i0 + ln >= len(beats):
                    continue
                x0, x1 = self.t_to_x(beats[i0]), self.t_to_x(beats[i0 + ln])
                if x1 < GUTTER or x0 > W:
                    continue
                r = QRectF(x0 + 1, chord_r.top(), x1 - x0 - 2, chord_r.height())
                g.setPen(QPen(QColor(theme.KEYS_COLOR).darker(160), 1)); g.setBrush(QColor(theme.CHORD_BG))
                g.drawRoundedRect(r, 4, 4)
                if r.width() > 22:
                    g.setPen(QColor(theme.KEYS_COLOR))
                    g.drawText(r.adjusted(6, 0, -2, 0), Qt.AlignVCenter | Qt.AlignLeft, name)

        # keyboard notes (a small piano roll)
        if len(self.key_t0):
            m = (self.key_t1 >= vis0) & (self.key_t0 <= vis1)
            lo, hi = 34, 88
            g.setPen(Qt.NoPen)
            for a, b, mid, v in zip(self.key_t0[m], self.key_t1[m], self.key_m[m], self.key_v[m]):
                col = QColor(theme.KEYS_COLOR); col.setAlphaF(0.4 + 0.6 * v)
                yy = keys_r.bottom() - 3 - (np.clip(mid, lo, hi) - lo) / (hi - lo) * (keys_r.height() - 6)
                g.setBrush(col)
                g.drawRect(QRectF(self.t_to_x(a), yy - 1.2, max(2.0, (b - a) * self.pps - 1), 2.4))

        # waveform: one colour (theme), or coloured by section
        if self.pk_max is not None:
            poly = self._wave_poly(wave)
            if poly is not None and theme.WAVE:
                g.setPen(Qt.NoPen); g.setBrush(QColor(theme.WAVE))
                g.drawPolygon(poly)
            elif poly is not None:
                for i, s in enumerate(p.sections):
                    a, b = self._sec_range(i)
                    x0 = self.t_to_x(p.bar_time(a)) if i else GUTTER - 1
                    x1 = self.t_to_x(p.bar_time(b)) if i + 1 < len(p.sections) else W + 1
                    if x1 < GUTTER or x0 > W:
                        continue
                    g.save()
                    g.setClipRect(QRectF(max(x0, GUTTER), wave.top(), x1 - max(x0, GUTTER), wave.height()), Qt.IntersectClip)
                    col = QColor(theme.SECTION_COLORS[s.kind]) if s.kind != "break" else QColor(theme.DIM)
                    g.setPen(Qt.NoPen); g.setBrush(col)
                    g.drawPolygon(poly)
                    g.restore()

        # drum hits
        if len(self.hit_t):
            m = (self.hit_t >= vis0 - 0.2) & (self.hit_t <= vis1)
            g.setPen(Qt.NoPen)
            w = float(np.clip(self.pps * 0.035, 2.0, 7.0))
            for t, i, v in zip(self.hit_t[m], self.hit_i[m], self.hit_v[m]):
                col = QColor(theme.INST_COLORS[INSTRUMENTS[i]])
                col.setAlphaF(0.45 + 0.55 * v)
                h = (row_h - 4) * (0.35 + 0.65 * v)
                y = drums.top() + i * row_h + (row_h - h) / 2
                g.setBrush(col)
                g.drawRoundedRect(QRectF(self.t_to_x(t), y, w, h), 1.2, 1.2)

        # notes the user played in: brighter, outlined
        if p.user_hits:
            w = float(np.clip(self.pps * 0.035, 3.0, 8.0))
            for pos, inst, v in p.user_hits:
                tt = float(p.pos_to_time(pos))
                if tt < vis0 - 0.2 or tt > vis1:
                    continue
                i = INSTRUMENTS.index(inst)
                h = (row_h - 3) * (0.45 + 0.55 * v)
                y = drums.top() + i * row_h + (row_h - h) / 2
                g.setPen(QPen(QColor("#ffffff"), 1)); g.setBrush(QColor(theme.INST_COLORS[inst]).lighter(125))
                g.drawRoundedRect(QRectF(self.t_to_x(tt), y, w, h), 1.5, 1.5)

        # song end marker
        if p.end_time > 0 and p.drummer.ending:
            x = self.t_to_x(p.end_time)
            g.setPen(QPen(QColor(theme.TEXT), 1, Qt.DashLine))
            g.drawLine(QPointF(x, chord_r.bottom()), QPointF(x, bottom))
            g.setPen(QColor(theme.DIM)); g.setFont(f)
            g.drawText(QPointF(x + 4, wave.top() + 12), "END")

        # playhead
        x = self.t_to_x(self.playhead)
        g.setPen(QPen(QColor(theme.ACCENT_HI), 1.6))
        g.drawLine(QPointF(x, 6), QPointF(x, bottom))
        g.setPen(Qt.NoPen); g.setBrush(QColor(theme.ACCENT_HI))
        g.drawPolygon(QPolygonF([QPointF(x - 6, 0), QPointF(x + 6, 0), QPointF(x, 9)]))

        # fixed gutter with lane names
        g.setClipping(False)
        g.fillRect(QRectF(0, 0, GUTTER, self.height()), QColor(theme.BG))
        g.setPen(QPen(QColor(theme.LINE), 1))
        g.drawLine(QPointF(GUTTER - 0.5, 0), QPointF(GUTTER - 0.5, self.height()))
        fh = QFont(self.font()); fh.setPointSizeF(7.5); fh.setBold(True)
        fh.setLetterSpacing(QFont.AbsoluteSpacing, 1.2)
        g.setFont(fh); g.setPen(QColor(theme.DIM))
        g.drawText(QRectF(10, ruler.top(), GUTTER, RULER_H), Qt.AlignVCenter, "BARS")
        g.drawText(QRectF(10, sec.top(), GUTTER, sec.height()), Qt.AlignVCenter, "SECTIONS")
        g.drawText(QRectF(10, wave.top(), GUTTER, wave.height()), Qt.AlignVCenter, "YOUR TAKE")
        g.drawText(QRectF(10, chord_r.top(), GUTTER, chord_r.height()), Qt.AlignVCenter, "CHORDS")
        g.drawText(QRectF(10, keys_r.top(), GUTTER, keys_r.height()), Qt.AlignVCenter, "KEYS")
        fl = QFont(self.font()); fl.setPointSizeF(8 if row_h >= 13 else 7)
        g.setFont(fl)
        for r, inst in enumerate(INSTRUMENTS):
            y = drums.top() + r * row_h
            g.setPen(Qt.NoPen); g.setBrush(QColor(theme.INST_COLORS[inst]))
            g.drawEllipse(QPointF(14, y + row_h / 2), 3, 3)
            g.setPen(QColor(theme.TEXT))
            g.drawText(QRectF(23, y, GUTTER - 24, row_h), Qt.AlignVCenter, INSTRUMENT_NAMES[inst])
        if self.busy_text:
            g.setPen(QColor(theme.ACCENT_HI)); g.setFont(f)
            g.drawText(QRectF(GUTTER, bottom - 18, W - GUTTER - 10, 16), Qt.AlignRight, self.busy_text)

    def _wave_poly(self, wave):
        w = int(self.width() - GUTTER)
        if w < 2:
            return None
        n = len(self.pk_max)
        ts = self.t0 + np.arange(w + 1) / self.pps
        idx = np.clip((ts * PEAK_RATE).astype(int), 0, n - 1)
        mx = np.maximum.reduceat(self.pk_max, idx)[:-1]
        mn = np.minimum.reduceat(self.pk_min, idx)[:-1]
        out = ts[:-1] * PEAK_RATE >= n
        mx[out] = 0; mn[out] = 0
        mid, amp = wave.center().y(), wave.height() / 2 - 4
        xs = GUTTER + np.arange(w)
        top = mid - np.maximum(mx, 0.004) * amp
        bot = mid - np.minimum(mn, -0.004) * amp
        pts = [QPointF(float(x), float(y)) for x, y in zip(xs, top)]
        pts += [QPointF(float(x), float(y)) for x, y in zip(xs[::-1], bot[::-1])]
        return QPolygonF(pts)

    def _paint_empty(self, g):
        r = QRectF(self.rect()).adjusted(24, 24, -24, -24)
        g.setPen(QPen(QColor(theme.LINE), 2, Qt.DashLine)); g.setBrush(QColor(theme.PANEL))
        g.drawRoundedRect(r, 16, 16)
        f = QFont(self.font()); f.setPointSizeF(19); f.setBold(True); g.setFont(f)
        g.setPen(QColor(theme.TEXT))
        g.drawText(r.adjusted(0, -34, 0, -34), Qt.AlignCenter, self.busy_text or "Drop your recording here")
        f.setPointSizeF(10.5); f.setBold(False); g.setFont(f); g.setPen(QColor(theme.DIM))
        if not self.busy_text:
            g.drawText(r.adjusted(0, 26, 0, 26), Qt.AlignCenter,
                       "Guitar and vocals in WAV, MP3, FLAC, M4A or OGG.  Beat Foundry listens, then plays along.\n"
                       "Or click anywhere to browse.")

    # ---- interaction -----------------------------------------------------------
    def _bound_at(self, pos):
        p = self.project
        sec = self._lanes()[1]
        if not p or not sec.adjusted(0, -3, 0, 3).contains(pos):
            return -1
        for i in range(1, len(p.sections)):
            if abs(self.t_to_x(p.bar_time(p.sections[i].start_bar)) - pos.x()) <= 5:
                return i
        return -1

    def mousePressEvent(self, e):
        p = self.project
        if p is None:
            if e.button() == Qt.LeftButton:
                self.importRequested.emit()
            return
        if e.button() != Qt.LeftButton or e.position().x() < GUTTER:
            return
        i = self._bound_at(e.position())
        if i > 0:
            self._drag = ("bound", i, p.sections[i].start_bar, False)
        else:
            self._drag = ("seek",)
            self.seek.emit(max(0.0, self.x_to_t(e.position().x())))

    def mouseMoveEvent(self, e):
        p = self.project
        if p is None:
            self.setCursor(Qt.PointingHandCursor)
            return
        if self._drag and self._drag[0] == "seek":
            self.seek.emit(float(np.clip(self.x_to_t(e.position().x()), 0, p.duration)))
        elif self._drag and self._drag[0] == "bound":
            _, i, orig, started = self._drag
            bar = int(round((float(p.time_to_pos(self.x_to_t(e.position().x()))) - p.downbeat) / p.beats_per_bar))
            lo = p.sections[i - 1].start_bar + 1
            hi = (p.sections[i + 1].start_bar - 1) if i + 1 < len(p.sections) else p.n_bars - 1
            bar = int(np.clip(bar, lo, max(lo, hi)))
            if bar != p.sections[i].start_bar:
                if not started:
                    self.aboutToEdit.emit("Move section")
                    self._drag = ("bound", i, orig, True)
                p.sections[i].start_bar = bar
                self.update()
        else:
            i = self._bound_at(e.position())
            if i != self._hover_bound:
                self._hover_bound = i
                self.update()
            self.setCursor(Qt.SizeHorCursor if i > 0 else Qt.ArrowCursor)

    def mouseReleaseEvent(self, e):
        if self._drag and self._drag[0] == "bound" and self._drag[3]:
            self.edited.emit(False)
        self._drag = None

    def wheelEvent(self, e):
        if self.project is None:
            return
        d = e.angleDelta()
        if e.modifiers() & Qt.ControlModifier:
            self.zoom(1.2 if d.y() > 0 else 1 / 1.2, e.position().x())
        else:
            delta = d.x() if abs(d.x()) > abs(d.y()) else d.y()
            self.scroll_to(self.t0 - delta / self.pps * 0.8)

    def resizeEvent(self, e):
        if self.project:
            self._clamp()

    def contextMenuEvent(self, e):
        p = self.project
        if p is None or e.pos().x() < GUTTER or p.n_bars == 0:
            return
        t = self.x_to_t(e.pos().x())
        bar = int(np.clip(p.time_to_bar(t), 0, p.n_bars - 1))
        si = p.section_at_bar(bar)
        s = p.sections[si]
        m = QMenu(self)
        chord_lane = self._lanes()[4].adjusted(0, -2, 0, 4).contains(e.pos())
        here = p.chord_at(float(p.time_to_pos(t))) if p.chords else "N"
        title = m.addAction(f"Bar {bar + 1}  ·  {SECTION_NAMES[s.kind]}" + (f"  ·  {here}" if here != "N" else ""))
        title.setEnabled(False)
        m.addSeparator()
        if p.chords:
            target = m if chord_lane else m.addMenu("Chords")
            b_lo = p.downbeat + bar * p.beats_per_bar
            b_hi = b_lo + p.beats_per_bar
            beat_i = int(np.clip(np.floor(float(p.time_to_pos(t)) + 1e-6), b_lo, b_hi - 1))
            self._chord_menu(target.addMenu(f"Chord for bar {bar + 1}"), lambda c: self._set_chords(range(b_lo, b_hi), c))
            self._chord_menu(target.addMenu("Chord from this beat to the end of the bar"),
                             lambda c: self._set_chords(range(beat_i, b_hi), c))
            if here != "N":
                self._chord_menu(target.addMenu(f"Change every {here} in the song to"),
                                 lambda c: self._set_chords([i for i, x in enumerate(p.chords) if x == here], c))
            if chord_lane:
                m.exec(e.globalPos())
                return
            m.addSeparator()
        sub = m.addMenu("Change section to")
        for k in SECTION_TYPES:
            a = sub.addAction(SECTION_NAMES[k]); a.setCheckable(True); a.setChecked(k == s.kind)
            a.triggered.connect(lambda _=False, k=k: self._do("Change section", lambda: setattr(s, "kind", k)))
        a = m.addAction(f"Start a new section at bar {bar + 1}")
        a.setEnabled(bar != s.start_bar)
        a.triggered.connect(lambda: self._do("Split section", lambda: p.sections.insert(
            si + 1, Section("chorus" if s.kind == "verse" else "verse", bar))))
        a = m.addAction("Merge with previous section")
        a.setEnabled(si > 0)
        a.triggered.connect(lambda: self._do("Merge sections", lambda: p.sections.pop(si)))
        sub = m.addMenu("Play this section")
        for name, v in (("Much softer", -0.3), ("Softer", -0.15), ("As the song suggests", 0.0),
                        ("Harder", 0.15), ("Much harder", 0.3)):
            a = sub.addAction(name); a.setCheckable(True); a.setChecked(abs(s.intensity - v) < 0.01)
            a.triggered.connect(lambda _=False, v=v: self._do("Section intensity", lambda: setattr(s, "intensity", v)))
        a = m.addAction("Fill at the end of this section"); a.setCheckable(True); a.setChecked(s.fill)
        a.triggered.connect(lambda c: self._do("Section fill", lambda: setattr(s, "fill", c)))
        m.addSeparator()
        ov = p.bar_overrides.get(str(bar))
        a = m.addAction("Add a fill in this bar"); a.setCheckable(True); a.setChecked(ov == "fill")
        a.triggered.connect(lambda c: self._do("Bar fill", lambda: self._override(bar, "fill" if c else None)))
        a = m.addAction("Drums rest in this bar"); a.setCheckable(True); a.setChecked(ov == "tacet")
        a.triggered.connect(lambda c: self._do("Bar rest", lambda: self._override(bar, "tacet" if c else None)))
        lo, hi = p.downbeat + bar * p.beats_per_bar, p.downbeat + (bar + 1) * p.beats_per_bar
        mine = [h for h in p.user_hits if lo - 1e-6 <= h[0] < hi - 1e-6]
        a = m.addAction("Erase what I played in this bar"); a.setEnabled(bool(mine))
        a.triggered.connect(lambda: self._do("Erase my playing", lambda: p.user_hits.__setitem__(
            slice(None), [h for h in p.user_hits if not (lo - 1e-6 <= h[0] < hi - 1e-6)])))
        m.addSeparator()
        beat = int(np.clip(round(float(p.time_to_pos(t))), 0, len(p.beats) - 2))
        a = m.addAction("Beat 1 of the bar is here")
        a.setToolTip("Moves the bar lines so the nearest beat becomes a downbeat")
        def move(q):
            d = (beat - q.downbeat) % q.beats_per_bar
            d = d - q.beats_per_bar if d > q.beats_per_bar / 2 else d
            q.downbeat = q.downbeat + d if q.downbeat + d >= 0 else q.downbeat + d + q.beats_per_bar
        a.triggered.connect(lambda: self._grid(move))
        a = m.addAction("The song ends here")
        a.triggered.connect(lambda: self._do("Set ending", lambda: setattr(p, "end_time", float(t))))
        m.exec(e.globalPos())

    def _chord_menu(self, menu, apply):
        p = self.project
        for c in chordlib.diatonic_chords(p.key):
            menu.addAction(c).triggered.connect(lambda _=False, c=c: apply(c))
        menu.addSeparator()
        other = menu.addMenu("Other chords")
        for root in chordlib.NOTES:
            sub = other.addMenu(root)
            for q in chordlib.QUALITIES:
                sub.addAction(root + q).triggered.connect(lambda _=False, c=root + q: apply(c))
        menu.addSeparator()
        menu.addAction("No chord (keyboard rests)").triggered.connect(lambda: apply("N"))

    def _set_chords(self, indices, chord):
        p = self.project
        self.aboutToEdit.emit("Change chord")
        for i in indices:
            if 0 <= i < len(p.chords):
                p.chords[i] = chord
        self.edited.emit(False)
        self.update()

    def _override(self, bar, v):
        if v is None:
            self.project.bar_overrides.pop(str(bar), None)
        else:
            self.project.bar_overrides[str(bar)] = v

    def _do(self, name, fn):
        self.aboutToEdit.emit(name)
        fn()
        self.edited.emit(False)
        self.update()

    def _grid(self, mutate):
        self.aboutToEdit.emit("Move downbeat")
        self.pending_grid = mutate
        self.edited.emit(True)
