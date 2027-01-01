"""Rendering: hits -> per-instrument stems -> room -> mix, plus all exports."""
from __future__ import annotations
import os
import shutil
import struct
import subprocess
import numpy as np
import scipy.signal as sig
import soundfile as sf
import librosa

from .model import Project, SR, INSTRUMENTS, INSTRUMENT_NAMES
from .kit import Kit

ROOM_SEND = {"kick": 0.25, "snare": 1.0, "sidestick": 0.8, "hihat": 0.3, "openhat": 0.3,
             "ride": 0.3, "crash": 0.5, "tom1": 0.9, "tom2": 0.9, "floortom": 0.9}
GM_NOTE = {"kick": 36, "snare": 38, "sidestick": 37, "hihat": 42, "openhat": 46,
           "ride": 51, "crash": 49, "tom1": 48, "tom2": 45, "floortom": 41}
FORMATS = {"WAV 24-bit": ("wav", "PCM_24"), "WAV 16-bit": ("wav", "PCM_16"),
           "FLAC": ("flac", "PCM_24")}


def find_ffmpeg():
    """Path to an FFmpeg executable: the bundled one first, then one on the PATH."""
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return shutil.which("ffmpeg")


def _decode_with_ffmpeg(path: str) -> np.ndarray:
    exe = find_ffmpeg()
    if not exe:
        raise RuntimeError("FFmpeg is not available to decode this file type.")
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)   # no console flash on Windows
    r = subprocess.run([exe, "-v", "error", "-nostdin", "-i", path, "-vn", "-f", "f32le",
                        "-acodec", "pcm_f32le", "-ac", "2", "-ar", str(SR), "-"],
                       capture_output=True, creationflags=flags)
    if r.returncode != 0 or len(r.stdout) < 8:
        msg = r.stderr.decode("utf-8", "replace").strip().splitlines()
        raise RuntimeError(msg[-1] if msg else "FFmpeg could not decode this file.")
    return np.frombuffer(r.stdout, dtype="<f4").reshape(-1, 2).copy()


def load_audio(path: str) -> np.ndarray:
    """Load any supported recording as float32 stereo at the project rate.

    WAV, FLAC, OGG, MP3 and AIFF are read directly; anything else (M4A, AAC, WMA,
    video files) is decoded by the bundled FFmpeg.
    """
    try:
        y, sr = sf.read(path, dtype="float32", always_2d=True)
    except Exception:
        return _decode_with_ffmpeg(path)
    y = y[:, :2] if y.shape[1] >= 2 else np.repeat(y, 2, axis=1)
    if sr != SR:
        y = librosa.resample(y.T, orig_sr=sr, target_sr=SR).T
    return np.ascontiguousarray(y, dtype=np.float32)


def hit_times(p: Project, hits) -> np.ndarray:
    if not hits:
        return np.zeros(0)
    pos = np.array([h.pos for h in hits])
    return p.pos_to_time(pos) + np.array([h.dt for h in hits])


def render_stems(p: Project, hits, kit: Kit, n: int) -> dict:
    stems = {i: np.zeros(n, np.float32) for i in INSTRUMENTS}
    times = hit_times(p, hits)
    rr = {i: 0 for i in INSTRUMENTS}
    hat_t = sorted(t for t, h in zip(times, hits) if h.inst in ("hihat", "openhat"))
    hat_t = np.array(hat_t)
    for t, h in zip(times, hits):
        start = int(round(t * SR))
        if start < 0 or start >= n:
            continue
        rr[h.inst] += 1
        x = kit.get(h.inst, h.vel, rr[h.inst] + int(h.pos * 7) % 3)
        if h.inst == "openhat":   # the next hat stroke closes the hats
            k = np.searchsorted(hat_t, t + 0.02)
            if k < len(hat_t):
                cut = int((hat_t[k] - t) * SR)
                if cut < len(x):
                    x = x[:cut + 400].copy()
                    m = min(400, len(x))
                    x[-m:] *= np.linspace(1, 0, m)
        x = x[: n - start]
        stems[h.inst][start:start + len(x)] += x
    return stems


_irs = {}

