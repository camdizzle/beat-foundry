"""Real-time playback. Stems are pre-rendered; the callback only mixes them,
so mixer moves are heard instantly. Pads and MIDI trigger one-shot voices that
are mixed live on top, whether or not the song is playing."""
from __future__ import annotations
import threading
import time
import numpy as np
from .model import SR, INSTRUMENTS


class Player:
    def __init__(self):
        self.song = None
        self.stems = None
        self.room = None
        self.gains = {}
        self.master = 1.0
        self.pos = 0
        self.playing = False
        self.peak = 0.0
        self.stream = None
        self.error = ""
        self.kit = None
        self.latency = 0.0
        self._voices = []                 # live one-shots: [inst, samples, read index]
        self._lock = threading.Lock()
        self._rr = 0
        self._stamp = (time.perf_counter(), 0)
        self.device = ""                  # "" = whatever Windows/macOS has as its default output
        self.open("")

    # ---- output device ---------------------------------------------------------
    def _sd(self):
        import sounddevice as sd
        return sd

    def output_devices(self):
        """Names of the output devices of the system's standard audio API."""
        try:
            sd = self._sd()
            api = sd.default.hostapi
            names = []
            for d in sd.query_devices():
                n = d["name"]
                if d["max_output_channels"] >= 1 and d["hostapi"] == api and n not in names \
                        and "Sound Mapper" not in n and "Primary Sound Driver" not in n:
                    names.append(n)
            return names
        except Exception:
            return []

    def rescan(self):
        """Re-read the device list (so newly connected Bluetooth or USB audio shows up)
        and reopen the output. Returns the device names."""
        self._close_stream()
        try:
            sd = self._sd()
            sd._terminate()
            sd._initialize()
        except Exception:
            pass
        self.open(self.device)
        return self.output_devices()

    def open(self, name=""):
        """Send audio to the named device, or to the current system default for ""."""
        self._close_stream()
        self.error = ""
        try:
            sd = self._sd()
        except Exception as e:            # PortAudio missing
            self.error = str(e)
            return False
        index = None
        asked = bool(name)
        if name:
            api = sd.default.hostapi
            for i, d in enumerate(sd.query_devices()):
                if d["name"] == name and d["hostapi"] == api and d["max_output_channels"] >= 1:
                    index = i
                    break
            if index is None:
                self.error = f"{name} is not connected; using the system default output."
                name = ""
        for dev, lat in ((index, "low"), (index, "high"), (None, "high")):
            try:
                self.stream = sd.OutputStream(device=dev, samplerate=SR, channels=2, dtype="float32",
                                              blocksize=512, latency=lat, callback=self._callback)
                self.stream.start()
                self.latency = float(self.stream.latency or 0.0)
                self.device = name if dev is not None else ""
                if dev is None and index is not None:
                    self.error = f"Could not open {name}; using the system default output."
                return dev is not None or not asked
            except Exception as e:
                self.stream = None
                if not self.error or dev is None:
                    self.error = str(e)
        return False

    def _close_stream(self):
        if self.stream is not None:
            try:
                self.stream.stop()
                self.stream.close()
            except Exception:
                pass
        self.stream = None

    @property
    def length(self):
        return 0 if self.song is None else len(self.song)

    def set_buffers(self, song, stems, room):
        self.song, self.stems, self.room = song, stems, room

    def seek(self, seconds):
        self.pos = int(np.clip(seconds * SR, 0, max(0, self.length - 1)))
        self._stamp = (time.perf_counter(), self.pos)

    def time(self):
        return self.pos / SR

    def now(self):
        """Best estimate of the song time being *heard* right now (for recording pads)."""
        t0, pos = self._stamp
        t = pos / SR
        if self.playing:
            t += min(time.perf_counter() - t0, 0.2)
        return max(0.0, t - self.latency)

    def trigger(self, inst, vel):
        """Play one drum immediately (on-screen pads, computer keys, MIDI)."""
        if self.kit is None or inst not in INSTRUMENTS:
            return
        self._rr += 1
        x = np.asarray(self.kit.get(inst, float(np.clip(vel, 0.05, 1.0)), self._rr), np.float32)
        with self._lock:
            if inst == "hihat":           # closing the hats chokes an open hat
                for v in self._voices:
                    if v[0] == "openhat":
                        rest = v[1][v[2]:v[2] + 400].copy()
                        rest *= np.linspace(1, 0, len(rest), dtype=np.float32)
                        v[1], v[2] = rest, 0
            self._voices.append([inst, x, 0])
            del self._voices[:-32]

    def _callback(self, out, frames, time_info, status):
        song, stems, room, g = self.song, self.stems, self.room, self.gains
        buf = np.zeros((frames, 2), np.float32)
        if self.playing and song is not None and g:
            a = self.pos
            z = min(a + frames, len(song))
            n = z - a
            buf[:n] = song[a:z] * np.array(g["song"], np.float32)
            if stems is not None:
                for i in INSTRUMENTS:
                    gl, gr = g[i]
                    if gl or gr:
                        s = stems[i][a:z]
                        buf[:len(s), 0] += s * gl
                        buf[:len(s), 1] += s * gr
                if room is not None:
                    r = room[a:z]
                    buf[:len(r)] += r * np.array(g["room"], np.float32)
                k = stems.get("keys")
                if k is not None and "keys" in g:
                    ks = k[a:z]
                    buf[:len(ks)] += ks * np.array(g["keys"], np.float32)
            self.pos = z
            self._stamp = (time.perf_counter(), z)
            if z >= len(song):
                self.playing = False
        if self._voices:
            with self._lock:
                for v in self._voices:
                    inst, x, k = v
                    seg = x[k:k + frames]
                    gl, gr = g.get(inst, (1.0, 1.0)) if g else (1.0, 1.0)
                    if not (gl or gr):
                        gl = gr = 0.0
                    buf[:len(seg), 0] += seg * gl
                    buf[:len(seg), 1] += seg * gr
                    v[2] = k + frames
                self._voices = [v for v in self._voices if v[2] < len(v[1])]
        buf *= self.master
        np.clip(buf, -1, 1, out=buf)
        out[:] = buf
        self.peak = max(self.peak * 0.85, float(np.abs(buf).max()))

    def close(self):
        self._close_stream()
