"""End-to-end engine tests against a synthetic recording with known ground truth.
Run with:  python -m pytest tests -q
"""
import os, sys, struct
import numpy as np
import pytest
import soundfile as sf

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from synth_song import make_song
from beatfoundry import analysis, drummer, render, kit
from beatfoundry.model import Project, Section, SR, INSTRUMENTS, METERS


@pytest.fixture(scope="module")
def song44():
    song, truth = make_song(bpm=96, meter=4)
    p, f = analysis.analyze("song.wav", song)
    return song, truth, p, f


def test_tempo_follows_performer(song44):
    song, truth, p, f = song44
    assert abs(p.bpm() - 96) < 2
    b = np.array(p.beats)
    err = np.array([np.min(np.abs(b - t)) for t in truth["beats"]])
    assert err.mean() < 0.012 and err.max() < 0.035     # tracks a +/-3% drifting tempo


def test_meter_and_downbeat(song44):
    song, truth, p, f = song44
    assert p.meter == "4/4"
    assert abs(p.beats[p.downbeat] - truth["beats"][0]) < 0.04


@pytest.mark.parametrize("kw,meter", [(dict(bpm=110, meter=3, seed=2), "3/4"),
                                      (dict(bpm=84, meter=4, shuffle=True, seed=3), "12/8")])
def test_other_meters(kw, meter):
    song, truth = make_song(**kw)
    p, f = analysis.analyze("x.wav", song)
    assert p.meter == meter
    assert abs(p.beats[p.downbeat] - truth["beats"][0]) < 0.04
    hits = drummer.generate(p)
    assert len(hits) > 100


def test_structure(song44):
    song, truth, p, f = song44
    got = [(s.kind, s.start_bar) for s in p.sections if s.kind != "break"]
    assert got == truth["sections"]
    assert abs(p.end_time - truth["end"]) < 0.04


def test_performance_is_musical(song44):
    song, truth, p, f = song44
    hits = drummer.generate(p)
    t = render.hit_times(p, hits)
    assert set(h.inst for h in hits) <= set(INSTRUMENTS)
    # a kick on (almost) every downbeat of the verses and choruses
    kicks = np.array([x for x, h in zip(t, hits) if h.inst == "kick"])
    downs = truth["beats"][16:truth["nbars"] * 4:4]
    assert np.mean([np.min(np.abs(kicks - d)) < 0.04 for d in downs]) > 0.95
    # crash at each chorus entrance, ride or open hats inside choruses
    crashes = np.array([x for x, h in zip(t, hits) if h.inst == "crash"])
    for kind, bar in truth["sections"]:
        if kind == "chorus":
            assert np.min(np.abs(crashes - truth["beats"][bar * 4])) < 0.04
    # choruses are played harder than verses
    def mean_vel(kind):
        v = []
        for i, (k, bar) in enumerate(truth["sections"]):
            if k == kind:
                a, z = truth["beats"][bar * 4], truth["beats"][bar * 4 + 16]
                v += [h.vel for x, h in zip(t, hits) if a <= x < z and h.inst in ("snare", "sidestick", "kick")]
        return np.mean(v)
    assert mean_vel("chorus") > mean_vel("verse") + 0.08
    # fills lead into choruses (toms or extra snares in the bar before)
    bar = truth["sections"][2][1]
    a, z = truth["beats"][bar * 4 - 2], truth["beats"][bar * 4]
    assert sum(1 for x, h in zip(t, hits) if a <= x < z - 0.02 and h.inst in ("snare", "tom1", "tom2", "floortom")) >= 2
    # the drummer ends with the performer and plays nothing afterwards
    assert abs(t.max() - truth["end"]) < 0.04
    assert hits[int(np.argmax(t))].inst in ("crash", "kick", "snare")


