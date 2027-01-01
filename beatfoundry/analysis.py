"""Listening: tempo map, meter, downbeats, song structure and dynamics.

The beat grid is a list of beat *times*, not a single BPM, so the drummer
follows the performer's natural pushes and pulls.
"""
from __future__ import annotations
import numpy as np
import librosa
import scipy.signal
from scipy.cluster.hierarchy import linkage, fcluster

from .model import Project, Section, SR

SR_A = 22050
HOP = 256
W_CHROMA, W_TIMBRE, W_ENERGY, W_CHORD = 1.2, 0.3, 1.0, 1.2   # section features when chords are known
ONSET_LAG = 0.012    # onset-strength peaks trail the true attack by about this much
BEAT_CENTRE = 0.006  # aim between the first string of a strum and its centre


class Features:
    """Per-frame features kept in memory so the grid can be edited quickly."""

    def __init__(self, song: np.ndarray, progress=None):
        say = progress or (lambda *_: None)
        say(5, "Listening to the recording")
        y = librosa.resample(song.mean(axis=1), orig_sr=SR, target_sr=SR_A)
        self.y = y
        self.duration = len(song) / SR
        say(15, "Finding strums and accents")
        self.oenv = librosa.onset.onset_strength(y=y, sr=SR_A, hop_length=HOP)
        self.low = librosa.onset.onset_strength(y=y, sr=SR_A, hop_length=HOP,
                                                n_mels=24, fmax=260)
        self.rms = librosa.feature.rms(y=y, frame_length=2048, hop_length=HOP)[0]
        say(30, "Hearing the chords")
        S = np.abs(librosa.stft(y, n_fft=4096, hop_length=HOP * 4)) ** 2
        self.chroma = librosa.feature.chroma_stft(S=S, sr=SR_A)
        mel = librosa.feature.melspectrogram(S=S, sr=SR_A, n_mels=48)
        self.mfcc = librosa.feature.mfcc(S=librosa.power_to_db(mel), n_mfcc=13)

    def frame(self, t):
        return np.clip((np.asarray(t) * SR_A / HOP).astype(int), 0, len(self.oenv) - 1)

    def frame4(self, t):
        return np.clip((np.asarray(t) * SR_A / (HOP * 4)).astype(int), 0, self.chroma.shape[1] - 1)

    def music_bounds(self):
        thr = self.rms.max() * 0.04
        idx = np.nonzero(self.rms > thr)[0]
        if len(idx) == 0:
            return 0.0, self.duration
        return idx[0] * HOP / SR_A, min(self.duration, (idx[-1] + 1) * HOP / SR_A)


# --------------------------------------------------------------------------
def track_beats(f: Features) -> np.ndarray:
    tempo, bf = librosa.beat.beat_track(onset_envelope=f.oenv, sr=SR_A,
                                        hop_length=HOP, tightness=100, trim=True)
    if len(bf) < 8:   # nothing rhythmic found: fall back to a steady 100 BPM grid
        return np.arange(0.0, f.duration + 3.0, 0.6)
    # sub-frame refinement: parabolic peak of the onset envelope near each beat
    t = []
    for b in bf:
        lo, hi = max(1, b - 2), min(len(f.oenv) - 1, b + 3)
        k = lo + int(np.argmax(f.oenv[lo:hi]))
        a, c, d = f.oenv[k - 1], f.oenv[k], f.oenv[min(k + 1, len(f.oenv) - 1)]
        den = a - 2 * c + d
        off = 0.5 * (a - d) / den if abs(den) > 1e-9 else 0.0
        strong = c > 0.5 * np.median(f.oenv[bf])
        t.append(((k + np.clip(off, -0.5, 0.5)) if strong else b) * HOP / SR_A)
    t = np.array(t) - ONSET_LAG - BEAT_CENTRE
    # a drummer keeps time smoothly: remove frame jitter but keep tempo drift
    if len(t) >= 9:
        sm = scipy.signal.savgol_filter(t, 9, 2)
        sm[:2], sm[-2:] = t[:2], t[-2:]
        t = sm
    t = np.maximum.accumulate(t)
    # sanity-check the tempo octave for strummed material
    bpm = 60 / np.median(np.diff(t))
    if bpm > 175:
        e = [f.oenv[f.frame(t[p::2])].mean() for p in (0, 1)]
        t = t[int(np.argmax(e))::2]
    elif bpm < 55:
        t = double_beats(t)
    return extend_beats(t, f.duration)


