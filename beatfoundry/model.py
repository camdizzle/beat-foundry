"""Project data model. Everything here is plain data that serialises to JSON."""
from __future__ import annotations
from dataclasses import dataclass, field, asdict
import json
import os
import numpy as np

SR = 44100
INSTRUMENTS = ["kick", "snare", "sidestick", "hihat", "openhat", "ride",
               "crash", "tom1", "tom2", "floortom"]
INSTRUMENT_NAMES = {"kick": "Kick", "snare": "Snare", "sidestick": "Side Stick",
                    "hihat": "Hi-Hat", "openhat": "Open Hat", "ride": "Ride",
                    "crash": "Crash", "tom1": "Tom 1", "tom2": "Tom 2",
                    "floortom": "Floor Tom"}
SECTION_TYPES = ["intro", "verse", "prechorus", "chorus", "bridge", "solo", "break", "outro"]
SECTION_NAMES = {"intro": "Intro", "verse": "Verse", "prechorus": "Pre-Chorus",
                 "chorus": "Chorus", "bridge": "Bridge", "solo": "Solo",
                 "break": "Break", "outro": "Outro"}
METERS = {"4/4": (4, 2), "3/4": (3, 2), "6/8": (2, 3), "12/8": (4, 3)}
TRACKS = INSTRUMENTS + ["keys"]          # everything the app plays itself
CHANNELS = ["song"] + INSTRUMENTS + ["room", "keys", "master"]
KEY_SOUNDS = ["Electric Piano", "Acoustic Piano", "Organ", "Warm Pad", "Strings"]
KEY_STYLES = ["Sustained chords", "Gentle ballad", "Rhythmic comping", "Driving eighths", "Arpeggios"]
DEFAULT_MIX = {  # volume dB, pan (-1..1), drummer's perspective
    "song": (0, 0), "kick": (0, 0), "snare": (-1, 0), "sidestick": (-3, 0),
    "hihat": (-9, -0.3), "openhat": (-10, -0.3), "ride": (-9, 0.35),
    "crash": (-8, -0.2), "tom1": (-3, -0.25), "tom2": (-3, 0.1),
    "floortom": (-3, 0.4), "room": (-12, 0), "keys": (-9, 0), "master": (0, 0)}


@dataclass
class Section:
    kind: str = "verse"
    start_bar: int = 0
    intensity: float = 0.0   # offset added to the global intensity (-0.5..0.5)
    fill: bool = True        # play a fill at the end of this section


@dataclass
class Channel:
    volume_db: float = 0.0
    pan: float = 0.0
    mute: bool = False
    solo: bool = False


@dataclass
class Drummer:
    style: str = "Session Pro (neutral)"
    intensity: float = 0.6
    complexity: float = 0.5
    fills: float = 0.5
    ghost: float = 0.3
    swing: float = 0.0
    humanize: float = 0.4
    feel: float = 0.0        # ms; positive = laid-back backbeat
    dynamics: float = 0.6    # how strongly the drums follow the recording's loudness
    follow: float = 0.4      # how strongly the kick follows the strumming accents
    ending: bool = True
    seed: int = 1


@dataclass
class Keys:
    """The keyboard player. Defaults to a quiet background texture."""
    enabled: bool = True
    sound: str = "Warm Pad"
    style: str = "Sustained chords"
    intensity: float = 0.3
    busy: float = 0.0
    register: int = 0        # octaves up or down


