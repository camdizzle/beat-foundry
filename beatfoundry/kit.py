"""Drum sounds: a built-in synthesised kit, plus user sample kits (folders of WAVs).

Each instrument has several round-robin variations and a darker "soft" twin,
so repeated notes never sound identical and quiet hits are duller, like a
real drum.
"""
from __future__ import annotations
import glob
import os
import numpy as np
import scipy.signal as sig
import soundfile as sf

from .model import SR, INSTRUMENTS

ROUND_ROBIN = 4
KIT_TRIM = 0.55   # leaves headroom so the kit sits beside an acoustic recording at 0 dB faders
ALIASES = {
    "kick": ["kick", "bd", "bassdrum"], "snare": ["snare", "sd"],
    "sidestick": ["sidestick", "rim", "stick"],
    "hihat": ["hihat", "hat_closed", "chh", "closedhat"],
    "openhat": ["openhat", "hat_open", "ohh"], "ride": ["ride"],
    "crash": ["crash"], "tom1": ["tom1", "tomhi", "hitom"],
    "tom2": ["tom2", "tommid", "midtom"], "floortom": ["floortom", "tomlo", "lowtom", "tom3"],
}


def _env(n, decay, attack=0.0005):
    t = np.arange(n) / SR
    e = np.exp(-t / decay)
    a = int(attack * SR)
    if a > 1:
        e[:a] *= np.linspace(0, 1, a)
    return e


def _noise(rng, n, lo=None, hi=None):
    x = rng.standard_normal(n)
    if lo and hi:
        sos = sig.butter(2, [lo, hi], "bandpass", fs=SR, output="sos")
    elif lo:
        sos = sig.butter(2, lo, "highpass", fs=SR, output="sos")
    elif hi:
        sos = sig.butter(2, hi, "lowpass", fs=SR, output="sos")
    else:
        return x
    return sig.sosfilt(sos, x)


def _sweep(n, f0, f1, tau):
    t = np.arange(n) / SR
    f = f1 + (f0 - f1) * np.exp(-t / tau)
    return np.sin(2 * np.pi * np.cumsum(f) / SR)


def _metal(rng, n, base, spread=1.0):
    t = np.arange(n) / SR
    ratios = np.array([1.0, 1.342, 1.2312, 1.6532, 1.9523, 2.1523, 2.71, 3.13])
    x = np.zeros(n)
    for r in ratios:
        fr = base * r * (1 + rng.normal(0, 0.004) * spread)
        x += np.sign(np.sin(2 * np.pi * fr * t + rng.random() * 6.28))
    return x / len(ratios)


# ---------------------------------------------------------------------------
# Built-in kits. Every kit is the same synthesis engine with different tuning,
# damping, attack, tone and room, in the manner of how a genre's kits are
# usually set up and recorded.
KIT_DEFAULT = dict(
    kick_pitch=1.0, kick_decay=1.0, kick_click=1.0, kick_drive=1.6,
    snare_pitch=1.0, snare_decay=1.0, snare_wires=1.0, snare_crack=1.0, snare_body=1.0,
    snare_attack=0.001, snare_gate=0.0, snare_clap=0.0,
    hat_tone=1.0, hat_decay=1.0, ride_decay=1.0, ride_ping=1.0, crash_decay=1.0, crash_tone=1.0,
    tom_pitch=1.0, tom_decay=1.0, tom_attack=1.0, tom_gate=0.0, stick_pitch=1.0,
    drive=0.0, lowpass=0.0, room_gain=1.0, room_decay=0.16)