def extend_beats(t: np.ndarray, duration: float) -> np.ndarray:
    """Extrapolate the grid to cover the whole file plus one spare bar."""
    t = list(map(float, t))
    ib = float(np.median(np.diff(t[:8])))
    while t[0] - ib >= 0:
        t.insert(0, t[0] - ib)
    ie = float(np.median(np.diff(t[-8:])))
    while t[-1] < duration + 8 * ie:
        t.append(t[-1] + ie)
    return np.array(t)


def double_beats(t):
    t = np.asarray(t, float)
    out = np.empty(len(t) * 2 - 1)
    out[0::2] = t
    out[1::2] = (t[:-1] + t[1:]) / 2
    return out


def _z(x):
    s = x.std()
    return (x - x.mean()) / s if s > 1e-9 else x * 0


def detect_meter(f: Features, beats: np.ndarray):
    """Return (beats_per_bar, subdivision, downbeat_phase)."""
    start, end = f.music_bounds()
    sel = np.nonzero((beats >= start - 0.05) & (beats < end))[0]
    if len(sel) < 16:
        return 4, 2, 0
    i0 = sel[0]
    b = beats[sel]
    # chord-change novelty per beat: chords change on bar lines
    fr = f.frame4(b)
    ch = np.stack([f.chroma[:, fr[i]:max(fr[i] + 1, fr[i + 1])].mean(axis=1)
                   for i in range(len(b) - 1)], axis=1)
    ch = ch / (np.linalg.norm(ch, axis=0, keepdims=True) + 1e-9)
    nov = np.concatenate([[0], 1 - (ch[:, 1:] * ch[:, :-1]).sum(axis=0)])
    fo = f.frame(b[:-1] + ONSET_LAG)
    low = np.maximum(f.low[fo], f.low[np.minimum(fo + 1, len(f.low) - 1)])
    acc = np.maximum(f.oenv[fo], f.oenv[np.minimum(fo + 1, len(f.oenv) - 1)])
    feat = _z(nov) + 0.5 * _z(low) + 0.3 * _z(acc)

    def phase(m):
        sc = [feat[p::m].mean() for p in range(m)]
        return float(np.max(sc)), int(np.argmax(sc))

    def ac(lag):
        return float(np.corrcoef(feat[:-lag], feat[lag:])[0, 1]) if len(feat) > lag + 4 else 0.0

    (s3, p3), (s4, p4) = phase(3), phase(4)
    score3 = s3 + 0.5 * (ac(3) + ac(6))
    score4 = s4 + 0.5 * (ac(4) + ac(8))
    m, p = (3, p3) if score3 > score4 + 0.15 else (4, p4)

    # triplet / shuffle feel: are the in-between strums at 2/3 instead of 1/2?
    ib = np.diff(b)
    def at(frac):
        k = f.frame(b[:-1] + frac * ib + ONSET_LAG)
        return np.max([f.oenv[np.clip(k + d, 0, len(f.oenv) - 1)] for d in (-1, 0, 1)], axis=0).mean()
    half, third = at(0.5), max(at(2 / 3), at(1 / 3))
    sub = 3 if third > 1.35 * half else 2
    if m == 3 and sub == 3:
        sub = 2
    return m, sub, (i0 + p) % m


def choose_downbeat(f: Features, beats: np.ndarray, m: int, phase: int) -> int:
    start, _ = f.music_bounds()
    ib = float(np.median(np.diff(beats)))
    cands = [i for i in range(phase % m, len(beats), m)]
    for i in cands:
        if beats[i] >= start - 0.3 * ib:
            return i
    return cands[0] if cands else 0