def _room_ir(decay=0.16):
    decay = round(float(decay), 3)
    if decay not in _irs:
        rng = np.random.default_rng(7)
        n = int(min(2.0, 0.25 + 4.5 * decay) * SR)
        t = np.arange(n) / SR
        ir = rng.standard_normal((n, 2)) * np.exp(-t / decay)[:, None]
        early = int(0.03 * SR)
        ir[:early] *= np.linspace(0.2, 1, early)[:, None]
        sos = sig.butter(2, [180, 6500], "bandpass", fs=SR, output="sos")
        ir = sig.sosfilt(sos, ir, axis=0)
        pre = np.zeros((int(0.008 * SR), 2))
        ir = np.vstack([pre, ir])
        _irs[decay] = (ir / np.sqrt((ir ** 2).sum(axis=0))).astype(np.float32)
    return _irs[decay]


def render_room(stems: dict, only=None, decay=0.16, gain=1.0) -> np.ndarray:
    """Stereo room ambience for the kit (or for one instrument, for stem export).
    decay and gain come from the chosen kit: a dry motorik kit or a big gated room."""
    names = [only] if only else INSTRUMENTS
    n = len(next(iter(stems.values())))
    send = np.zeros(n, np.float32)
    for i in names:
        send += stems[i] * ROOM_SEND[i]
    ir = _room_ir(decay)
    wet = np.stack([sig.fftconvolve(send, ir[:, c])[:n] for c in (0, 1)], axis=1)
    return (wet * gain).astype(np.float32)


def db(x):
    return 10 ** (x / 20.0)


def gains(p: Project) -> dict:
    """Per-channel (left, right) linear gains, honouring mute and solo."""
    any_solo = any(c.solo for k, c in p.mixer.items() if k != "master")
    out = {}
    for k, c in p.mixer.items():
        if k == "master":
            continue
        on = (c.solo or (k == "room" and any(p.mixer[i].solo for i in INSTRUMENTS))) if any_solo else True
        g = db(c.volume_db) if (on and not c.mute) else 0.0
        if k == "song":
            g *= p.song_gain
        a = (c.pan + 1) * np.pi / 4
        out[k] = (g * np.cos(a) * np.sqrt(2), g * np.sin(a) * np.sqrt(2))
    return out


def limit(x: np.ndarray) -> np.ndarray:
    """Transparent below 0.8, soft knee above: never clips."""
    a = np.abs(x)
    over = a > 0.8
    if over.any():
        x = x.copy()
        x[over] = np.sign(x[over]) * (0.8 + 0.19 * np.tanh((a[over] - 0.8) / 0.19))
    return x


def mixdown(p: Project, song, stems, room, with_song=True, with_drums=True, with_keys=True) -> np.ndarray:
    n = len(song)
    g = gains(p)
    out = np.zeros((n, 2), np.float32)
    if with_song:
        out += song * np.array(g["song"], np.float32)
    if with_drums:
        for i in INSTRUMENTS:
            gl, gr = g[i]
            if gl or gr:
                out[:, 0] += stems[i][:n] * gl
                out[:, 1] += stems[i][:n] * gr
        out += room[:n] * np.array(g["room"], np.float32)
    if with_keys and stems.get("keys") is not None:
        out += stems["keys"][:n] * np.array(g["keys"], np.float32)
    return limit(out * db(p.mixer["master"].volume_db))


def _write(path, x, fmt):
    ext, sub = FORMATS[fmt]
    sf.write(path, x, SR, subtype=sub, format=ext.upper())


def export_all(p: Project, song, stems, room, hits, folder, name, fmt="WAV 24-bit",
               mix=True, drums=True, stem_files=True, midi=True, progress=None,
               room_decay=0.16, room_gain=1.0, keys=True, key_notes=None) -> list:
    """Write the chosen exports into folder. Returns the list of files written."""
    os.makedirs(folder, exist_ok=True)
    ext = FORMATS[fmt][0]
    say = progress or (lambda *_: None)
    done = []
    if mix:
        say(10, "Full mix")
        f = os.path.join(folder, f"{name} - Full Mix.{ext}")
        _write(f, mixdown(p, song, stems, room), fmt)
        done.append(f)
    if drums:
        say(30, "Drums only")
        f = os.path.join(folder, f"{name} - Drums.{ext}")
        _write(f, mixdown(p, song, stems, room, with_song=False, with_keys=False), fmt)
        done.append(f)
    if keys and stems.get("keys") is not None and np.any(stems["keys"]):
        say(35, "Keyboard")
        f = os.path.join(folder, f"{name} - Keys.{ext}")
        _write(f, mixdown(p, song, stems, room, with_song=False, with_drums=False), fmt)
        done.append(f)
        if key_notes:
            f = os.path.join(folder, f"{name} - Keys.mid")
            export_keys_midi(p, key_notes, f)
            done.append(f)
    if stem_files:
        sub = os.path.join(folder, "Stems")
        os.makedirs(sub, exist_ok=True)
        n = len(song)
        master = db(p.mixer["master"].volume_db)
        room_g = db(p.mixer["room"].volume_db)
        for k, i in enumerate(INSTRUMENTS):
            say(40 + 5 * k, INSTRUMENT_NAMES[i])
            if not np.any(stems[i]):
                continue
            c = p.mixer[i]
            a = (c.pan + 1) * np.pi / 4
            g = db(c.volume_db)
            x = np.stack([stems[i][:n] * g * np.cos(a) * np.sqrt(2),
                          stems[i][:n] * g * np.sin(a) * np.sqrt(2)], axis=1)
            x = x + render_room(stems, only=i, decay=room_decay, gain=room_gain)[:n] * room_g
            f = os.path.join(sub, f"{name} - {k + 1:02d} {INSTRUMENT_NAMES[i]}.{ext}")
            _write(f, limit(x * master), fmt)
            done.append(f)
    if midi:
        say(95, "MIDI")
        f = os.path.join(folder, f"{name} - Drums.mid")
        export_midi(p, hits, f)
        done.append(f)
    say(100, "Done")
    return done