# Every kit except the two marked engine="synth" is the recorded Foundry Studio kit
# (beatfoundry/kits/studio) re-tuned, damped, brightened, driven, gated and placed in
# a different room. Values are relative to the recorded kit: 1.0 leaves it alone.
KITS = {
    "Foundry Studio": dict(desc="Recorded acoustic kit: natural, warm and open"),
    "Brushes & Acoustic": dict(desc="The recorded kit played down: soft attacks, dark cymbals, for quiet songs",
        kick_click=0.25, kick_decay=0.85, snare_crack=0.2, snare_body=0.7, snare_wires=1.2,
        snare_attack=0.010, hat_tone=0.75, ride_ping=0.7, tom_attack=0.4, crash_tone=0.8, lowpass=9000, room_gain=0.9),
    "Classic Rock": dict(desc="Big, low-tuned 70s kit in a live room",
        kick_pitch=0.86, snare_pitch=0.88, snare_body=1.25, tom_pitch=0.82, kick_click=1.2,
        room_gain=1.8, room_decay=0.28),
    "Garage Rock": dict(desc="Trashy, overdriven and roomy",
        snare_wires=1.35, crash_tone=0.85, hat_tone=0.9, kick_pitch=0.93,
        drive=0.8, lowpass=8500, room_gain=1.9, room_decay=0.22),
    "Post-Punk": dict(desc="Tight, dry and angular with a clipped snare",
        kick_decay=0.6, kick_click=1.4, snare_pitch=1.1, snare_decay=0.7, snare_gate=0.13,
        tom_pitch=1.08, tom_decay=0.6, hat_decay=0.7, room_gain=1.3, room_decay=0.09),
    "Hardcore": dict(desc="High, cracking snare and a punchy kick",
        kick_decay=0.65, kick_click=2.0, snare_pitch=1.2, snare_crack=1.6, snare_decay=0.7,
        tom_decay=0.7, crash_tone=1.15, hat_tone=1.1, drive=0.2, room_gain=0.7),
    "Metal": dict(desc="Clicky kick, tight low toms, bright cymbals",
        kick_pitch=0.92, kick_decay=0.5, kick_click=2.8, snare_pitch=1.06, snare_crack=1.5, snare_body=1.2,
        tom_pitch=0.8, tom_attack=1.9, tom_decay=0.75, hat_tone=1.15, crash_tone=1.1, room_gain=0.6),
    "Punk": dict(desc="Fast, bright and loud",
        kick_decay=0.75, kick_click=1.6, snare_pitch=1.12, snare_crack=1.35, snare_decay=0.85,
        tom_decay=0.8, crash_tone=1.1, drive=0.25, room_gain=1.1),
    "Big Band": dict(desc="Open, high-tuned jazz drums and a singing ride",
        kick_pitch=1.12, kick_click=0.5, snare_pitch=1.05, tom_pitch=1.1, ride_ping=1.3, hat_tone=0.92,
        room_gain=1.5, room_decay=0.25),
    "Reggae": dict(desc="Deep round kick and a high, ringing snare",
        kick_pitch=0.84, kick_click=0.35, snare_pitch=1.3, snare_wires=0.55, snare_body=1.3,
        snare_decay=0.75, tom_pitch=1.2, hat_decay=0.8, stick_pitch=1.1, room_gain=0.8),
    "Motorik": dict(desc="Dry, steady krautrock kit with no room",
        kick_decay=0.55, snare_decay=0.6, snare_wires=0.85, hat_decay=0.65, tom_decay=0.6,
        room_gain=0.25, room_decay=0.08),
    "Funk": dict(desc="Dry, tight and snappy",
        kick_decay=0.6, kick_click=1.3, snare_pitch=1.15, snare_decay=0.7, snare_crack=1.25,
        hat_decay=0.8, hat_tone=1.1, tom_pitch=1.08, tom_decay=0.75, room_gain=0.6),
    "Motown & Soul": dict(desc="Warm, rounded 60s session sound",
        kick_pitch=1.05, kick_decay=0.8, kick_click=0.5, snare_decay=0.85, hat_tone=0.8,
        drive=0.3, lowpass=7500, room_gain=1.2),
    "Country & Americana": dict(desc="Crisp snare wires and a soft kick",
        kick_click=0.7, snare_wires=1.4, snare_crack=0.85, snare_pitch=1.04, hat_tone=0.95, room_gain=1.0),
    "80s Gated": dict(desc="New-wave drums with a big gated room",
        kick_click=1.4, kick_decay=0.8, snare_pitch=0.95, snare_gate=0.19, snare_body=1.3, tom_pitch=0.9, tom_gate=0.3,
        room_gain=2.4, room_decay=0.11),
    "Indie Lo-Fi": dict(desc="Dull, tape-worn and close",
        kick_click=0.6, snare_wires=1.1, hat_tone=0.75, drive=0.5, lowpass=6000, room_gain=1.3, room_decay=0.2),
    "Hip-Hop 808": dict(desc="Synthesised drum machine: booming sub kick, clap snare, tight hats", engine="synth",
        kick_pitch=0.75, kick_decay=3.0, kick_click=0.5, kick_drive=1.2, snare_clap=1.0, snare_pitch=0.95,
        snare_decay=0.9, hat_tone=1.2, hat_decay=0.6, tom_pitch=0.7, tom_decay=1.5, room_gain=0.3),
    "Foundry Synth": dict(desc="The original synthesised kit: clean and electronic", engine="synth"),
}
DEFAULT_KIT = "Foundry Studio"


