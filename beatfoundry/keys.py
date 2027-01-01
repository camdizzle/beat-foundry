"""The keyboard player: reads the song's chords and plays a part that follows
the same tempo map, sections and dynamics as the drummer.

Two halves: `generate_keys` decides which notes to play, `render_keys` turns
them into sound with one of the built-in synthesised instruments.
"""
from __future__ import annotations
from dataclasses import dataclass
import numpy as np
import scipy.signal as sig

from .model import Project, SR
from .chords import chord_tones
from .drummer import KIND_OFFSET, resolve


@dataclass
class Note:
    pos: float        # start, in beats on the recording's own grid
    dur: float        # length in beats
    midi: int
    vel: float
    dt: float = 0.0   # human timing offset in seconds


# hit positions (in beats) for comping, from sparse to busy
COMP = {
    "4/4": [[0, 2.5], [0, 1.5, 3], [0, 1.5, 2.5, 3.5], [0, 1, 1.5, 2.5, 3, 3.5]],
    "3/4": [[0], [0, 2], [0, 1.5, 2], [0, 1, 1.5, 2.5]],
    "12/8": [[0, 2], [0, 1 + 2 / 3, 3], [0, 1, 1 + 2 / 3, 3], [0, 2 / 3, 1, 2, 2 + 2 / 3, 3]],
    "6/8": [[0], [0, 1], [0, 2 / 3, 1], [0, 2 / 3, 1, 1 + 2 / 3]],
}


def _voicing(name, prev, centre, full):
    """Closed-position voicing near `centre`, moving as little as possible from `prev`."""
    pcs = chord_tones(name)
    if not pcs:
        return []
    best, best_cost = None, 1e9
    for inv in range(len(pcs)):
        order = pcs[inv:] + pcs[:inv]
        for base in (centre - 12, centre - 6, centre, centre + 6):
            notes, cur = [], base
            for pc in order:
                n = cur + ((pc - cur) % 12)
                notes.append(n)
                cur = n + 1
            mean = float(np.mean(notes))
            if abs(mean - centre) > 7:
                continue
            cost = abs(mean - centre) * 0.35
            if prev:
                m = min(len(prev), len(notes))
                cost += sum(abs(a - b) for a, b in zip(sorted(prev)[:m], notes[:m])) / m
            if cost < best_cost:
                best, best_cost = notes, cost
    notes = best or [centre + ((pc - centre) % 12) for pc in pcs]
    if full:
        notes = notes + [notes[0] + 12]
    return notes


