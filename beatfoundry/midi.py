"""MIDI input from drum pads and electronic kits.

Windows uses the built-in multimedia API directly (no extra install). macOS and
Linux use the optional python-rtmidi package. Incoming note-ons are delivered
to a callback as (note, velocity 0..1) on a background thread.
"""
from __future__ import annotations
import sys

# General MIDI drum notes plus the usual e-kit and pad-controller extras.
DEFAULT_NOTE_MAP = {
    35: "kick", 36: "kick", 37: "sidestick", 38: "snare", 39: "snare", 40: "snare",
    41: "floortom", 43: "floortom", 45: "tom2", 47: "tom2", 48: "tom1", 50: "tom1",
    42: "hihat", 44: "hihat", 22: "hihat", 46: "openhat", 26: "openhat",
    49: "crash", 52: "crash", 55: "crash", 57: "crash",
    51: "ride", 53: "ride", 59: "ride",
}


class _WinMM:
    """ctypes wrapper around winmm's midiIn* functions."""
    MIM_DATA = 0x3C3
    CALLBACK_FUNCTION = 0x30000

    def __init__(self):
        import ctypes
        from ctypes import wintypes
        self.ct = ctypes
        self.mm = ctypes.WinDLL("winmm")

        class MIDIINCAPSW(ctypes.Structure):
            _fields_ = [("wMid", wintypes.WORD), ("wPid", wintypes.WORD),
                        ("vDriverVersion", wintypes.UINT), ("szPname", wintypes.WCHAR * 32),
                        ("dwSupport", wintypes.DWORD)]
        self.Caps = MIDIINCAPSW
        self.PROC = ctypes.WINFUNCTYPE(None, ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t,
                                       ctypes.c_size_t, ctypes.c_size_t)
        self.mm.midiInGetNumDevs.restype = ctypes.c_uint
        self.mm.midiInGetDevCapsW.argtypes = [ctypes.c_size_t, ctypes.POINTER(MIDIINCAPSW), ctypes.c_uint]
        self.mm.midiInOpen.argtypes = [ctypes.POINTER(ctypes.c_void_p), ctypes.c_uint, self.PROC,
                                       ctypes.c_size_t, ctypes.c_uint]
        for fn in ("midiInStart", "midiInStop", "midiInReset", "midiInClose"):
            getattr(self.mm, fn).argtypes = [ctypes.c_void_p]
        self.handle = None
        self._proc = None

    def ports(self):
        out = []
        for i in range(self.mm.midiInGetNumDevs()):
            caps = self.Caps()
            if self.mm.midiInGetDevCapsW(i, self.ct.byref(caps), self.ct.sizeof(caps)) == 0:
                out.append(caps.szPname)
        return out

    def open(self, index, on_message):
        self.close()

        def proc(_h, msg, _inst, p1, _p2):
            if msg == self.MIM_DATA:
                try:
                    on_message(p1 & 0xFF, (p1 >> 8) & 0xFF, (p1 >> 16) & 0xFF)
                except Exception:
                    pass
        self._proc = self.PROC(proc)          # keep a reference: Windows calls into it
        h = self.ct.c_void_p()
        err = self.mm.midiInOpen(self.ct.byref(h), index, self._proc, 0, self.CALLBACK_FUNCTION)
        if err != 0:
            self._proc = None
            raise OSError(f"Could not open the MIDI device (error {err}). Is another program using it?")
        self.handle = h
        self.mm.midiInStart(h)

    def close(self):
        if self.handle is not None:
            try:
                self.mm.midiInStop(self.handle)
                self.mm.midiInReset(self.handle)
                self.mm.midiInClose(self.handle)
            except Exception:
                pass
        self.handle = None
        self._proc = None


class _RtMidi:
    def __init__(self):
        import rtmidi
        self.rt = rtmidi
        self.inp = rtmidi.MidiIn()
        self._open = False

    def ports(self):
        return list(self.inp.get_ports())

    def open(self, index, on_message):
        self.close()

        def cb(event, _data=None):
            msg = event[0]
            if len(msg) >= 3:
                try:
                    on_message(msg[0], msg[1], msg[2])
                except Exception:
                    pass
        self.inp.open_port(index)
        self.inp.set_callback(cb)
        self._open = True

    def close(self):
        if self._open:
            try:
                self.inp.cancel_callback()
                self.inp.close_port()
            except Exception:
                pass
        self._open = False


class MidiInput:
    """Lists and opens MIDI inputs. `on_note(note, velocity)` gets note-ons only."""

    def __init__(self, on_note):
        self.on_note = on_note
        self.error = ""
        self.backend = None
        self.current = ""
        try:
            self.backend = _WinMM() if sys.platform == "win32" else _RtMidi()
        except Exception as e:
            self.error = ("MIDI input needs the python-rtmidi package on this system."
                          if sys.platform != "win32" else f"MIDI is unavailable: {e}")

    @property
    def available(self):
        return self.backend is not None

    def ports(self):
        if not self.backend:
            return []
        try:
            return self.backend.ports()
        except Exception:
            return []

    def handle(self, status, d1, d2):
        """Raw MIDI message -> note-on callback. Public so it can be tested."""
        if status & 0xF0 == 0x90 and d2 > 0:
            self.on_note(int(d1), d2 / 127.0)

    def open(self, name):
        """Open the port with this name. Returns True on success."""
        self.close()
        ports = self.ports()
        if not self.backend or name not in ports:
            return False
        try:
            self.backend.open(ports.index(name), self.handle)
            self.current, self.error = name, ""
            return True
        except Exception as e:
            self.error = str(e)
            return False

    def close(self):
        if self.backend:
            self.backend.close()
        self.current = ""