@dataclass
class Project:
    audio_path: str = ""
    duration: float = 0.0
    song_gain: float = 1.0
    beats: list = field(default_factory=list)      # beat times in seconds, whole file
    downbeat: int = 0                              # index in beats of bar 1
    beats_per_bar: int = 4
    subdivision: int = 2                           # 2 = straight, 3 = triplet feel
    end_time: float = 0.0                          # last strong strum; drums end here
    sections: list = field(default_factory=list)
    bar_energy: list = field(default_factory=list)
    accents: list = field(default_factory=list)    # per bar, strum strength per step
    bar_overrides: dict = field(default_factory=dict)  # "bar" -> "fill" | "tacet"
    drummer: Drummer = field(default_factory=Drummer)
    mixer: dict = field(default_factory=lambda: {
        c: Channel(*DEFAULT_MIX[c]) for c in CHANNELS})
    kit_path: str = ""                              # folder of the user's own samples, if used
    kit_name: str = "Foundry Studio"                # built-in kit
    chords: list = field(default_factory=list)      # one chord name per beat ("N" = none)
    key: str = ""
    keys: Keys = field(default_factory=Keys)
    user_hits: list = field(default_factory=list)   # [beat position, instrument, velocity] played in by the user
    user_replace: bool = False                      # user's bars replace the drummer instead of adding to it

    # ---- derived helpers -------------------------------------------------
    @property
    def meter(self) -> str:
        for k, v in METERS.items():
            if v == (self.beats_per_bar, self.subdivision):
                return k
        return "4/4"

    @property
    def steps_per_beat(self) -> int:
        return 4 if self.subdivision == 2 else 3

    @property
    def n_bars(self) -> int:
        return max(0, (len(self.beats) - 1 - self.downbeat) // self.beats_per_bar)

    def pos_to_time(self, pos):
        return np.interp(pos, np.arange(len(self.beats)), self.beats)

    def time_to_pos(self, t):
        return np.interp(t, self.beats, np.arange(len(self.beats)))

    def bar_time(self, bar: int) -> float:
        i = min(max(self.downbeat + bar * self.beats_per_bar, 0), len(self.beats) - 1)
        return float(self.beats[i])

    def time_to_bar(self, t: float) -> int:
        pos = float(self.time_to_pos(t))
        return int(np.floor((pos - self.downbeat) / self.beats_per_bar + 1e-6))

    def bpm(self) -> float:
        if len(self.beats) < 2:
            return 0.0
        return 60.0 / float(np.median(np.diff(self.beats)))

    def chord_at(self, pos: float) -> str:
        i = int(np.floor(pos + 1e-6))
        return self.chords[i] if 0 <= i < len(self.chords) else "N"

    def section_at_bar(self, bar: int) -> int:
        idx = 0
        for i, s in enumerate(self.sections):
            if s.start_bar <= bar:
                idx = i
        return idx

    # ---- serialisation ---------------------------------------------------
    def to_dict(self) -> dict:
        d = asdict(self)
        d["format"] = "beatfoundry-project"
        d["version"] = 3
        return d

    @staticmethod
    def from_dict(d: dict) -> "Project":
        if d.get("format") != "beatfoundry-project":
            raise ValueError("This is not a Beat Foundry project file.")
        p = Project()
        for k in ("audio_path", "duration", "song_gain", "beats", "downbeat",
                  "beats_per_bar", "subdivision", "end_time", "bar_energy",
                  "accents", "kit_path", "kit_name", "user_replace", "chords", "key"):
            if k in d:
                setattr(p, k, d[k])
        p.bar_overrides = {str(k): v for k, v in d.get("bar_overrides", {}).items()}
        p.user_hits = [[float(a), str(b), float(c)] for a, b, c in d.get("user_hits", []) if b in INSTRUMENTS]
        p.sections = [Section(**s) for s in d.get("sections", [])]
        known = Drummer.__dataclass_fields__
        p.drummer = Drummer(**{k: v for k, v in d.get("drummer", {}).items() if k in known})
        kk = Keys.__dataclass_fields__
        p.keys = Keys(**{k: v for k, v in d.get("keys", {}).items() if k in kk})
        for c, v in d.get("mixer", {}).items():
            if c in p.mixer:
                p.mixer[c] = Channel(**v)
        return p

    def save(self, path: str):
        d = self.to_dict()
        # store the recording relative to the project too, so folders can be moved
        try:
            d["audio_rel"] = os.path.relpath(self.audio_path, os.path.dirname(os.path.abspath(path)))
        except ValueError:
            d["audio_rel"] = ""
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f, indent=1)
        os.replace(tmp, path)

    @staticmethod
    def load(path: str) -> "Project":
        with open(path, "r", encoding="utf-8") as f:
            d = json.load(f)
        p = Project.from_dict(d)
        if not os.path.exists(p.audio_path) and d.get("audio_rel"):
            alt = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(path)), d["audio_rel"]))
            if os.path.exists(alt):
                p.audio_path = alt
        return p