def test_settings_change_the_playing(song44):
    song, truth, p, f = song44
    base = drummer.generate(p)
    assert [(h.pos, h.inst) for h in drummer.generate(p)] == [(h.pos, h.inst) for h in base]  # deterministic
    assert len(drummer.DRUMMERS) == 51          # 50 drummers plus the neutral default
    seen = set()
    for style in list(drummer.DRUMMERS) + list(drummer.GROOVES):
        p.drummer.style = style
        h = drummer.generate(p)
        assert len(h) > 200, style
        seen.add(tuple(sorted((x.inst, round(x.pos, 2)) for x in h)))
    assert len(seen) >= 45                       # presets really do play differently
    for dr in drummer.DRUMMERS.values():
        assert dr["groove"] in drummer.GROOVES and set(dr["knobs"]) <= set(p.drummer.__dataclass_fields__)
    p.drummer.style = drummer.DEFAULT_DRUMMER
    p.drummer.complexity = 0.0
    lo = len(drummer.generate(p))
    p.drummer.complexity = 1.0
    hi = len(drummer.generate(p))
    assert hi > lo
    p.drummer.complexity = 0.5
    p.drummer.intensity = 0.1
    soft = np.mean([h.vel for h in drummer.generate(p)])
    p.drummer.intensity = 1.0
    loud = np.mean([h.vel for h in drummer.generate(p)])
    assert loud > soft + 0.15
    p.drummer.intensity = 0.6
    p.drummer.fills = 0.0
    nofill = sum(h.inst.startswith(("tom", "floor")) for h in drummer.generate(p))
    assert nofill == 0
    p.drummer.fills = 0.5


def test_editing(song44):
    song, truth, p, f = song44
    import copy
    q = copy.deepcopy(p)
    t_ch = q.bar_time(q.sections[2].start_bar)
    analysis.regrid(q, f, analysis.halve)
    assert abs(q.bpm() - 48) < 1.5
    assert abs(q.bar_time(q.sections[2].start_bar) - t_ch) < 2.6   # same place in the song
    analysis.regrid(q, f, analysis.double)
    assert abs(q.bpm() - 96) < 2
    q.bar_overrides["6"] = "tacet"
    hits = drummer.generate(q)
    a, z = q.bar_time(6), q.bar_time(7)
    assert not [1 for x in render.hit_times(q, hits) if a + 0.03 <= x < z - 0.03]
    for m, (bpb, sub) in METERS.items():       # every meter generates without error
        def setm(pp, bpb=bpb, sub=sub):
            pp.beats_per_bar, pp.subdivision = bpb, sub
        analysis.regrid(q, f, setm)
        assert q.meter == m and len(drummer.generate(q)) > 50


def test_render_export_and_project(song44, tmp_path):
    song, truth, p, f = song44
    hits = drummer.generate(p)
    k = kit.builtin_kit()
    stems = render.render_stems(p, hits, k, len(song))
    room = render.render_room(stems)
    assert np.abs(stems["kick"]).max() > 0.2 and np.abs(room).max() > 0.001
    files = render.export_all(p, song, stems, room, hits, str(tmp_path), "Song")
    names = [os.path.basename(x) for x in files]
    assert "Song - Full Mix.wav" in names and "Song - Drums.wav" in names and "Song - Drums.mid" in names
    assert sum("Stems" in x for x in files) >= 6
    mix, sr = sf.read(str(tmp_path / "Song - Full Mix.wav"))
    drums, _ = sf.read(str(tmp_path / "Song - Drums.wav"))
    assert sr == SR and len(mix) == len(song) == len(drums)
    assert np.abs(mix).max() <= 1.0 and np.abs(drums).max() > 0.1
    # stems sum back to the drum mix (before the limiter engages)
    total = sum(sf.read(x)[0] for x in files if "Stems" in x)
    quiet = np.abs(drums).max(axis=1) < 0.7
    assert np.abs(total[quiet] - drums[quiet]).max() < 0.02
    # MIDI: valid file whose note times match the audio hit times through the tempo map
    times = _midi_note_times(str(tmp_path / "Song - Drums.mid"))
    ht = np.sort(render.hit_times(p, hits))
    assert len(times) == len(hits)
    assert np.abs(np.sort(times) - ht).max() < 0.004
    # project round trip
    p.bar_overrides["3"] = "fill"
    p.mixer["snare"].volume_db = -4.5
    path = str(tmp_path / "song.bfproj")
    p.save(path)
    q = Project.load(path)
    assert q.to_dict() == p.to_dict()
    assert [(h.pos, h.inst, h.vel) for h in drummer.generate(q)] == [(h.pos, h.inst, h.vel) for h in drummer.generate(p)]
    del p.bar_overrides["3"]


