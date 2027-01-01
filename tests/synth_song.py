"""Builds a synthetic 'guitar and voice' recording with a known tempo map and
structure, so the analysis can be checked against ground truth."""
import numpy as np

SR = 44100
CHORDS = {"Am": [110, 164.8, 220, 261.6, 329.6], "F": [87.3, 174.6, 220, 261.6, 349.2],
          "C": [130.8, 164.8, 196, 261.6, 329.6], "G": [98, 146.8, 196, 246.9, 392],
          "Dm": [146.8, 220, 293.7, 349.2, 440], "E": [82.4, 164.8, 207.7, 246.9, 329.6],
          "Em": [82.4, 123.5, 164.8, 196, 329.6], "D": [146.8, 220, 293.7, 370, 440]}


def pluck(f, dur, rng, bright=1.0):
    n = int(dur * SR)
    t = np.arange(n) / SR
    x = np.zeros(n)
    for h in range(1, 10):
        x += np.sin(2 * np.pi * f * h * t + rng.random() * 6.28) / h ** (1.6 / bright) * np.exp(-t * (2.5 + 0.9 * h))
    x[:200] += rng.standard_normal(200) * 0.3 * np.linspace(1, 0, 200)
    return x


def make_song(bpm=96, meter=4, drift=0.03, seed=0, shuffle=False, lead_in=0.8):
    """Returns (stereo float32, truth dict)."""
    rng = np.random.default_rng(seed)
    if meter == 4:
        plan = [("intro", 4, ["Am", "Am", "F", "F"], 0.35), ("verse", 8, ["Am", "F", "C", "G"], 0.55),
                ("chorus", 8, ["C", "G", "Dm", "F"], 1.0), ("verse", 8, ["Am", "F", "C", "G"], 0.55),
                ("chorus", 8, ["C", "G", "Dm", "F"], 1.0), ("bridge", 8, ["Em", "D", "Em", "E"], 0.7),
                ("chorus", 8, ["C", "G", "Dm", "F"], 1.0)]
        strum = [0, 1, 1.5, 2.5, 3, 3.5] if not shuffle else [0, 1, 1 + 2 / 3, 2, 2 + 2 / 3, 3, 3 + 2 / 3]
    else:
        plan = [("verse", 8, ["Am", "F", "C", "G"], 0.55), ("chorus", 8, ["C", "G", "Dm", "F"], 1.0),
                ("verse", 8, ["Am", "F", "C", "G"], 0.55), ("chorus", 8, ["C", "G", "Dm", "F"], 1.0)]
        strum = [0, 1, 1.5, 2, 2.5]
    nbars = sum(b for _, b, _, _ in plan)
    nbeats = nbars * meter
    k = np.arange(nbeats + 1)
    ib = 60 / bpm * (1 + drift * np.sin(2 * np.pi * k / 37.0))   # slow natural tempo drift
    beats = lead_in + np.concatenate([[0], np.cumsum(ib)])[: nbeats + 1]
    total = beats[-1] + 3.0
    y = np.zeros(int(total * SR))
    def tpos(pos):
        return np.interp(pos, k, beats)
    bar = 0
    sections = []
    for kind, nb, chords, level in plan:
        sections.append((kind, bar))
        for b in range(nb):
            ch = CHORDS[chords[b % len(chords)]]
            pat = strum if kind != "intro" else [0, 2] if meter == 4 else [0]
            for s in pat:
                t0 = tpos((bar + b) * meter + s) + rng.normal(0, 0.004)
                acc = 1.0 if s == 0 else (0.8 if s == int(s) else 0.55)
                up = s != int(s)
                notes = ch[::-1][:4] if up else ch
                for j, f in enumerate(notes):
                    st = int((t0 + j * 0.006) * SR)
                    x = pluck(f, 0.9, rng, 0.8 + 0.5 * level) * level * acc * (0.6 if up else 1.0)
                    y[st:st + len(x)] += x[: len(y) - st]
            if kind != "intro":   # a simple sung line
                for q in range(0, meter, 2):
                    t0 = tpos((bar + b) * meter + q + 0.5)
                    n = int(0.5 * SR)
                    t = np.arange(n) / SR
                    f = ch[3] * 2 * (1 + 0.006 * np.sin(2 * np.pi * 5.5 * t))
                    v = sum(np.sin(2 * np.pi * f * h * t) / h for h in (1, 2, 3, 4)) * np.hanning(n)
                    st = int(t0 * SR)
                    y[st:st + n] += 0.5 * level * v[: len(y) - st]
        bar += nb
    # final ringing chord on the downbeat after the last bar
    t0 = tpos(nbeats)
    for j, f in enumerate(CHORDS["C"]):
        st = int((t0 + j * 0.008) * SR)
        x = pluck(f, 2.5, rng)
        y[st:st + len(x)] += x[: len(y) - st]
    y = y / np.abs(y).max() * 0.7
    return np.stack([y, y], axis=1).astype(np.float32), dict(
        beats=beats, meter=meter, sections=sections, end=float(t0), bpm=bpm, nbars=nbars)
