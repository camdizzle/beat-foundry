"""Chord listening: works out the chords of the recording, beat by beat, so
pitched players (keyboard) can accompany it.

Method: tuning-corrected chroma of the harmonic part of the signal, averaged
per beat, matched against chord templates with a bass-note cue and a key
prior, then smoothed so chords prefer to change on bar lines.
"""
from __future__ import annotations
import numpy as np
import librosa

from .model import Project

NOTES = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"]
# quality -> (intervals, penalty): plain triads are assumed unless the colour is clearly there
QUALITIES = {"": ([0, 4, 7], 0.0), "m": ([0, 3, 7], 0.0), "7": ([0, 4, 7, 10], 0.06),
             "m7": ([0, 3, 7, 10], 0.06), "maj7": ([0, 4, 7, 11], 0.08), "sus4": ([0, 5, 7], 0.08)}
_MAJOR = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
_MINOR = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])
SR_A, HOP = 22050, 512
BASS_W = 0.30      # how much the lowest note decides the root
MID_COST = 3.0     # reluctance to change chord in the middle of a bar


def chord_tones(name: str) -> list:
    """Pitch classes (0-11) of a chord name such as 'Am7' or 'F#'. Root first."""
    if not name or name == "N":
        return []
    root = max((n for n in NOTES if name.startswith(n)), key=len)
    iv = QUALITIES.get(name[len(root):], QUALITIES[""])[0]
    r = NOTES.index(root)
    return [(r + i) % 12 for i in iv]


def _labels():
    labels, temps, pens, roots = [], [], [], []
    for r in range(12):
        for q, (iv, pen) in QUALITIES.items():
            t = np.zeros(12)
            t[[(r + i) % 12 for i in iv]] = 1
            t[r] = 1.25
            labels.append(NOTES[r] + q); temps.append(t / np.linalg.norm(t)); pens.append(pen); roots.append(r)
    return labels, np.array(temps), np.array(pens), np.array(roots)


def estimate_key(chroma_mean):
    best = (-9, 0, "major")
    for r in range(12):
        for mode, prof in (("major", _MAJOR), ("minor", _MINOR)):
            c = np.corrcoef(np.roll(prof, r), chroma_mean)[0, 1]
            if c > best[0]:
                best = (c, r, mode)
    return best[1], best[2]


def _diatonic(root, mode):
    """Chord labels that belong to the key (used as a gentle prior)."""
    if mode == "major":
        degs = [(0, ""), (2, "m"), (4, "m"), (5, ""), (7, ""), (9, "m"), (7, "7"), (0, "maj7"), (5, "maj7"),
                (2, "m7"), (9, "m7"), (4, "m7"), (10, "")]
    else:
        degs = [(0, "m"), (3, ""), (5, "m"), (7, "m"), (7, ""), (8, ""), (10, ""), (7, "7"), (0, "m7"),
                (5, "m7"), (3, "maj7"), (8, "maj7")]
    return {NOTES[(root + d) % 12] + q for d, q in degs}


def chord_features(p: Project, y: np.ndarray, progress=None) -> dict:
    """The slow part: per-beat chroma, bass chroma and loudness. y: mono audio at 22050 Hz."""
    say = progress or (lambda *_: None)
    say(10, "Tuning in")
    tuning = float(librosa.estimate_tuning(y=y, sr=SR_A))
    say(25, "Separating the notes from the strumming")
    yh = librosa.effects.harmonic(y, margin=3.0)
    say(50, "Hearing the chords")
    full = librosa.feature.chroma_cqt(y=yh, sr=SR_A, hop_length=HOP, tuning=tuning,
                                      fmin=librosa.note_to_hz("C2"), n_octaves=5, bins_per_octave=36)
    bass = librosa.feature.chroma_cqt(y=yh, sr=SR_A, hop_length=HOP, tuning=tuning,
                                      fmin=librosa.note_to_hz("C1"), n_octaves=3, bins_per_octave=36)
    rms = librosa.feature.rms(y=y, frame_length=2048, hop_length=HOP)[0]
    beats = np.asarray(p.beats)
    fr = np.clip((beats * SR_A / HOP).astype(int), 0, full.shape[1] - 1)
    nb = len(beats) - 1
    C = np.zeros((nb, 12)); B = np.zeros((nb, 12)); E = np.zeros(nb)
    for i in range(nb):
        a, z = fr[i], max(fr[i] + 1, fr[i + 1])
        C[i] = np.median(full[:, a:z], axis=1)
        B[i] = np.median(bass[:, a:z], axis=1)
        E[i] = rms[a:z].mean()
    return dict(C=C, B=B, E=E, tuning=tuning)