# --------------------------------------------------------------------------
def bar_features(p: Project, f: Features):
    """Fill in per-bar loudness and strum accents after any grid change."""
    n = p.n_bars
    beats = np.asarray(p.beats)
    spb = p.steps_per_beat
    steps = p.beats_per_bar * spb
    db = np.full(n, -80.0)
    acc = []
    for b in range(n):
        i = p.downbeat + b * p.beats_per_bar
        t0, t1 = beats[i], beats[i + p.beats_per_bar]
        a, z = f.frame(t0), max(f.frame(t0) + 1, f.frame(t1))
        db[b] = 20 * np.log10(np.sqrt(np.mean(f.rms[a:z] ** 2)) + 1e-6)
        pos = i + np.arange(steps) / spb
        k = f.frame(np.interp(pos, np.arange(len(beats)), beats) + ONSET_LAG)
        o = np.maximum(f.oenv[k], f.oenv[np.minimum(k + 1, len(f.oenv) - 1)])
        acc.append([round(float(v), 3) for v in o / (o.max() + 1e-9)])
    active = db > db.max() - 32
    if active.any():
        lo, hi = np.percentile(db[active], [10, 95])
        e = np.clip((db - lo) / max(hi - lo, 3.0), 0, 1)
    else:
        e = np.zeros(n)
    e[~active] = 0
    p.bar_energy = [round(float(v), 3) for v in e]
    p.accents = acc
    return db, active


def find_end(f: Features) -> float:
    start, end = f.music_bounds()
    thr = 0.3 * np.percentile(f.oenv, 98)
    pk, _ = scipy.signal.find_peaks(f.oenv, height=thr, distance=4)
    pk = pk[pk * HOP / SR_A <= end]
    return float(pk[-1] * HOP / SR_A - ONSET_LAG) if len(pk) else end


def detect_sections(p: Project, f: Features) -> list:
    db, active = bar_features(p, f)
    n = p.n_bars
    if n == 0:
        return [Section("verse", 0)]
    idx = np.nonzero(active)[0]
    if len(idx) == 0:
        return [Section("verse", 0)]
    a0, a1 = int(idx[0]), int(idx[-1]) + 1
    if p.end_time > 0:   # the ring-out after the final strum is not a section
        a1 = max(a0 + 1, min(a1, p.time_to_bar(p.end_time - 0.05) + 1))
    beats = np.asarray(p.beats)
    feats = []
    for b in range(a0, a1):
        i = p.downbeat + b * p.beats_per_bar
        s, e = f.frame4(beats[i]), max(f.frame4(beats[i]) + 1, f.frame4(beats[i + p.beats_per_bar]))
        c = f.chroma[:, s:e].mean(axis=1)
        feats.append((c / (np.linalg.norm(c) + 1e-9), f.mfcc[1:, s:e].mean(axis=1)))
    C = np.array([x[0] for x in feats])
    M = np.array([x[1] for x in feats])
    M = (M - M.mean(0)) / (M.std(0) + 1e-9)
    E = _z(db[a0:a1])[:, None]
    F = np.hstack([C * 1.5, M * 0.25, E * 0.6])
    H = _chord_bars(p, a0, a1)
    if H is not None:          # the chords say where the song changes far more reliably than tone does
        F = np.hstack([C * W_CHROMA, M * W_TIMBRE, E * W_ENERGY, H * W_CHORD])
    nb = len(F)
    bounds = [0]
    if nb >= 12:
        D = np.linalg.norm(F[:, None] - F[None], axis=2)
        L = 4
        nov = np.zeros(nb)
        for i in range(2, nb - 1):
            lo, hi = max(0, i - L), min(nb, i + L)
            pre, post = slice(lo, i), slice(i, hi)
            nov[i] = D[pre, post].mean() - 0.5 * (D[pre, pre].mean() + D[post, post].mean())
        if nov.max() > 1e-6:
            pk, _ = scipy.signal.find_peaks(nov, distance=4, prominence=0.25 * nov.max(),
                                            height=0.3 * nov.max())
            bounds += [int(k) for k in pk if 4 <= k <= nb - 4]
    bounds.append(nb)
    segs = [(bounds[i], bounds[i + 1]) for i in range(len(bounds) - 1)]
    means = np.array([F[s:e].mean(0) for s, e in segs])
    energy = np.array([np.mean(p.bar_energy[a0 + s:a0 + e]) for s, e in segs])
    if len(segs) > 1:
        Z = linkage(means, "average")
        lab = fcluster(Z, 0.35 * Z[:, 2].max(), "distance")
        if Z[:, 2].max() < 0.35:
            lab = np.ones(len(segs), int)
    else:
        lab = np.ones(1, int)
    kinds = _label(lab, energy, segs)
    segs, kinds = _merge_same(segs, kinds, lab)
    out = []
    if a0 > 0:
        out.append(Section("break", 0, fill=False))
    for (s, e), k in zip(segs, kinds):
        if out and out[-1].kind == k and k != "verse" and k != "chorus":
            continue
        out.append(Section(k, a0 + s))
    if a1 < n:
        out.append(Section("break", a1, fill=False))
    return out