# ---- MIDI -------------------------------------------------------------------
def _vlq(v):
    out = [v & 0x7F]
    v >>= 7
    while v:
        out.append((v & 0x7F) | 0x80)
        v >>= 7
    return bytes(reversed(out))


def _midi_file(p: Project, name: str, notes, path: str, ppq: int = 480):
    """Standard MIDI file with a full tempo map.

    notes: (beat position, time offset seconds, length in beats or None for a
    drum hit, status byte, note number, velocity 1-127).
    Notes sit at their musical positions and a tempo change on every beat
    reproduces the recording's timing, so the file lines up with the audio in
    any DAW (place both at time zero).
    """
    beats = np.asarray(p.beats, float)
    lead = beats[0] > 0.004           # one extra beat covering the time before beat 0
    shift = 1 if lead else 0
    ev = []                           # (tick, order, bytes)
    num, den = {"4/4": (4, 2), "3/4": (3, 2), "6/8": (6, 3), "12/8": (12, 3)}[p.meter]
    ev.append((0, 0, b"\xff\x58\x04" + bytes([num, den, 24, 8])))
    nm = name.encode("ascii", "replace")
    ev.append((0, 0, b"\xff\x03" + _vlq(len(nm)) + nm))
    durs = np.diff(beats)
    if lead:
        ev.append((0, 1, b"\xff\x51\x03" + struct.pack(">I", min(int(beats[0] * 1e6), 0xFFFFFF))[1:]))
    last = None
    for i, d in enumerate(durs):
        us = min(max(int(round(d * 1e6)), 1), 0xFFFFFF)
        if us != last:
            ev.append(((i + shift) * ppq, 1, b"\xff\x51\x03" + struct.pack(">I", us)[1:]))
            last = us
    for pos, dt, length, status, note, vel in notes:
        i = int(np.clip(np.floor(pos), 0, len(durs) - 1))
        tick = max(0, int(round((pos + shift) * ppq + dt / durs[i] * ppq)))
        off = tick + (60 if length is None else max(30, int(round(length * ppq)) - 10))
        ev.append((tick, 3, bytes([status, note, vel])))
        ev.append((off, 2, bytes([status & 0x0F | 0x80, note, 0])))
    ev.sort(key=lambda e: (e[0], e[1]))
    data = bytearray()
    t = 0
    for tick, _, b in ev:
        data += _vlq(tick - t) + b
        t = tick
    data += b"\x00\xff\x2f\x00"
    with open(path, "wb") as f:
        f.write(b"MThd" + struct.pack(">IHHH", 6, 0, 1, ppq))
        f.write(b"MTrk" + struct.pack(">I", len(data)) + bytes(data))


def export_midi(p: Project, hits, path: str):
    """Drum part: General MIDI drum notes on channel 10."""
    _midi_file(p, "Beat Foundry Drums", [
        (h.pos, h.dt, None, 0x99, GM_NOTE[h.inst], int(np.clip(round(1 + h.vel * 126), 1, 127))) for h in hits], path)


def export_keys_midi(p: Project, notes, path: str):
    """Keyboard part on channel 1."""
    _midi_file(p, "Beat Foundry Keys", [
        (n.pos, n.dt, n.dur, 0x90, int(np.clip(n.midi, 0, 127)), int(np.clip(round(1 + n.vel * 126), 1, 127)))
        for n in notes], path)