def test_sample_kit(tmp_path):
    x = np.sin(np.arange(4000) / 9.0) * np.linspace(1, 0, 4000)
    sf.write(str(tmp_path / "Kick 1.wav"), x, 48000)
    sf.write(str(tmp_path / "snare_a.wav"), x, 44100)
    k, found = kit.load_sample_kit(str(tmp_path))
    assert found == ["kick", "snare"]
    assert all(i in k.samples or i in k.layers for i in INSTRUMENTS)
    assert np.isfinite(k.get("kick", 0.8, 0)).all() and np.isfinite(k.get("ride", 0.8, 0)).all()      # the rest falls back to the built-in kit


def _midi_note_times(path, status=0x99):
    d = open(path, "rb").read()
    assert d[:4] == b"MThd"
    ppq = struct.unpack(">H", d[12:14])[0]
    assert d[14:18] == b"MTrk"
    i, end = 22, 22 + struct.unpack(">I", d[18:22])[0]
    tick, tempo, t, out, last_tick = 0, 500000, 0.0, [], 0
    while i < end:
        v = 0
        while True:
            c = d[i]; i += 1
            v = (v << 7) | (c & 0x7F)
            if not c & 0x80:
                break
        tick += v
        t += (tick - last_tick) * tempo / 1e6 / ppq
        last_tick = tick
        st = d[i]
        if st == 0xFF:
            typ, ln = d[i + 1], d[i + 2]
            if typ == 0x51:
                tempo = int.from_bytes(d[i + 3:i + 6], "big")
            i += 3 + ln
        else:
            if st == status:
                out.append(t)
            i += 3
    return np.array(out)


def test_m4a_import_uses_bundled_ffmpeg(tmp_path):
    import subprocess
    exe = render.find_ffmpeg()
    assert exe, "bundled FFmpeg missing"
    t = np.arange(SR * 5) / SR
    wav = str(tmp_path / "a.wav"); m4a = str(tmp_path / "voice memo.m4a")
    sf.write(wav, 0.3 * np.sin(2 * np.pi * 220 * t), 48000)
    subprocess.run([exe, "-v", "error", "-i", wav, "-c:a", "aac", m4a], check=True)
    y = render.load_audio(m4a)
    assert y.dtype == np.float32 and y.shape[1] == 2
    assert abs(len(y) / SR - 5 * SR / 48000) < 0.1 and np.abs(y).max() > 0.1
    mono48 = render.load_audio(wav)              # mono, other sample rate, direct path
    assert mono48.shape[1] == 2 and abs(len(mono48) - len(t) * SR / 48000) < 50
    with pytest.raises(Exception):
        render.load_audio(str(tmp_path / "missing.m4a"))


def test_user_played_hits(song44):
    import copy
    song, truth, p, f = song44
    q = copy.deepcopy(p)
    base = drummer.generate(q)
    bar = 14
    pos0 = q.downbeat + bar * q.beats_per_bar
    q.user_hits = [[pos0 + 0.5, "tom1", 0.9], [pos0 + 1.0, "crash", 1.0]]
    h = drummer.generate(q)
    assert len(h) == len(base) + 2 and sum(x.user for x in h) == 2       # added on top
    q.user_replace = True
    h = drummer.generate(q)
    in_bar = [x for x in h if pos0 - 1e-6 <= x.pos < pos0 + q.beats_per_bar - 1e-6]
    assert len(in_bar) == 2 and all(x.user for x in in_bar)              # drummer sits out that bar
    t_before = float(q.pos_to_time(q.user_hits[0][0]))
    analysis.regrid(q, f, analysis.halve)                               # hits stay at the same moment
    assert abs(float(q.pos_to_time(q.user_hits[0][0])) - t_before) < 0.01
    assert Project.from_dict(q.to_dict()).user_hits == q.user_hits