def _gate(x, seconds):
    """Cut a tail off abruptly, the way a noise gate does."""
    g = int(seconds * SR)
    if 0 < g < len(x):
        f = min(int(0.02 * SR), len(x) - g)
        x[g:g + f] *= np.linspace(1, 0, f)
        x[g + f:] = 0
    return x


def _synth(inst, rng, K=KIT_DEFAULT):
    j = lambda a=0.03: 1 + rng.normal(0, a)
    if inst == "kick":
        p, d = K["kick_pitch"], K["kick_decay"]
        n = int((0.5 + 0.35 * max(0.0, d - 1)) * SR)
        x = _sweep(n, 165 * p * j(), 47 * p * j(0.01), 0.035) * _env(n, 0.16 * d * j())
        x += 0.35 * _sweep(n, 320 * p, 90 * p, 0.012) * _env(n, 0.03)
        x += 0.25 * K["kick_click"] * _noise(rng, n, 1500, 6000) * _env(n, 0.004)
        x += 0.12 * max(0.0, K["kick_click"] - 1) * _sweep(n, 3800, 2600, 0.004) * _env(n, 0.003)
        x = np.tanh(K["kick_drive"] * x)
    elif inst == "snare":
        p, d = K["snare_pitch"], K["snare_decay"]
        n = int(0.42 * max(1.0, d) * SR)
        body = _sweep(n, 245 * p * j(), 182 * p * j(0.01), 0.02) * _env(n, 0.075 * d)
        body += 0.5 * _sweep(n, 430 * p * j(), 331 * p, 0.02) * _env(n, 0.05 * d)
        wires = _noise(rng, n, 1400, 9500) * _env(n, 0.115 * d * j(0.08), K["snare_attack"])
        crack = _noise(rng, n, 2500, 12000) * _env(n, 0.012)
        x = 0.75 * K["snare_body"] * body + 0.8 * K["snare_wires"] * wires + 0.6 * K["snare_crack"] * crack
        if K["snare_clap"]:
            clap = np.zeros(n)
            burst = _noise(rng, n, 900, 5000)
            for off in (0.0, 0.011, 0.022):
                s = int(off * SR)
                clap[s:] += burst[: n - s] * _env(n - s, 0.008)
            clap += burst * _env(n, 0.09 * d)
            x = (1 - 0.7 * K["snare_clap"]) * x + 0.9 * K["snare_clap"] * clap
        x = np.tanh(1.3 * x)
        if K["snare_gate"]:
            x = _gate(x, K["snare_gate"])
    elif inst == "sidestick":
        p = K["stick_pitch"]
        n = int(0.12 * SR)
        x = _sweep(n, 1750 * p * j(), 1680 * p, 0.01) * _env(n, 0.012)
        x += 0.6 * _sweep(n, 480 * p * j(), 440 * p, 0.01) * _env(n, 0.03)
        x += 0.5 * _noise(rng, n, 2000, 7000) * _env(n, 0.004)
    elif inst in ("hihat", "openhat"):
        dur, dec = (0.16, 0.032 * j(0.1)) if inst == "hihat" else (0.9, 0.24 * j(0.08))
        dec *= K["hat_decay"]
        n = int(dur * SR)
        m = _metal(rng, n, 540 * K["hat_tone"] * j(0.01))
        x = sig.sosfilt(sig.butter(4, min(11000, 7200 * K["hat_tone"]), "highpass", fs=SR, output="sos"), m)
        x = 2.2 * x + 0.7 * _noise(rng, n, min(12000, 8000 * K["hat_tone"]))
        x *= _env(n, dec, 0.001)
    elif inst == "ride":
        n = int(2.2 * max(1.0, K["ride_decay"]) * SR)
        m = _metal(rng, n, 420 * j(0.008))
        x = sig.sosfilt(sig.butter(2, [3500, 11000], "bandpass", fs=SR, output="sos"), m) * 2.5
        t = np.arange(n) / SR
        ping = (np.sin(2 * np.pi * 3320 * j(0.004) * t) + 0.6 * np.sin(2 * np.pi * 5150 * t)) * _env(n, 0.09)
        x = x * (0.55 * _env(n, 0.75 * K["ride_decay"]) + 0.45 * _env(n, 0.07)) + 0.3 * K["ride_ping"] * ping
        x += 0.12 * _noise(rng, n, 6000, 13000) * _env(n, 0.4)
    elif inst == "crash":
        n = int(3.0 * max(1.0, K["crash_decay"]) * SR)
        m = _metal(rng, n, 380 * K["crash_tone"] * j(0.01), 3)
        x = sig.sosfilt(sig.butter(2, 2800 * K["crash_tone"], "highpass", fs=SR, output="sos"), m) * 1.6
        x += 1.1 * _noise(rng, n, 3500 * K["crash_tone"], 14000)
        x *= 0.7 * _env(n, 0.85 * K["crash_decay"] * j(0.05), 0.003) + 0.3 * _env(n, 0.12)
    else:  # toms
        f0, f1, dec = {"tom1": (235, 158, 0.17), "tom2": (178, 118, 0.21),
                       "floortom": (128, 82, 0.27)}[inst]
        p, dec = K["tom_pitch"], dec * K["tom_decay"]
        n = int(0.9 * max(1.0, K["tom_decay"]) * SR)
        x = _sweep(n, f0 * p * j(0.01), f1 * p * j(0.01), 0.05) * _env(n, dec * j())
        x += 0.3 * _sweep(n, f0 * p * 1.59, f1 * p * 1.52, 0.04) * _env(n, dec * 0.45)
        x += 0.35 * K["tom_attack"] * _noise(rng, n, 900, 6000) * _env(n, 0.012)
        x = np.tanh(1.3 * x)
        if K["tom_gate"]:
            x = _gate(x, K["tom_gate"])
    if K["drive"]:
        x = np.tanh(x / (np.abs(x).max() + 1e-9) * (1 + 3 * K["drive"]))
    if K["lowpass"]:
        x = sig.sosfilt(sig.butter(2, K["lowpass"], "lowpass", fs=SR, output="sos"), x)
    x = x / (np.abs(x).max() + 1e-9) * 0.9
    fade = int(0.01 * SR)
    x[-fade:] *= np.linspace(1, 0, fade)
    return x.astype(np.float32)