def _chord_bars(p: Project, a0: int, a1: int):
    """Per bar, how much of each chord (12 roots x major/minor) is played. None if chords are unknown."""
    if len(p.chords) != len(p.beats) - 1:
        return None
    from .chords import NOTES
    H = np.zeros((a1 - a0, 24))
    for b in range(a0, a1):
        i = p.downbeat + b * p.beats_per_bar
        for c in p.chords[i:i + p.beats_per_bar]:
            if c == "N":
                continue
            root = max((n for n in NOTES if c.startswith(n)), key=len)
            q = c[len(root):]
            H[b - a0, NOTES.index(root) + (12 if q in ("m", "m7") else 0)] += 1
    n = np.linalg.norm(H, axis=1, keepdims=True)
    return H / np.maximum(n, 1e-9)


def _merge_same(segs, kinds, lab):
    """Neighbouring segments of the same material are one section."""
    out_s, out_k, prev = [], [], None
    for (s, e), k, l in zip(segs, kinds, lab):
        if out_s and l == prev and k == out_k[-1] and (e - out_s[-1][0]) <= 48:
            out_s[-1] = (out_s[-1][0], e)
        else:
            out_s.append((s, e)); out_k.append(k)
        prev = l
    return out_s, out_k


def _label(lab, energy, segs):
    ids = list(dict.fromkeys(lab))
    stats = {c: (np.mean(energy[lab == c]), int((lab == c).sum()),
                 sum(e - s for (s, e), l in zip(segs, lab) if l == c)) for c in ids}
    kinds = ["verse"] * len(lab)
    if len(ids) == 1:
        return kinds
    # chorus: the loudest material, preferring something that comes back
    rep = [c for c in ids if stats[c][1] >= 2] or ids
    chorus = max(rep, key=lambda c: stats[c][0])
    total = sum(e - s for s, e in segs)
    if stats[chorus][2] > 0.6 * total:
        # one kind of material fills most of the song: that is the verse (the home groove),
        # and the passage the song keeps leaving it for is the chorus
        others = [c for c in ids if c != chorus]
        again = [c for c in others if stats[c][1] >= 2]
        verse0 = chorus
        chorus = max(again or others, key=lambda c: (stats[c][1], stats[c][0]))
        rest = [c for c in ids if c not in (chorus, verse0)]
        kinds = []
        first_ch = next(i for i, l in enumerate(lab) if l == chorus)
        for i, l in enumerate(lab):
            if l == chorus:
                kinds.append("chorus")
            elif l == verse0:
                kinds.append("verse")
            elif i == 0:
                kinds.append("intro")
            elif i == len(lab) - 1:
                kinds.append("outro")
            else:
                kinds.append("bridge" if i > first_ch else "prechorus")
        return kinds
    rest = [c for c in ids if c != chorus]
    verse = max(rest, key=lambda c: stats[c][2])
    if stats[verse][0] > stats[chorus][0] + 0.05:
        chorus, verse = verse, chorus
    first_ch = next(i for i, l in enumerate(lab) if l == chorus)
    for i, l in enumerate(lab):
        if l == chorus:
            kinds[i] = "chorus"
        elif l == verse:
            kinds[i] = "verse"
        elif i == 0:
            kinds[i] = "intro"
        elif i == len(lab) - 1:
            kinds[i] = "outro"
        elif i > first_ch:
            kinds[i] = "bridge"
        else:
            kinds[i] = "prechorus" if i + 1 < len(lab) and lab[i + 1] == chorus else "verse"
    n0 = segs[0][1] - segs[0][0]
    if kinds[0] == "verse" and n0 <= 4 and len(lab) > 2:
        kinds[0] = "intro"
    return kinds