def decode_chords(p: Project, feats: dict, bass_w=BASS_W, mid_cost=MID_COST) -> dict:
    """Fast part: turn the per-beat features into a chord for every beat."""
    C, B, E = feats["C"], feats["B"], feats["E"]
    active = E > 0.06 * np.percentile(E, 95)
    Cn = C / (np.linalg.norm(C, axis=1, keepdims=True) + 1e-9)
    Bn = B / (B.sum(axis=1, keepdims=True) + 1e-9)
    kr, km = estimate_key(C[active].mean(axis=0) if active.any() else C.mean(axis=0))
    labels, T, pens, roots = _labels()
    dia = _diatonic(kr, km)
    prior = np.array([0.03 if l in dia else 0.0 for l in labels])
    score = Cn @ T.T + bass_w * Bn[:, roots] - pens + prior          # (beats, chords)
    # Viterbi: chords like to stay, and to change on bar lines
    n, k = score.shape
    em = score * 14.0
    bpb = p.beats_per_bar
    cost = np.full(n, mid_cost * 1.5)
    for i in range(n):
        ph = (i - p.downbeat) % bpb
        if ph == 0:
            cost[i] = 1.1
        elif bpb == 4 and ph == 2:
            cost[i] = mid_cost
    dp = em[0].copy()
    back = np.zeros((n, k), int)
    for i in range(1, n):
        j = int(np.argmax(dp))
        stay = dp
        move = dp[j] - cost[i]
        back[i] = np.where(stay >= move, np.arange(k), j)
        dp = np.maximum(stay, move) + em[i]
    path = np.zeros(n, int)
    path[-1] = int(np.argmax(dp))
    for i in range(n - 1, 0, -1):
        path[i - 1] = back[i, path[i]]
    chords = [labels[j] if active[i] else "N" for i, j in enumerate(path)]
    srt = np.sort(score, axis=1)
    conf = np.clip((score[np.arange(n), path] - srt[:, -8]) / 0.25, 0, 1) * active
    return {"key": f"{NOTES[kr]} {km}", "tuning_cents": round(feats["tuning"] * 100), "beats": chords,
            "segments": segments(chords), "confidence": [round(float(v), 2) for v in conf]}


def segments(chords: list) -> list:
    """[[first beat, chord, number of beats], ...]"""
    segs = []
    for i, c in enumerate(chords):
        if segs and segs[-1][1] == c:
            segs[-1][2] += 1
        else:
            segs.append([i, c, 1])
    return segs


def detect_chords(p: Project, y: np.ndarray, progress=None) -> dict:
    """Full chord analysis. Returns key, tuning, a chord per beat, segments and confidence."""
    say = progress or (lambda *_: None)
    r = decode_chords(p, chord_features(p, y, say))
    say(100, "Done")
    return r


def chart(p: Project, result: dict, bars_per_line=4) -> str:
    """Plain-text chord chart, one cell per bar (changes inside a bar shown with spaces)."""
    ch = result["beats"]
    bpb = p.beats_per_bar
    lines, row = [], []
    kinds = {s.start_bar: s.kind for s in p.sections}
    for bar in range(p.n_bars):
        i = p.downbeat + bar * bpb
        cell = []
        for c in ch[i:i + bpb]:
            if not cell or cell[-1] != c:
                cell.append(c)
        if bar in kinds and bar:
            if row:
                lines.append("| " + " | ".join(row) + " |"); row = []
        if bar in kinds:
            lines.append(f"[{kinds[bar]} @ bar {bar + 1}]")
        row.append(" ".join("-" if c == "N" else c for c in cell).ljust(9))
        if len(row) == bars_per_line:
            lines.append("| " + " | ".join(row) + " |"); row = []
    if row:
        lines.append("| " + " | ".join(row) + " |")
    return "\n".join(lines)


def diatonic_chords(key: str) -> list:
    """The everyday chords of a key such as 'D minor', for menus."""
    try:
        root, mode = key.split()
        r = NOTES.index(root)
    except Exception:
        r, mode = 0, "major"
    degs = ([(0, ""), (2, "m"), (4, "m"), (5, ""), (7, ""), (9, "m"), (10, "")] if mode == "major"
            else [(0, "m"), (3, ""), (5, "m"), (7, "m"), (7, ""), (8, ""), (10, "")])
    return [NOTES[(r + d) % 12] + q for d, q in degs]