def generate_keys(p: Project) -> list:
    k = p.keys
    if not k.enabled or not p.chords or p.n_bars == 0 or not p.sections:
        return []
    d = p.drummer
    rng = np.random.default_rng(d.seed + 77)
    bpb, spb = p.beats_per_bar, p.steps_per_beat
    _, groove = resolve(d.style)
    swing = max(d.swing, groove.get("swing", 0.0)) if p.subdivision == 2 else 0.0
    centre = 62 + 12 * int(k.register)
    nb = p.n_bars
    end_pos = round(float(p.time_to_pos(p.end_time)) * 2) / 2 if (d.ending and p.end_time > 0) else None
    secs = sorted(p.sections, key=lambda s: s.start_bar)
    notes: list = []
    prev = []
    last_chord = "N"

    def sw(pos):
        if not swing:
            return pos
        b, f = np.floor(pos), pos - np.floor(pos)
        s = swing / 6
        f = f * (0.5 + s) / 0.5 if f < 0.5 else (0.5 + s) + (f - 0.5) * (0.5 - s) / 0.5
        return float(b + f)

    held = None          # (chord, end position, [notes]) of the last sustained strike, so pads can tie over
    tie = k.sound in ("Warm Pad", "Strings", "Organ")

    def play(pos, dur, pitches, vel, I, roll=0.0):
        if end_pos is not None:
            if pos >= end_pos - 1e-6:
                return
            dur = min(dur, end_pos - pos)
        for j, n in enumerate(pitches):
            v = vel * (0.45 + 0.55 * I) * (1 + rng.normal(0, 0.06) * d.humanize) * (0.93 if j else 1.0)
            dt = rng.normal(0, 0.004) * d.humanize + j * roll
            notes.append(Note(sw(pos), max(0.1, dur), int(n), float(np.clip(v, 0.08, 1.0)), float(dt)))

    for si, sec in enumerate(secs):
        b0 = sec.start_bar
        b1 = secs[si + 1].start_bar if si + 1 < len(secs) else nb
        kind = sec.kind
        if kind == "break":
            continue
        for bar in range(b0, min(b1, nb)):
            bar_pos = p.downbeat + bar * bpb
            if end_pos is not None and bar_pos >= end_pos - 1e-6:
                break
            e = p.bar_energy[bar] if bar < len(p.bar_energy) else 0.5
            I = float(np.clip(k.intensity + KIND_OFFSET.get(kind, 0) + sec.intensity
                              + d.dynamics * (e - 0.5) * 0.6, 0.05, 1.0))
            full = I > 0.62
            # chord segments inside this bar: [(offset in beats, chord, length)]
            segs = []
            for b in range(bpb):
                c = p.chord_at(bar_pos + b)
                if segs and segs[-1][1] == c:
                    segs[-1][2] += 1
                else:
                    segs.append([b, c, 1])
            style = k.style
            if kind == "intro" and I < 0.45:
                style = "Sustained chords"
            lvl = int(np.clip(round(k.busy * 3 + (0.6 if kind in ("chorus", "solo") else 0)), 0, 3))

            def chord_notes(c):
                nonlocal prev, last_chord
                v = _voicing(c, prev, centre, full)
                if v:
                    prev, last_chord = v[:4], c
                return v

            def bass(c):
                pcs = chord_tones(c)
                return [36 + 12 * int(k.register) + pcs[0] % 12] if pcs else []

            if style in ("Sustained chords", "Gentle ballad"):
                for off, c, ln in segs:
                    v = chord_notes(c)
                    if not v:
                        continue
                    pos = bar_pos + off
                    if (style == "Sustained chords" and tie and held and held[0] == c
                            and abs(held[1] - pos) < 1e-6 and bar > b0 and held[1] - held[2][0].pos < 8 * bpb
                            and (end_pos is None or pos + ln <= end_pos)):
                        for nn in held[2]:           # same chord carries on: hold it, do not re-strike
                            nn.dur += ln
                        held = (c, pos + ln, held[2])
                        continue
                    first = len(notes)
                    play(pos, ln - 0.06, v, 0.62, I, roll=0.009)
                    if style == "Gentle ballad" or I > 0.5:
                        play(pos, ln - 0.06, bass(c), 0.6, I)
                    held = (c, pos + ln, notes[first:]) if len(notes) > first else None
                    if style == "Gentle ballad":
                        if k.busy > 0.3 and ln >= 3:
                            play(pos + 2, ln - 2 - 0.06, v[1:], 0.42, I, roll=0.012)
                        if k.busy > 0.6:
                            step = 0.5 if spb == 4 else 1 / 3
                            for j, q in enumerate(np.arange(step, ln - 1e-6, step)):
                                if abs(q - round(q)) > 1e-6:
                                    play(pos + q, step * 1.6, [v[(j * 2 + 1) % len(v)] + (12 if j % 4 == 3 else 0)], 0.36, I)
            elif style == "Rhythmic comping":
                hits = COMP[p.meter][lvl]
                for hi, q in enumerate(hits):
                    c = p.chord_at(bar_pos + q)
                    v = chord_notes(c)
                    if not v:
                        continue
                    nxt = hits[hi + 1] if hi + 1 < len(hits) else bpb
                    dur = min(nxt - q, 0.9) * (0.85 if q == 0 else 0.6)
                    play(bar_pos + q, dur, v, 0.7 if q == int(q) else 0.58, I, roll=0.004)
                    if q == 0 and I > 0.45:
                        play(bar_pos, 0.9, bass(c), 0.62, I)
            elif style == "Driving eighths":
                step = (1.0 if k.busy < 0.3 else 0.5) if spb == 4 else (1.0 if k.busy < 0.3 else 1 / 3)
                for q in np.arange(0, bpb - 1e-6, step):
                    c = p.chord_at(bar_pos + q)
                    v = chord_notes(c)
                    if not v:
                        continue
                    on = abs(q - round(q)) < 1e-6
                    play(bar_pos + q, step * 0.8, v, 0.68 if on else 0.5, I)
                    if on and int(round(q)) % 2 == 0 and I > 0.4:
                        play(bar_pos + q, 1.6, bass(c), 0.6, I)
            else:  # Arpeggios
                step = (0.25 if k.busy > 0.62 else 0.5) if spb == 4 else 1 / 3
                j = 0
                for q in np.arange(0, bpb - 1e-6, step):
                    c = p.chord_at(bar_pos + q)
                    if c != last_chord:
                        j = 0
                    v = chord_notes(c)
                    if not v:
                        continue
                    line = v + [v[0] + 12]
                    order = list(range(len(line))) + list(range(len(line) - 2, 0, -1))
                    on = abs(q - round(q)) < 1e-6
                    play(bar_pos + q, step * 1.9, [line[order[j % len(order)]]], 0.62 if on else 0.48, I)
                    if j == 0 or (on and int(round(q)) == 0):
                        play(bar_pos + q, min(bpb - q, 2.0), bass(c), 0.55, I)
                    j += 1

    if end_pos is not None and notes:
        c = p.chord_at(end_pos)
        if c == "N":
            c = last_chord
        v = _voicing(c, prev, centre, True)
        pcs = chord_tones(c)
        if v:
            dt = float(p.end_time - p.pos_to_time(end_pos))
            dt = dt if abs(dt) < 0.12 else 0.0
            for j, n in enumerate([36 + 12 * int(k.register) + pcs[0] % 12] + v):
                notes.append(Note(end_pos, 4.0, int(n), 0.6, dt + j * 0.012))
    notes.sort(key=lambda n: n.pos)
    return notes