def test_midi_input_and_live_pads():
    from beatfoundry.midi import MidiInput, DEFAULT_NOTE_MAP
    from beatfoundry.audio import Player
    got = []
    m = MidiInput(lambda n, v: got.append((n, round(v, 2))))
    m.handle(0x99, 38, 127)      # note-on, channel 10
    m.handle(0x90, 36, 64)       # note-on, channel 1
    m.handle(0x99, 38, 0)        # note-on with velocity 0 = note-off
    m.handle(0x89, 38, 0)        # note-off
    m.handle(0xB0, 4, 90)        # hi-hat pedal controller: ignored
    assert got == [(38, 1.0), (36, 0.5)]
    assert DEFAULT_NOTE_MAP[36] == "kick" and DEFAULT_NOTE_MAP[38] == "snare" and DEFAULT_NOTE_MAP[46] == "openhat"
    assert isinstance(m.ports(), list)
    pl = Player()
    pl.kit = kit.builtin_kit()
    pl.trigger("openhat", 0.9); pl.trigger("snare", 0.9)
    out = np.zeros((512, 2), np.float32)
    pl._callback(out, 512, None, None)                 # sounds even with no song loaded
    assert np.abs(out).max() > 0.05
    pl.trigger("hihat", 0.8)                           # chokes the open hat
    assert max(len(v[1]) for v in pl._voices if v[0] == "openhat") <= 400
    pl.close()


def test_output_device_selection(monkeypatch):
    """Device switching against a stand-in for the sounddevice library."""
    import sys, types
    from beatfoundry import audio
    opened = []

    class FakeStream:
        latency = 0.02
        def __init__(self, device=None, **kw):
            if device == 3:
                raise RuntimeError("device busy")
            opened.append(device)
        def start(self): pass
        def stop(self): pass
        def close(self): pass
    devs = [dict(name="Microsoft Sound Mapper - Output", hostapi=0, max_output_channels=2),
            dict(name="Speakers (Realtek)", hostapi=0, max_output_channels=2),
            dict(name="Headphones (WH-1000XM4 Stereo)", hostapi=0, max_output_channels=2),
            dict(name="Broken", hostapi=0, max_output_channels=2),
            dict(name="Microphone", hostapi=0, max_output_channels=0),
            dict(name="Headphones (WH-1000XM4 Stereo)", hostapi=1, max_output_channels=2)]
    fake = types.SimpleNamespace(OutputStream=FakeStream, query_devices=lambda: devs,
                                 default=types.SimpleNamespace(hostapi=0),
                                 _terminate=lambda: None, _initialize=lambda: None)
    monkeypatch.setitem(sys.modules, "sounddevice", fake)
    pl = audio.Player()
    assert opened == [None] and pl.device == "" and pl.stream is not None
    assert pl.output_devices() == ["Speakers (Realtek)", "Headphones (WH-1000XM4 Stereo)", "Broken"]
    assert pl.open("Headphones (WH-1000XM4 Stereo)") and opened[-1] == 2 and pl.device.startswith("Headphones")
    assert pl.rescan()[1].startswith("Headphones") and opened[-1] == 2      # stays on the chosen device
    assert not pl.open("Broken") and pl.device == "" and opened[-1] is None and "Could not open" in pl.error
    assert not pl.open("Unplugged thing") and pl.stream is not None and "not connected" in pl.error
    pl.close()
    assert pl.stream is None