# --------------------------------------------------------------------------
def analyze(path: str, song: np.ndarray, progress=None) -> tuple:
    """Full analysis. Returns (Project, Features)."""
    say = progress or (lambda *_: None)
    f = Features(song, say)
    p = Project(audio_path=path, duration=f.duration)
    rms = float(np.sqrt(np.mean(song ** 2)) + 1e-9)
    peak = float(np.abs(song).max() + 1e-9)
    p.song_gain = float(min(0.1 / rms, 0.9 / peak))   # about -20 dBFS RMS
    say(45, "Following your tempo")
    beats = track_beats(f)
    say(65, "Working out the time signature")
    m, sub, phase = detect_meter(f, beats)
    p.beats = [round(float(b), 4) for b in beats]
    p.beats_per_bar, p.subdivision = m, sub
    p.downbeat = choose_downbeat(f, beats, m, phase)
    p.end_time = find_end(f)
    say(68, "Hearing the chords")
    from . import chords as chordlib
    try:
        r = chordlib.detect_chords(p, f.y, lambda v, t: say(68 + int(v * 0.2), t))
        p.chords, p.key = r["beats"], r["key"]
    except Exception:                       # never let chord trouble stop the drummer
        p.chords, p.key = [], ""
    say(90, "Mapping verses and choruses")
    p.sections = detect_sections(p, f)
    say(100, "Done")
    return p, f


# ---- grid edits (used by the editor) --------------------------------------
def regrid(p: Project, f: Features, mutate):
    """Apply a beat-grid change while keeping sections at the same moments in time."""
    times = [p.bar_time(s.start_bar) for s in p.sections]
    ov = {p.bar_time(int(k)): v for k, v in p.bar_overrides.items()}
    ut = [float(p.pos_to_time(h[0])) for h in p.user_hits]
    old_beats, old_chords = np.asarray(p.beats, float), list(p.chords)
    mutate(p)
    p.downbeat = int(np.clip(p.downbeat, 0, max(0, len(p.beats) - 2)))
    n = p.n_bars
    last = -1
    for s, t in zip(p.sections, times):
        b = int(np.clip(round((float(p.time_to_pos(t)) - p.downbeat) / p.beats_per_bar), 0, max(0, n - 1)))
        s.start_bar = max(b, last + 1)
        last = s.start_bar
    p.sections = [s for s in p.sections if s.start_bar < max(n, 1)]
    if p.sections:
        p.sections[0].start_bar = 0
    p.bar_overrides = {str(max(0, p.time_to_bar(t + 0.05))): v for t, v in ov.items()}
    if old_chords:                       # chords stay at the same moments in the song
        nb = np.asarray(p.beats, float)
        mid = nb[:-1] + 0.25 * np.diff(nb)
        idx = np.clip(np.searchsorted(old_beats, mid, side="right") - 1, 0, len(old_chords) - 1)
        p.chords = [old_chords[i] for i in idx]
    for h, t in zip(p.user_hits, ut):
        h[0] = round(float(p.time_to_pos(t)), 4)
    bar_features(p, f)


def halve(p: Project):
    keep = p.downbeat % 2
    p.beats = p.beats[keep::2]
    p.downbeat = (p.downbeat - keep) // 2


def double(p: Project):
    p.beats = [round(float(x), 4) for x in double_beats(p.beats)]
    p.downbeat *= 2
