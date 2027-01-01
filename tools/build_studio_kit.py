"""Builds beatfoundry/kits/studio from the CC0 Virtuosity Drums library.

Usage:  python tools/build_studio_kit.py /path/to/virtuosity_drums

Source: https://github.com/sfzinstruments/virtuosity_drums (CC0 1.0), a jazz kit
performed by Austin McMahon, recorded by Versilian Studios and Karoryfer Samples.
For every chosen hit the close microphone and the overheads are mixed to mono,
trimmed to the attack, shortened, and stored as 44.1 kHz 16-bit FLAC.
"""
import os
import sys
import numpy as np
import scipy.signal as sig
import soundfile as sf

SR = 44100
SRC = sys.argv[1]
OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "beatfoundry", "kits", "studio")

# instrument -> (source drum, mic weights, max seconds, layers); a layer is a list of
# (articulation, velocity layer, round robin or None, pitch ratio)
def L(art, vls, rrs=(None,), pitch=1.0):
    return [(art, v, r, pitch) for v in vls for r in rrs]

KIT = {
    "kick": ("kick", {"kickmic": 1.0, "oh": 0.3, "mid": 0.3}, 0.9,
             [L("snoff", [2], (1, 2, 3)), L("snoff", [3], (1, 2, 3)), L("snoff", [4], (1, 2, 3))]),
    "snare": ("snare", {"snaremic": 1.0, "oh": 0.5}, 0.9,
              [L("center", [9, 10, 11]), L("center", [19, 20, 21]), L("center", [30, 31, 32]), L("rimshot", [10, 11, 12])]),
    "sidestick": ("snare", {"snaremic": 1.0, "oh": 0.4}, 0.4,
                  [L("crossstick", [6, 7]), L("crossstick", [11, 12]), L("crossstick", [15, 16])]),
    "hihat": ("hh", {"oh": 1.0, "mid": 0.3}, 0.5,
              [L("closed", [2], (1, 2, 3)), L("closed", [3], (1, 2, 3)), L("closed", [4], (1, 2, 3))]),
    "openhat": ("hh", {"oh": 1.0, "mid": 0.3}, 1.6, [L("open", [2], (1, 2, 3)), L("open", [3], (1, 2, 3))]),
    "ride": ("ride", {"oh": 1.0, "mid": 0.3}, 3.5,
             [L("ride", [1], (1, 2, 3)), L("ride", [2], (1, 2, 3)), L("ride", [3], (1, 2, 3))]),
    "crash": ("crash", {"oh": 1.0, "mid": 0.3}, 4.0, [L("crash", [2], (1, 2)), L("crash", [3], (1, 2))]),
    "tom1": ("htom", {"oh": 0.8, "mid": 0.6, "snaremic": 0.3}, 1.6,
             [L("center", [5, 6]), L("center", [10, 11]), L("center", [15, 16])]),
    # the library has two toms; the middle tom is the low tom tuned up four semitones
    "tom2": ("ltom", {"oh": 0.8, "mid": 0.6, "kickmic": 0.3}, 1.5,
             [L("center", [4, 6], pitch=1.26), L("center", [9, 11], pitch=1.26), L("center", [14, 16], pitch=1.26)]),
    "floortom": ("ltom", {"oh": 0.8, "mid": 0.6, "kickmic": 0.3}, 1.8,
                 [L("center", [5, 6]), L("center", [10, 11]), L("center", [15, 16])]),
}


def load(drum, mics, art, vl, rr):
    mix = None
    for mic, w in mics.items():
        name = f"{mic}_{drum}_{art}_vl{vl}" + (f"_rr{rr}" if rr else "") + ".flac"
        x, sr = sf.read(os.path.join(SRC, "Samples", mic, drum, name), dtype="float64", always_2d=True)
        x = x.mean(axis=1) * w
        mix = x if mix is None else mix[:min(len(mix), len(x))] + x[:min(len(mix), len(x))]
    return mix, sr


def main():
    os.makedirs(OUT, exist_ok=True)
    for f in os.listdir(OUT):
        if f.endswith(".flac"):
            os.remove(os.path.join(OUT, f))
    total = 0
    for inst, (drum, mics, secs, layers) in KIT.items():
        for li, layer in enumerate(layers):
            for ri, (art, vl, rr, pitch) in enumerate(layer):
                x, sr = load(drum, mics, art, vl, rr)
                x = sig.resample_poly(x, 147, int(round(160 * pitch)) if pitch != 1.0 else 160) if sr == 48000 else x
                pk = np.abs(x).max()
                on = int(np.argmax(np.abs(x) > 0.05 * pk))
                x = x[max(0, on - int(0.0012 * SR)):]
                x = x[: int(secs * SR)]
                fade = int(len(x) * 0.25)
                x[-fade:] *= np.linspace(1, 0, fade) ** 2
                x[: 16] *= np.linspace(0, 1, 16)
                x = x / np.abs(x).max() * 0.9
                path = os.path.join(OUT, f"{inst}_L{li + 1}_R{ri + 1}.flac")
                sf.write(path, x.astype(np.float32), SR, subtype="PCM_16")
                total += os.path.getsize(path)
    with open(os.path.join(OUT, "CREDITS.txt"), "w") as f:
        f.write("Foundry Studio kit\n\nRecorded drum samples from Virtuosity Drums (CC0 1.0 Universal, public domain):\n"
                "https://github.com/sfzinstruments/virtuosity_drums\n"
                "Performed by Austin McMahon at Virtuosity Musical Instruments, Boston.\n"
                "Recorded by Versilian Studios and Karoryfer Samples.\n\n"
                "Mixed to mono, trimmed and converted by tools/build_studio_kit.py. The middle tom is the low tom\n"
                "tuned up four semitones.\n")
    print(f"wrote {len([f for f in os.listdir(OUT) if f.endswith('.flac')])} samples, {total / 1e6:.1f} MB to {OUT}")


if __name__ == "__main__":
    main()