# ---------------------------------------------------------------------------
# Sound

_tones = {}
_TABLE = 4096


def _hz(midi):
    return 440.0 * 2 ** ((midi - 69) / 12)


def _table(sound):
    key = ("table", sound)
    if key not in _tones:
        ph = np.arange(_TABLE) / _TABLE * 2 * np.pi
        rng = np.random.default_rng(5)
        t = np.zeros(_TABLE)
        if sound == "Organ":       # two cycles per table: sub-octave and fifth drawbars fit exactly
            for h, a in zip((1, 2, 3, 4, 6, 8, 10, 12, 16), (.7, 1, .6, .5, .25, .2, .1, .08, .05)):
                t += a * np.sin(h * ph)
        else:
            roll = 8.0 if sound == "Warm Pad" else 16.0
            for h in range(1, 33):
                t += np.sin(h * ph + rng.random() * 6.28) / h * np.exp(-h / roll)
        _tones[key] = (t / np.abs(t).max()).astype(np.float32)
    return _tones[key]


def _sustained(sound, midi, n):
    """Steady tone of at least n samples (organ, pad, strings)."""
    key = (sound, midi)
    if key not in _tones or len(_tones[key]) < n:
        n2 = int(n * 1.3) + SR
        f = _hz(midi)
        t = np.arange(n2) / SR
        tab = _table(sound)
        rng = np.random.default_rng(midi)
        if sound == "Organ":
            idx = ((f / 2 * t) * _TABLE).astype(np.int64) % _TABLE
            x = tab[idx] * 0.5
        else:
            cents = (-7, 0, 7) if sound == "Warm Pad" else (-5, 0, 5)
            vib = 0.0 if sound == "Warm Pad" else 0.0028 * np.sin(2 * np.pi * 5.2 * t + rng.random() * 6) / (2 * np.pi * 5.2) * f * 2 * np.pi
            x = np.zeros(n2, np.float32)
            for c in cents:
                ph = f * 2 ** (c / 1200) * t + rng.random() + vib / (2 * np.pi)
                x += tab[(ph * _TABLE).astype(np.int64) % _TABLE]
            x *= 0.22
        _tones[key] = x.astype(np.float32)
    return _tones[key]


def _struck(sound, midi):
    """Decaying tone (electric and acoustic piano): returns (hard, soft) layers."""
    key = (sound, midi)
    if key not in _tones:
        f = _hz(midi)
        out = []
        if sound == "Electric Piano":
            n = int(5.0 * SR)
            t = np.arange(n) / SR
            tau = float(np.clip(2.2 * (110 / f) ** 0.3, 0.8, 3.0))
            for layer in (1.0, 0.25):
                index = (0.5 + 2.4 * layer) * np.exp(-t / 0.45) + 0.22
                x = np.sin(2 * np.pi * f * t + index * np.sin(2 * np.pi * f * t))
                x += 0.10 * layer * np.sin(2 * np.pi * f * 6.98 * t) * np.exp(-t / 0.07)
                x *= np.exp(-t / tau)
                out.append((x * 0.5).astype(np.float32))
        else:
            n = int(6.0 * SR)
            t = np.arange(n) / SR
            rng = np.random.default_rng(midi)
            tau0 = float(np.clip(3.2 * (130 / f) ** 0.4, 0.6, 5.0))
            B = 0.00035 * (f / 261.6) ** 1.1
            N = int(max(3, min(16, 9500 / f)))
            for layer in (1.0, 0.3):
                x = np.zeros(n)
                for h in range(1, N + 1):
                    fh = h * f * np.sqrt(1 + B * h * h)
                    amp = 1 / h ** (1.05 + 0.8 * (1 - layer))
                    tau = tau0 / (1 + 0.22 * h)
                    env = 0.72 * np.exp(-t / tau) + 0.28 * np.exp(-t / (3.2 * tau))
                    for det in (1 - 0.00035, 1 + 0.00035):
                        x += 0.5 * amp * env * np.sin(2 * np.pi * fh * det * t + rng.random() * 6.28)
                hammer = rng.standard_normal(n) * np.exp(-t / 0.006) * 0.25 * layer
                x += sig.sosfilt(sig.butter(2, [800, 5000], "bandpass", fs=SR, output="sos"), hammer)
                a = int(0.002 * SR)
                x[:a] *= np.linspace(0, 1, a)
                out.append((x / (np.abs(x).max() + 1e-9) * 0.5).astype(np.float32))
        _tones[key] = tuple(out)
    return _tones[key]