def _soft(x, inst):
    cut = {"kick": 1200, "snare": 3200, "sidestick": 4000, "hihat": 9000,
           "openhat": 9000, "ride": 6500, "crash": 6000}.get(inst, 1800)
    return sig.sosfilt(sig.butter(1, cut, "lowpass", fs=SR, output="sos"), x).astype(np.float32)


class Kit:
    """A playable kit.

    layers[inst]  - recorded kits: velocity layers from soft to hard, each a list of
                    round-robin takes (float32 mono).
    samples[inst] - synthesised and user kits: a list of (bright, soft) takes that are
                    blended by velocity.
    """

    def __init__(self, name="Foundry Studio"):
        self.name = name
        self.samples = {}
        self.layers = {}
        self.room_gain = 1.0
        self.room_decay = 0.16
        self.recorded = False

    def get(self, inst, vel, k):
        if inst in self.layers:
            lay = self.layers[inst]
            takes = lay[int(np.clip(vel * len(lay), 0, len(lay) - 1))]
            return takes[k % len(takes)] * (vel ** 1.5 * KIT_TRIM * 1.4)   # recorded hits are peakier than synth
        b, s = self.samples[inst][k % len(self.samples[inst])]
        w = min(1.0, vel * 1.15)
        return (w * b + (1 - w) * s) * (vel ** 1.6 * KIT_TRIM)

    def one(self, inst):
        """A representative loud take (for tests and previews)."""
        return self.layers[inst][-1][0] if inst in self.layers else self.samples[inst][0][0]