def test_genre_kits(song44):
    song, truth, p, f = song44
    assert len(kit.KITS) >= 17
    for want in ("Post-Punk", "Hardcore", "Metal", "Garage Rock", "Big Band", "Reggae", "Motorik"):
        assert want in kit.KITS
    def centroid(x):
        s = np.abs(np.fft.rfft(x)); fr = np.fft.rfftfreq(len(x), 1 / SR)
        return float((s * fr).sum() / s.sum())
    def length(x):                                   # seconds until the sound has died away
        e = np.abs(x); return float(np.nonzero(e > 0.02 * e.max())[0][-1]) / SR
    # the default kit is real recorded drums with velocity layers and round robins
    studio = kit.builtin_kit()
    assert studio.recorded and set(studio.layers) == set(INSTRUMENTS)
    assert all(len(studio.layers[i]) >= 2 and len(studio.layers[i][0]) >= 2 for i in INSTRUMENTS)
    assert os.path.exists(os.path.join(kit.STUDIO_DIR, "CREDITS.txt"))
    soft, hard = studio.get("snare", 0.2, 0), studio.get("snare", 0.95, 0)
    assert np.abs(hard).max() > 4 * np.abs(soft).max()
    assert centroid(hard) != centroid(soft)                      # a different recording, not just louder
    assert not np.array_equal(studio.get("hihat", 0.5, 0), studio.get("hihat", 0.5, 1))   # round robin
    sounds = set()
    for name, spec in kit.KITS.items():
        k = kit.builtin_kit(name)
        assert k.recorded == (spec.get("engine") != "synth"), name
        for inst in INSTRUMENTS:
            x = k.one(inst)
            assert np.isfinite(x).all() and 0.5 < np.abs(x).max() <= 0.91, (name, inst)
            assert np.isfinite(k.get(inst, 0.1, 3)).all() and np.isfinite(k.get(inst, 1.0, 7)).all()
        sounds.add(tuple(round(v) for i in ("kick", "snare", "tom1", "hihat")
                         for v in (centroid(k.one(i)), 1000 * length(k.one(i)))) + (k.room_gain, k.room_decay))
    assert len(sounds) == len(kit.KITS)             # every kit really sounds different
    g = lambda n, i: kit.builtin_kit(n).one(i)
    assert centroid(g("Metal", "kick")) > centroid(g("Reggae", "kick")) * 1.3          # clicky vs round
    assert centroid(g("Classic Rock", "tom1")) < centroid(g("Foundry Studio", "tom1")) # tuned down
    assert length(g("Motorik", "kick")) < length(g("Foundry Studio", "kick")) * 0.75   # damped
    assert length(g("Hip-Hop 808", "kick")) > length(g("Motorik", "kick")) * 2         # boom vs dry
    assert length(g("80s Gated", "snare")) < 0.23 and length(g("Post-Punk", "snare")) < 0.17
    assert centroid(g("Indie Lo-Fi", "crash")) < centroid(g("Foundry Studio", "crash"))
    # the kit's room character carries into the render
    hits = drummer.generate(p)
    stems = render.render_stems(p, hits, kit.builtin_kit("Motorik"), len(song))
    dry = render.render_room(stems, decay=kit.builtin_kit("Motorik").room_decay, gain=kit.builtin_kit("Motorik").room_gain)
    big = render.render_room(stems, decay=kit.builtin_kit("Classic Rock").room_decay, gain=kit.builtin_kit("Classic Rock").room_gain)
    assert np.sqrt(np.mean(big ** 2)) > 3 * np.sqrt(np.mean(dry ** 2))
    q = Project.from_dict({**p.to_dict(), "kit_name": "Reggae"})
    assert q.kit_name == "Reggae" and Project.from_dict(p.to_dict()).kit_name == "Foundry Studio"


@pytest.fixture(scope="module")
def chorded(song44):
    import copy
    from beatfoundry import chords
    song, truth, p, f = song44
    q = copy.deepcopy(p)
    r = chords.detect_chords(q, f.y)
    q.chords, q.key = r["beats"], r["key"]
    return q, r, song, f


def test_chord_detection(chorded):
    from beatfoundry import chords
    q, r, song, f = chorded
    assert r["key"] in ("C major", "A minor") and abs(r["tuning_cents"]) < 15
    assert len(q.chords) == len(q.beats) - 1
    expect = (["Am", "F", "C", "G"] * 2 + ["C", "G", "Dm", "F"] * 2) * 2 + ["Em", "D", "Em", "E"] * 2 + ["C", "G", "Dm", "F"] * 2
    right = 0
    for b, want in enumerate(expect):
        i = q.downbeat + (b + 4) * 4
        right += all(c == want for c in q.chords[i:i + 4])
    assert right / len(expect) > 0.9
    assert chords.chord_tones("Am7") == [9, 0, 4, 7] and chords.chord_tones("N") == []
    assert "Dm" in chords.diatonic_chords("D minor") and "Gm" in chords.diatonic_chords("D minor")
    assert chords.segments(["C", "C", "G", "N"]) == [[0, "C", 2], [2, "G", 1], [3, "N", 1]]