ENVELOPES = {"Organ": (0.006, 0.05), "Warm Pad": (0.32, 0.9), "Strings": (0.13, 0.4),
             "Electric Piano": (0.0, 0.16), "Acoustic Piano": (0.0, 0.2)}
LEVEL = {"Organ": 0.5, "Warm Pad": 0.58, "Strings": 0.6, "Electric Piano": 0.8, "Acoustic Piano": 1.2}


def key_times(p: Project, notes) -> tuple:
    """(start seconds, end seconds) arrays for the notes."""
    if not notes:
        return np.zeros(0), np.zeros(0)
    pos = np.array([n.pos for n in notes])
    dur = np.array([n.dur for n in notes])
    dt = np.array([n.dt for n in notes])
    return p.pos_to_time(pos) + dt, p.pos_to_time(pos + dur) + dt


def render_keys(p: Project, notes, n: int) -> np.ndarray:
    """Stereo float32 (n, 2) of the keyboard part."""
    out = np.zeros((n, 2), np.float32)
    if not notes:
        return out
    sound = p.keys.sound if p.keys.sound in ENVELOPES else "Electric Piano"
    attack, release = ENVELOPES[sound]
    struck = sound in ("Electric Piano", "Acoustic Piano")
    t0, t1 = key_times(p, notes)
    mono = np.zeros(n, np.float32)
    rel = int(release * SR)
    att = int(attack * SR)
    for note, a, b in zip(notes, t0, t1):
        s = int(round(a * SR))
        if s >= n or s < 0:
            continue
        ln = max(int((b - a) * SR), 64) + rel
        if struck:
            hard, soft = _struck(sound, note.midi)
            ln = min(ln, len(hard))
            w = min(1.0, note.vel * 1.2)
            x = (w * hard[:ln] + (1 - w) * soft[:ln]) * note.vel ** 1.3
        else:
            x = _sustained(sound, note.midi, ln)[:ln] * (note.vel ** 1.1)
            if att > 1:
                k = min(att, ln)
                x[:k] *= np.linspace(0, 1, k, dtype=np.float32)
        x = np.array(x, np.float32)
        r = min(rel, ln)
        x[-r:] *= np.linspace(1, 0, r, dtype=np.float32) ** 2
        x = x[: n - s]
        mono[s:s + len(x)] += x
    mono *= 0.48 * LEVEL[sound]
    t = np.arange(n, dtype=np.float32) / SR
    if sound == "Electric Piano":        # gentle stereo tremolo
        m = 0.16 * np.sin(2 * np.pi * 4.6 * t)
        out[:, 0], out[:, 1] = mono * (1 + m), mono * (1 - m)
    elif sound == "Organ":               # rotary speaker
        m = np.sin(2 * np.pi * 6.3 * t)
        out[:, 0], out[:, 1] = mono * (1 + 0.13 * m), mono * (1 - 0.13 * m)
    elif sound in ("Warm Pad", "Strings"):
        d = int(0.011 * SR)
        out[:, 0] = mono
        out[d:, 1] = mono[:-d]
    else:
        out[:, 0] = out[:, 1] = mono
    from .render import _room_ir
    ir = _room_ir(0.3)
    wet = np.stack([sig.fftconvolve(mono, ir[:, c])[:n] for c in (0, 1)], axis=1)
    return (out + 0.16 * wet).astype(np.float32)