# ---- recorded kit -----------------------------------------------------------
STUDIO_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "kits", "studio")
_studio = None
_TAU = {"kick": 0.22, "snare": 0.2, "sidestick": 0.08, "hihat": 0.07, "openhat": 0.35, "ride": 1.1,
        "crash": 1.3, "tom1": 0.3, "tom2": 0.32, "floortom": 0.38}


def studio_samples():
    """{inst: [[take, ...] per velocity layer]} from the bundled FLAC files, or {} if they are missing."""
    global _studio
    if _studio is None:
        out = {}
        for f in sorted(glob.glob(os.path.join(STUDIO_DIR, "*_L*_R*.flac"))):
            inst, lay, _ = os.path.basename(f)[:-5].rsplit("_", 2)
            try:
                x, sr = sf.read(f, dtype="float32", always_2d=True)
            except Exception:
                continue
            x = x.mean(axis=1)
            if sr != SR:
                g = np.gcd(int(sr), SR)
                x = sig.resample_poly(x, SR // g, int(sr) // g).astype(np.float32)
            layers = out.setdefault(inst, {})
            layers.setdefault(int(lay[1:]), []).append(x)
        _studio = {i: [v[n] for n in sorted(v)] for i, v in out.items()}
        if set(_studio) != set(INSTRUMENTS):
            _studio = {}
    return _studio


def _band(x, lo=None, hi=None, order=2):
    if lo and hi:
        sos = sig.butter(order, [lo, hi], "bandpass", fs=SR, output="sos")
    elif lo:
        sos = sig.butter(order, lo, "highpass", fs=SR, output="sos")
    else:
        sos = sig.butter(order, hi, "lowpass", fs=SR, output="sos")
    return sig.sosfilt(sos, x)


def _shape(inst, x, K):
    """Turn one recorded take into the same drum as another genre's engineer would present it."""
    from fractions import Fraction
    x = x.astype(np.float64)
    group = "tom" if inst in ("tom1", "tom2", "floortom") else inst
    pitch = {"kick": K["kick_pitch"], "snare": K["snare_pitch"], "tom": K["tom_pitch"],
             "sidestick": K["stick_pitch"]}.get(group, 1.0)
    pitch = float(np.clip(pitch, 0.75, 1.35))
    if abs(pitch - 1) > 0.005:                       # tuning: play the recording faster or slower
        fr = Fraction(pitch).limit_denominator(40)
        x = sig.resample_poly(x, fr.denominator, fr.numerator)
    t = np.arange(len(x)) / SR
    decay = {"kick": K["kick_decay"], "snare": K["snare_decay"], "tom": K["tom_decay"], "hihat": K["hat_decay"],
             "openhat": K["hat_decay"], "ride": K["ride_decay"], "crash": K["crash_decay"]}.get(group, 1.0)
    if decay < 0.98:                                 # damping: tape and towels
        x *= np.exp(-t * (1 / decay - 1) / _TAU[inst])
    attack = np.exp(-t / (0.02 if group == "kick" else 0.012))
    hi = _band(x, lo=1800 if group == "kick" else 2500)
    click = {"kick": K["kick_click"], "tom": K["tom_attack"], "snare": K["snare_crack"]}.get(group, 1.0)
    if click > 1:                                    # harder beater, more stick
        x = x + (click - 1) * (2.5 if group == "kick" else 0.9) * hi * attack
    elif click < 1:                                  # felt beater, softer touch
        x = x - (1 - click) * 0.85 * hi * np.exp(-t / 0.03)
    if group == "snare":
        x = x + (K["snare_wires"] - 1) * 0.8 * _band(x, lo=3000)
        x = x + (K["snare_body"] - 1) * 0.8 * _band(x, 130, 450)
        if K["snare_attack"] > 0.002:                # brushed: no stick transient
            a = int(K["snare_attack"] * SR)
            x[:a] *= np.linspace(0.15, 1, a)
        if K["snare_gate"]:
            x = _gate(x, K["snare_gate"])
    if group == "tom" and K["tom_gate"]:
        x = _gate(x, K["tom_gate"])
    tone = {"hihat": K["hat_tone"], "openhat": K["hat_tone"], "crash": K["crash_tone"]}.get(group, 1.0)
    if abs(tone - 1) > 0.01:                         # brighter or darker cymbals
        x = x + (tone - 1) * 1.4 * _band(x, lo=5000)
    if group == "ride" and K["ride_ping"] != 1:
        x = x + (K["ride_ping"] - 1) * 0.8 * _band(x, 2500, 6000) * np.exp(-t / 0.08)
    if K["drive"]:
        x = np.tanh(x / (np.abs(x).max() + 1e-9) * (1 + 3 * K["drive"]))
    if K["lowpass"]:
        x = _band(x, hi=K["lowpass"])
    x = x / (np.abs(x).max() + 1e-9) * 0.9
    fade = min(len(x), int(0.01 * SR))
    x[-fade:] *= np.linspace(1, 0, fade)
    return x.astype(np.float32)


_kits = {}

def builtin_kit(name: str = DEFAULT_KIT) -> Kit:
    """Build (once) and return one of the built-in kits."""
    if name not in KITS:
        name = DEFAULT_KIT
    if name not in _kits:
        spec = KITS[name]
        K = {**KIT_DEFAULT, **{a: b for a, b in spec.items() if a not in ("desc", "engine")}}
        kit = Kit(name)
        kit.room_gain, kit.room_decay = K["room_gain"], K["room_decay"]
        base = studio_samples() if spec.get("engine") != "synth" else {}
        if base:
            kit.recorded = True
            for inst in INSTRUMENTS:
                kit.layers[inst] = [[_shape(inst, take, K) for take in layer] for layer in base[inst]]
        else:                                        # synthesised kit (or the recordings are missing)
            for n, inst in enumerate(INSTRUMENTS):
                rng = np.random.default_rng(1000 + n)
                vs = [_synth(inst, rng, K) for _ in range(ROUND_ROBIN)]
                kit.samples[inst] = [(v, _soft(v, inst)) for v in vs]
        _kits[name] = kit
    return _kits[name]


def load_sample_kit(folder: str) -> tuple:
    """Load WAV/FLAC/AIFF files named after instruments (kick.wav, snare_2.wav ...).

    Missing instruments fall back to the built-in kit.
    Returns (Kit, list of instruments that were found).
    """
    base = builtin_kit()
    kit = Kit(os.path.basename(os.path.normpath(folder)))
    files = sorted(sum((glob.glob(os.path.join(folder, e)) for e in
                        ("*.wav", "*.WAV", "*.flac", "*.aif", "*.aiff", "*.ogg")), []))
    found = []
    for inst in INSTRUMENTS:
        mine = []
        for f in files:
            stem = os.path.splitext(os.path.basename(f))[0].lower().replace(" ", "").replace("-", "_")
            if any(stem.startswith(a) for a in ALIASES[inst]):
                # "tom1" must not swallow e.g. files meant for another instrument
                if inst == "hihat" and stem.startswith(("hat_open",)):
                    continue
                mine.append(f)
        vs = []
        for f in mine[:8]:
            try:
                x, sr = sf.read(f, dtype="float32", always_2d=True)
            except Exception:
                continue
            x = x.mean(axis=1)
            if sr != SR:
                g = np.gcd(int(sr), SR)
                x = sig.resample_poly(x, SR // g, int(sr) // g).astype(np.float32)
            x = x[: SR * 6]
            pk = np.abs(x).max()
            if pk > 1e-4:
                vs.append((x / pk * 0.9).astype(np.float32))
        if vs:
            kit.samples[inst] = [(v, _soft(v, inst)) for v in vs]
            found.append(inst)
        else:
            if inst in base.layers:
                kit.layers[inst] = base.layers[inst]
            else:
                kit.samples[inst] = base.samples[inst]
    return kit, found