def test_keyboard_player(chorded):
    import copy
    from beatfoundry import keys, chords
    from beatfoundry.model import KEY_STYLES, KEY_SOUNDS
    q, r, song, f = chorded
    q = copy.deepcopy(q)
    # default: a quiet pad that holds a chord across bars instead of re-striking it
    assert (q.keys.sound, q.keys.style, q.keys.busy) == ("Warm Pad", "Sustained chords", 0.0) and q.mixer["keys"].volume_db == -9
    bar = 30
    i = q.downbeat + bar * 4
    q.chords[i:i + 12] = ["C"] * 12                      # three bars of one chord
    pad = keys.generate_keys(q)
    inside = [n for n in pad if i - 1e-6 <= n.pos < i + 12 - 1e-6]
    assert len(inside) <= 4 and all(n.dur > 11 for n in inside)
    q.keys.sound = "Electric Piano"                      # a struck sound decays, so it is played again each bar
    assert len([n for n in keys.generate_keys(q) if i - 1e-6 <= n.pos < i + 12 - 1e-6]) >= 9
    q.keys.intensity, q.keys.busy = 0.5, 0.4
    counts = {}
    for style in KEY_STYLES:
        q.keys.style = style
        notes = keys.generate_keys(q)
        counts[style] = len(notes)
        assert len(notes) > 120, style
        t0, t1 = keys.key_times(q, notes)
        assert (t1 > t0).all() and t0.min() >= 0
        wrong = 0
        for n in notes[:-6]:                                   # every note belongs to the chord sounding there
            pcs = chords.chord_tones(q.chord_at(n.pos if abs(n.pos - round(n.pos)) > 0.2 else round(n.pos)))
            wrong += (n.midi % 12) not in pcs
        assert wrong / len(notes) < 0.03, (style, wrong)
        assert 30 <= min(n.midi for n in notes) and max(n.midi for n in notes) <= 96
        assert abs(t0.max() - q.end_time) < 0.1                # ends with the performer
    assert counts["Driving eighths"] > counts["Sustained chords"] * 1.5
    q.keys.style = "Rhythmic comping"
    q.keys.busy = 0.0; lo = len(keys.generate_keys(q))
    q.keys.busy = 1.0; hi = len(keys.generate_keys(q))
    assert hi > lo
    q.keys.register = 1
    up = np.mean([n.midi for n in keys.generate_keys(q)])
    q.keys.register = -1
    assert up - np.mean([n.midi for n in keys.generate_keys(q)]) > 18
    q.keys.register = 0
    # rests where there is no chord, and when switched off
    bar = 14
    i = q.downbeat + bar * 4
    q.chords[i:i + 4] = ["N"] * 4
    t0, _ = keys.key_times(q, keys.generate_keys(q))
    assert not ((t0 > q.bar_time(bar) + 0.05) & (t0 < q.bar_time(bar + 1) - 0.05)).any()
    q.keys.enabled = False
    assert keys.generate_keys(q) == []
    q.keys.enabled = True
    # chords stay at the same moment when the grid changes
    c_before = q.chord_at(float(q.time_to_pos(q.bar_time(20) + 0.2)))
    t = q.bar_time(20) + 0.2
    analysis.regrid(q, f, analysis.halve)
    assert q.chord_at(float(q.time_to_pos(t))) == c_before and len(q.chords) == len(q.beats) - 1
    for m, (bpb, sub) in METERS.items():
        def setm(pp, bpb=bpb, sub=sub):
            pp.beats_per_bar, pp.subdivision = bpb, sub
        analysis.regrid(q, f, setm)
        for style in KEY_STYLES:
            q.keys.style = style
            assert len(keys.generate_keys(q)) > 20, (m, style)


def test_keyboard_sounds_and_export(chorded, tmp_path):
    from beatfoundry import keys
    from beatfoundry.model import KEY_SOUNDS
    q, r, song, f = chorded
    notes = keys.generate_keys(q)
    n = len(song)
    seen = set()
    for sound in KEY_SOUNDS:
        q.keys.sound = sound
        x = keys.render_keys(q, notes, n)
        assert x.shape == (n, 2) and np.isfinite(x).all()
        rms = float(np.sqrt(np.mean(x ** 2)))
        assert 0.005 < rms < 0.25 and np.abs(x).max() < 1.0, (sound, rms)
        seen.add(round(rms, 4))
    assert len(seen) == len(KEY_SOUNDS)
    q.keys.sound = "Electric Piano"
    hits = drummer.generate(q)
    stems = render.render_stems(q, hits, kit.builtin_kit(), n)
    room = render.render_room(stems)
    stems["keys"] = keys.render_keys(q, notes, n)
    files = render.export_all(q, song, stems, room, hits, str(tmp_path), "S", stem_files=False, key_notes=notes)
    names = sorted(os.path.basename(x) for x in files)
    assert names == ["S - Drums.mid", "S - Drums.wav", "S - Full Mix.wav", "S - Keys.mid", "S - Keys.wav"]
    full = sf.read(str(tmp_path / "S - Full Mix.wav"))[0]
    drums = sf.read(str(tmp_path / "S - Drums.wav"))[0]
    only = sf.read(str(tmp_path / "S - Keys.wav"))[0]
    assert np.abs(only).max() > 0.02
    no_keys = render.mixdown(q, song, stems, room, with_keys=False)
    assert np.abs(full - no_keys).max() > 0.01                  # the keyboard is in the full mix
    assert np.allclose(drums, render.mixdown(q, song, stems, room, with_song=False, with_keys=False), atol=1e-4)
    q.mixer["keys"].mute = True
    assert np.abs(render.mixdown(q, song, stems, room, with_song=False, with_drums=False)).max() == 0
    q.mixer["keys"].mute = False
    times = _midi_note_times(str(tmp_path / "S - Keys.mid"), status=0x90)
    t0, _ = keys.key_times(q, notes)
    assert len(times) == len(notes) and np.abs(np.sort(times) - np.sort(t0)).max() < 0.004
    back = Project.from_dict(q.to_dict())
    assert back.chords == q.chords and back.key == q.key and back.keys == q.keys


def test_sections_follow_the_chords():
    """One groove for most of the song, with a short passage on another chord: the chords, not the
    loudness, must find it (this is the shape of a real song that used to come out as all chorus)."""
    import synth_song as ss
    rng = np.random.default_rng(4)
    plan = [("Dm", 16), ("Gm", 4), ("Dm", 8), ("Gm", 4), ("Dm", 12)]
    ss.CHORDS.setdefault("Gm", [98, 146.8, 196, 233.1, 293.7])
    bpm, bars = 104, sum(n for _, n in plan)
    ib = 60 / bpm
    y = np.zeros(int((bars * 4 * ib + 4) * SR))
    bar = 0
    for chord, n in plan:
        for b in range(n):
            for s in (0, 1, 1.5, 2.5, 3, 3.5):
                t0 = 0.6 + ((bar + b) * 4 + s) * ib
                for j, fq in enumerate(ss.CHORDS[chord]):
                    st = int((t0 + j * 0.006) * SR)
                    x = ss.pluck(fq, 0.8, rng) * (1.0 if s == 0 else 0.7)
                    y[st:st + len(x)] += x[: len(y) - st]
        bar += n
    song = np.stack([y, y], axis=1).astype(np.float32) / np.abs(y).max() * 0.6
    p, f = analysis.analyze("vamp.wav", song)
    assert p.key.startswith("D") or p.key.startswith("F") or p.key.startswith("G")
    got = [(s.kind, s.start_bar) for s in p.sections if s.kind != "break"]
    starts = [b for _, b in got]
    for want in (16, 20, 28, 32):                    # every change of chord is a section boundary
        assert any(abs(b - want) <= 1 for b in starts), (want, got)
    kinds = {b: k for k, b in got}
    gm = [k for k, b in got if any(abs(b - w) <= 1 for w in (16, 28))]
    assert gm and all(k == "chorus" for k in gm), got
    assert got[0][0] == "verse"
