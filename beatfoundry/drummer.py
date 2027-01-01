"""The drummer: turns the analysed song into a played performance.

Output is a list of Hit objects positioned in *beats* on the recording's own
tempo map, so every note lands with the performer, however the tempo moves.
"""
from __future__ import annotations
from dataclasses import dataclass
import numpy as np

from .model import Project

@dataclass
class Hit:
    pos: float        # position in beats (index into Project.beats, fractional)
    inst: str
    vel: float        # 0..1
    dt: float = 0.0   # human timing offset in seconds
    user: bool = False  # played in by the user (pads / MIDI), not generated


def _s(**k):
    return k

# Groove templates. 4/4 kick variants run from simple to busy; 16 steps = sixteenth notes.
GROOVES = {
    "Pop Rock": _s(
        desc="Solid backbeat, ride in the chorus",
        kick=["x.......x.......", "x.......x.x.....", "x.....x.x.......", "x.....x.x.x...x."],
        snare="....x.......x...", hat="8", chorus="ride", soft=False),
    "Singer-Songwriter": _s(
        desc="Side-stick verses that open up for the chorus",
        kick=["x...............", "x.......x.......", "x.....x.x.......", "x.....x.x.....x."],
        snare="....x.......x...", hat="8", chorus="open", soft=True),
    "Folk Train": _s(
        desc="Rolling train beat on the snare",
        kick=["x.......x.......", "x.......x.......", "x.....x.x.......", "x.....x.x.....x."],
        snare="train", hat="foot", chorus="open", soft=False),
    "Ballad": _s(
        desc="Spacious and patient, big in the chorus",
        kick=["x...............", "x.........x.....", "x.....x...x.....", "x.....x.x.x....."],
        snare="....x.......x...", hat="8", chorus="ride", soft=True),
    "Indie Drive": _s(
        desc="Four-on-the-floor push with open hats",
        kick=["x...x...x...x...", "x...x...x...x...", "x...x...x.x.x...", "x...x.x.x...x.x."],
        snare="....x.......x...", hat="8", chorus="open", soft=False),
    "Funk Pocket": _s(
        desc="Sixteenth hats, syncopated kick, ghost notes",
        kick=["x.........x.....", "x..x......x.....", "x..x..x...x..x..", "x..x..x..xx..x.."],
        snare="....x.......x...", hat="16", chorus="open", soft=False),
    "Country Two-Step": _s(
        desc="Boom-chick with off-beat hats",
        kick=["x.......x.......", "x.......x.......", "x.......x.....x.", "x.....x.x.....x."],
        snare="....x.......x...", hat="off", chorus="ride", soft=False),
    "Half-Time": _s(
        desc="Heavy backbeat on three",
        kick=["x...............", "x.....x.........", "x.....x......x..", "x..x..x......xx."],
        snare="........x.......", hat="8", chorus="ride", soft=False),
    "Blues Shuffle": _s(
        desc="Swung eighths with a lazy backbeat",
        kick=["x.......x.......", "x.......x.x.....", "x.....x.x.......", "x.....x.x.....x."],
        snare="....x.......x...", hat="8", chorus="ride", soft=False, swing=0.66),
    "Motown Soul": _s(
        desc="Snare on every beat, bouncing kick",
        kick=["x.......x.......", "x.....x.x.......", "x.....x.x.x.....", "x..x..x.x.x...x."],
        snare="x...x...x...x...", hat="8", chorus="open", soft=False),
    "Punk": _s(
        desc="Fast, loud, driving eighths",
        kick=["x.....x.x.......", "x.....x.x...x...", "x.x...x.x.x.....", "x.x...x.x.x...x."],
        snare="....x.......x...", hat="8", chorus="open", soft=False),
    "Metal": _s(
        desc="Double-kick power",
        kick=["x...x...x...x...", "x.x.x.x.x.x.x.x.", "xxxxxxxxxxxxxxxx", "xxxxxxxxxxxxxxxx"],
        snare="....x.......x...", hat="4", chorus="ride", soft=False),
    "Jazz Swing": _s(
        desc="Ride cymbal swing with comping",
        kick=["................", "x...............", "x.........x.....", "x.....x...x..x.."],
        snare="comp", hat="jazz", chorus="ride", soft=False, swing=0.66),
    "One Drop": _s(
        desc="Reggae one drop: the weight lands on three",
        kick=["........x.......", "........x.......", "........x.....x.", "x.......x.....x."],
        snare="........x.......", hat="8", chorus="open", soft=True, stick=True),
}

# ---------------------------------------------------------------------------
# Drummer presets: 50 well-known players, each approximated by a groove
# template, performance settings and a few playing habits. These are stylistic
# sketches "in the manner of", not transcriptions.
#   (name, known for, groove, intensity, complexity, fills, ghost, swing, humanize, feel ms, description, habits)
_D = [
    ("Session Pro (neutral)", "House default", "Pop Rock", .60, .50, .50, .30, 0, .40, 0, "Balanced, supportive pop-rock playing", {}),
    ("John Bonham", "Led Zeppelin", "Pop Rock", .88, .60, .60, .35, .10, .50, 8, "Huge, behind-the-beat power with sloshy hats and tom thunder", dict(open_verse=True, fill_w=[.1, .6, .25, .05])),
    ("Neil Peart", "Rush", "Pop Rock", .75, .90, .90, .20, 0, .15, 0, "Precise, composed parts with long tom runs", dict(fill_w=[.1, .65, .2, .05], fill_dense=.3)),
    ("Keith Moon", "The Who", "Pop Rock", .92, 1.0, 1.0, .30, 0, .85, -4, "Wild, crashing, constant fills", dict(crash_ride=True, fill_w=[.25, .45, .2, .1], fill_dense=.35)),
    ("Ringo Starr", "The Beatles", "Pop Rock", .50, .30, .40, .10, .15, .55, 6, "Song-first feel with a slight swing and tumbling tom fills", dict(fill_w=[.05, .25, .65, .05])),
    ("Charlie Watts", "The Rolling Stones", "Pop Rock", .55, .25, .25, .10, .12, .55, 10, "Lean, laid-back rock and roll", dict(fill_w=[.6, .1, .2, .1])),
    ("Dave Grohl", "Nirvana", "Pop Rock", .96, .45, .60, .10, 0, .30, 0, "Maximum-force rock with crash-riding choruses", dict(crash_ride=True, open_verse=True, fill_w=[.6, .2, .15, .05], fill_dense=.2)),
    ("Travis Barker", "Blink-182", "Punk", .90, .85, .85, .40, 0, .20, -4, "Fast punk drive, tight snare rolls and crash-riding", dict(crash_ride=True, fill_w=[.6, .15, .15, .1], fill_dense=.35)),
    ("Stewart Copeland", "The Police", "One Drop", .65, .80, .50, .30, 0, .35, -6, "Reggae-rock with busy hi-hats, pushing ahead", dict(hat="16", stick=False, fill_w=[.5, .2, .1, .2])),
    ("Phil Collins", "Genesis", "Ballad", .65, .50, .70, .15, 0, .30, 2, "Spacious grooves and big descending tom fills", dict(fill_w=[.05, .8, .1, .05], fill_dense=.2)),
    ("Ginger Baker", "Cream", "Pop Rock", .72, .80, .70, .40, .15, .60, 0, "Jazz-schooled, tom-heavy rock", dict(fill_w=[.1, .6, .2, .1])),
    ("Mitch Mitchell", "Jimi Hendrix Experience", "Pop Rock", .70, .90, .90, .60, .25, .65, -2, "Loose, jazzy, busy rock", dict(fill_w=[.4, .3, .2, .1], fill_dense=.3)),
    ("Roger Taylor", "Queen", "Pop Rock", .75, .40, .50, .10, 0, .40, 4, "Big backbeat with open, ringing hi-hats", dict(open_verse=True)),
    ("Nick Mason", "Pink Floyd", "Ballad", .45, .30, .40, .10, 0, .50, 10, "Slow, patient, roomy", dict(fill_w=[.05, .75, .15, .05])),
    ("Ian Paice", "Deep Purple", "Pop Rock", .75, .80, .70, .50, .20, .40, 0, "Swinging hard rock with quick snare work", dict(fill_w=[.55, .25, .15, .05])),
    ("Bill Ward", "Black Sabbath", "Half-Time", .80, .60, .60, .30, .30, .70, 6, "Heavy, swung, loose doom", dict(fill_w=[.2, .5, .25, .05])),
    ("Alex Van Halen", "Van Halen", "Pop Rock", .85, .70, .60, .25, .30, .35, 0, "Big, swaggering shuffle-rock", dict(open_verse=True)),
    ("Larry Mullen Jr.", "U2", "Indie Drive", .70, .40, .30, .10, 0, .30, 0, "Marching, driving anthems", dict(fill_w=[.7, .1, .15, .05])),
    ("Lars Ulrich", "Metallica", "Metal", .90, .45, .60, .05, 0, .30, 0, "Thrash drive with double-kick choruses", dict(fill_w=[.3, .5, .15, .05])),
    ("Dave Lombardo", "Slayer", "Metal", 1.0, 1.0, .80, .05, 0, .20, -3, "Relentless double-kick speed", dict(crash_ride=True, fill_w=[.3, .55, .1, .05], fill_dense=.35)),
    ("Joey Jordison", "Slipknot", "Metal", 1.0, .95, .90, .05, 0, .15, -2, "Extreme, precise and very busy", dict(crash_ride=True, fill_w=[.4, .45, .1, .05], fill_dense=.35)),
    ("Mike Portnoy", "Dream Theater", "Metal", .80, 1.0, 1.0, .20, 0, .15, 0, "Progressive metal with long, elaborate fills", dict(fill_w=[.15, .6, .15, .1], fill_dense=.35)),
    ("Danny Carey", "Tool", "Half-Time", .80, .95, .80, .30, 0, .25, 0, "Dark, tom-driven and intricate", dict(fill_w=[.05, .7, .15, .1], fill_dense=.25)),
    ("Chad Smith", "Red Hot Chili Peppers", "Funk Pocket", .85, .65, .50, .70, 0, .35, 2, "Hard-hitting funk-rock with ghost notes", dict(hat="8")),
    ("Tré Cool", "Green Day", "Punk", .90, .60, .70, .15, 0, .35, -2, "Bouncy, energetic pop-punk", dict(fill_w=[.45, .35, .15, .05])),
    ("Taylor Hawkins", "Foo Fighters", "Pop Rock", .92, .70, .80, .20, 0, .35, -2, "Explosive arena rock", dict(crash_ride=True, fill_w=[.35, .45, .15, .05], fill_dense=.2)),
    ("Matt Cameron", "Soundgarden / Pearl Jam", "Pop Rock", .80, .75, .50, .30, 0, .35, 0, "Muscular, inventive grunge", {}),
    ("Meg White", "The White Stripes", "Pop Rock", .82, 0.0, .10, 0, 0, .75, 4, "Primal and minimal: kick, snare, crash", dict(crash_ride=True, hat="4")),
    ("Carter Beauford", "Dave Matthews Band", "Funk Pocket", .70, 1.0, .80, .80, 0, .30, 0, "Busy, open-handed hi-hat funk", dict(open_verse=True, fill_w=[.3, .3, .2, .2], fill_dense=.3)),
    ("Levon Helm", "The Band", "Pop Rock", .50, .40, .35, .25, .20, .65, 10, "Earthy, lazy-swinging Americana", dict(fill_w=[.3, .1, .55, .05])),
    ("Jim Keltner", "Session legend", "Singer-Songwriter", .45, .35, .30, .30, .08, .55, 8, "Understated, quirky support for a songwriter", {}),
    ("Hal Blaine", "The Wrecking Crew", "Pop Rock", .60, .50, .50, .15, 0, .35, 2, "Classic 60s pop-session polish", dict(fill_w=[.1, .3, .55, .05])),
    ("Jeff Porcaro", "Toto", "Half-Time", .60, .70, .40, .90, .60, .25, 4, "Silky half-time shuffle full of ghost notes", {}),
    ("Steve Gadd", "Session legend", "Funk Pocket", .55, .70, .50, .80, 0, .25, 5, "Deep, precise pocket with rudimental touches", dict(fill_w=[.5, .2, .1, .2])),
    ("Bernard Purdie", "Session legend", "Funk Pocket", .60, .65, .35, 1.0, .50, .30, 4, "The Purdie shuffle: swung sixteenths and ghost notes", {}),
    ("Clyde Stubblefield", "James Brown", "Funk Pocket", .60, .80, .20, .90, 0, .30, 0, "The original funky drummer", {}),
    ("Zigaboo Modeliste", "The Meters", "Funk Pocket", .60, .70, .40, .80, .35, .50, 2, "Loose New Orleans second-line funk", dict(open_verse=True)),
    ("Questlove", "The Roots", "Pop Rock", .50, .35, .15, .40, 0, .30, 14, "Minimal, deeply laid-back hip-hop soul", {}),
    ("Al Jackson Jr.", "Booker T. & the M.G.'s", "Motown Soul", .55, .25, .15, .10, 0, .35, 6, "Stax soul: simple and exactly right", dict(snare="....x.......x...")),
    ("Benny Benjamin", "The Funk Brothers", "Motown Soul", .60, .50, .50, .20, 0, .35, 0, "The Motown beat with snare pickups", dict(fill_w=[.7, .1, .15, .05])),
    ("Sheila E.", "Prince", "Funk Pocket", .75, .80, .70, .50, 0, .25, -2, "Sharp, percussive funk-pop", dict(fill_w=[.4, .3, .1, .2])),
    ("Tony Allen", "Fela Kuti", "Funk Pocket", .55, .90, .20, .80, .15, .50, 0, "Afrobeat: rolling, conversational patterns", dict(open_verse=True)),
    ("Carlton Barrett", "Bob Marley & the Wailers", "One Drop", .50, .30, .30, .10, .15, .45, 6, "The one drop itself", {}),
    ("Sly Dunbar", "Sly and Robbie", "One Drop", .60, .65, .35, .20, 0, .25, 0, "Reggae rockers and steppers drive", dict(kick=["x.......x.......", "x...x...x...x...", "x...x...x...x...", "x...x...x...x.x."])),
    ("Vinnie Colaiuta", "Sting / Frank Zappa", "Funk Pocket", .70, 1.0, .90, .90, 0, .20, 0, "Virtuoso precision and complexity", dict(fill_w=[.25, .3, .2, .25], fill_dense=.35)),
    ("Buddy Rich", "Big band", "Jazz Swing", .78, .90, .80, .70, .66, .25, -3, "Blazing big-band swing and snare fireworks", dict(fill_w=[.8, .1, .05, .05], fill_dense=.35)),
    ("Gene Krupa", "Benny Goodman", "Jazz Swing", .72, .60, .70, .30, .66, .40, 0, "Swing-era showmanship with tom-toms", dict(fill_w=[.2, .7, .05, .05])),
    ("Max Roach", "Bebop", "Jazz Swing", .60, .70, .60, .50, .66, .35, 0, "Melodic, articulate bebop", dict(fill_w=[.4, .3, .2, .1])),
    ("Art Blakey", "The Jazz Messengers", "Jazz Swing", .80, .60, .70, .40, .66, .50, 2, "Hard-bop fire and press rolls", dict(fill_w=[.85, .1, .0, .05], fill_dense=.35)),
    ("Elvin Jones", "John Coltrane Quartet", "Jazz Swing", .75, .90, .60, .90, .66, .70, 4, "Rolling triplets, wide and elastic", dict(fill_w=[.3, .4, .2, .1])),
    ("Tony Williams", "Miles Davis", "Jazz Swing", .80, 1.0, .90, .60, .60, .40, -4, "Fast, daring, on top of the beat", dict(fill_w=[.4, .3, .15, .15], fill_dense=.3)),
]
DRUMMERS = {}
for _n, _band, _g, _i, _c, _f, _gh, _sw, _hum, _feel, _desc, _habits in _D:
    DRUMMERS[_n] = dict(band=_band, groove=_g, desc=_desc, habits=_habits,
                        knobs=dict(intensity=_i, complexity=_c, fills=_f, ghost=_gh,
                                   swing=_sw, humanize=_hum, feel=float(_feel)))
DEFAULT_DRUMMER = _D[0][0]
STYLES = GROOVES   # legacy name


def resolve(style: str):
    """Return (groove name, groove settings with the drummer's habits applied)."""
    if style in DRUMMERS:
        dr = DRUMMERS[style]
        return dr["groove"], {**GROOVES[dr["groove"]], **dr["habits"]}
    if style in GROOVES:          # projects saved by version 1.0
        return style, dict(GROOVES[style])
    return "Pop Rock", dict(GROOVES["Pop Rock"])


# Other meters share generic grooves, coloured by the style's hat and softness.
GENERIC = {
    "3/4": _s(kick=["x...........", "x.........x.", "x.....x...x.", "x..x......x."],
              snare="....x...x...", soft_snare="........x..."),
    "12/8": _s(kick=["x.....x.....", "x.....x....x", "x....xx.....", "x..x.xx....x"],
               snare="...x.....x..", soft_snare="...x.....x.."),
    "6/8": _s(kick=["x.....", "x.....", "x....x", "x.x..x"],
              snare="...x..", soft_snare="...x.."),
}
KIND_OFFSET = {"intro": -0.2, "verse": -0.1, "prechorus": 0.0, "chorus": 0.15,
               "bridge": -0.05, "solo": 0.1, "break": 0.0, "outro": 0.0}


def _steps(pat):
    return [i for i, c in enumerate(pat) if c == "x"]


def generate(p: Project) -> list:
    d = p.drummer
    gname, st = resolve(d.style)
    rng = np.random.default_rng(d.seed)
    bpb, spb = p.beats_per_bar, p.steps_per_beat
    steps = bpb * spb
    meter = p.meter
    nb = p.n_bars
    if nb == 0 or not p.sections:
        return merge_user_hits(p, [])
    C, I0 = d.complexity, d.intensity
    swing = max(d.swing, st.get("swing", 0.0)) if p.subdivision == 2 else 0.0

    if meter == "4/4":
        kicks, snare_pat = st["kick"], st["snare"]
    else:
        g = GENERIC[meter]
        kicks = g["kick"]
        snare_pat = g["soft_snare"] if (st["soft"] or gname == "Half-Time") else g["snare"]
        if st["snare"] == "train" and p.subdivision == 2:
            snare_pat = "train"

    end_pos = None
    if d.ending and p.end_time > 0:
        end_pos = round(float(p.time_to_pos(p.end_time)) * 2) / 2
    secs = sorted(p.sections, key=lambda s: s.start_bar)
    hits: list = []
    crash_next = False
    prev_played = False

    def add(bar, step, inst, vel, I):
        v = vel * (0.42 + 0.58 * I)
        v *= 1 + rng.normal(0, 0.07) * d.humanize
        frac = (step % spb) / spb
        if swing and spb == 4:
            s = swing / 6
            frac = frac * (0.5 + s) / 0.5 if frac < 0.5 else (0.5 + s) + (frac - 0.5) * (0.5 - s) / 0.5
        pos = p.downbeat + bar * bpb + step // spb + frac
        tight = 0.6 if inst == "kick" else 1.0
        dt = rng.normal(0, 0.006) * d.humanize * tight
        if inst in ("snare", "sidestick"):
            dt += d.feel / 1000.0
        hits.append(Hit(pos, inst, float(np.clip(v, 0.05, 1.0)), float(dt)))

    for si, sec in enumerate(secs):
        b0 = sec.start_bar
        b1 = secs[si + 1].start_bar if si + 1 < len(secs) else nb
        nxt = secs[si + 1] if si + 1 < len(secs) else None
        kind = sec.kind
        acc = None
        if p.accents and d.follow > 0:
            rows = [p.accents[b] for b in range(b0, min(b1, len(p.accents))) if len(p.accents[b]) == steps]
            if rows:
                acc = np.mean(rows, axis=0)
        # one decision per section: side stick or full snare (no flip-flopping bar to bar)
        es = [p.bar_energy[b] for b in range(b0, min(b1, len(p.bar_energy)))] or [0.5]
        I_sec = float(np.clip(I0 + KIND_OFFSET.get(kind, 0) + sec.intensity
                              + d.dynamics * (np.mean(es) - 0.5) * 0.6, 0.05, 1.0))
        for bar in range(b0, min(b1, nb)):
            bar_pos = p.downbeat + bar * bpb
            if end_pos is not None and bar_pos >= end_pos - 1e-6:
                break
            ov = p.bar_overrides.get(str(bar))
            if kind == "break" or ov == "tacet":
                crash_next = False
                prev_played = False
                continue
            e = p.bar_energy[bar] if bar < len(p.bar_energy) else 0.5
            I = float(np.clip(I0 + KIND_OFFSET.get(kind, 0) + sec.intensity
                              + d.dynamics * (e - 0.5) * 0.6, 0.05, 1.0))
            k_in = bar - b0
            g = {}   # step -> {inst: vel}

            def put(step, inst, vel):
                g.setdefault(step, {})[inst] = vel

            # ---- kick -----------------------------------------------------
            lvl = C * (len(kicks) - 1) + (0.6 if kind in ("chorus", "solo") else 0)
            if kind == "intro" and I_sec < 0.4:
                ksteps = [0]
            else:
                ksteps = _steps(kicks[int(np.clip(round(lvl), 0, len(kicks) - 1))])
                if kind == "bridge" and st["chorus"] == "ride":
                    ksteps = _steps(kicks[max(0, int(round(lvl)) - 1)])
            ksteps = set(ksteps)
            if snare_pat == "train":
                sn = {s for s in range(steps) if s % (2 * spb) == spb}
            elif snare_pat == "comp":
                sn = set()
            else:
                sn = set(_steps(snare_pat))
            if acc is not None and spb == 4:
                # lean into the strumming: add kicks where the guitar pushes
                cand = [s for s in np.argsort(-acc) if s not in sn and s != 0 and s % 2 == 0
                        and acc[s] > 0.62 and (s - 1) not in ksteps and (s + 1) not in ksteps
                        and (s - 2) % steps not in sn]
                for s in cand[:int(round(d.follow * (0.6 + C) * 1.6))]:
                    if s not in ksteps and s % 4 == 2:
                        ksteps.add(int(s))
            if k_in % 4 == 3 and C > 0.35 and rng.random() < 0.5:
                ksteps.add(steps - (2 if spb == 4 else 1))
            for s in ksteps:
                put(s, "kick", 0.92 if s == 0 else 0.8)

            # ---- backbeat -------------------------------------------------
            soft_bar = I_sec < 0.33 or (st["soft"] and kind in ("verse", "intro", "bridge") and I_sec < 0.6)
            back = "sidestick" if (soft_bar or st.get("stick")) else "snare"
            if not (kind == "intro" and I_sec < 0.4):
                if snare_pat == "train":
                    for s in range(steps):
                        if s % 2 == 1 and C < 0.25:
                            continue
                        v = 0.9 if s in sn else (0.34 if s % 2 == 0 else 0.24)
                        put(s, "snare", v)
                    back = "snare"
                elif snare_pat == "comp":     # jazz comping: sparse, conversational snare
                    for s in range(steps):
                        if s % spb != 0 and s not in g and rng.random() < 0.07 + 0.16 * C:
                            put(s, "snare", 0.3 + 0.35 * rng.random())
                else:
                    for s in sn:
                        put(s, back, 0.88 if back == "snare" else 0.8)
                # ghost notes
                if back == "snare" and d.ghost > 0 and snare_pat not in ("train", "comp"):
                    for s in range(steps):
                        near = (s + 1) in sn or (s - 1) in sn or (s + 3) % steps in sn
                        off = (s % spb) in ((1, 3) if spb == 4 else (1,))
                        if off and near and s not in g and rng.random() < d.ghost * (0.35 + 0.5 * C):
                            put(s, "snare", 0.17 + 0.06 * rng.random())

            # ---- cymbals --------------------------------------------------
            mode = st["hat"]
            cym = "hihat"
            opens = False
            if kind in ("chorus", "solo") or (kind == "outro" and I >= 0.6):
                if st["chorus"] == "ride":
                    cym = "ride"
                else:
                    opens = I > 0.55
                if mode in ("off", "foot"):
                    mode = "8"
            elif kind == "bridge" and st["chorus"] != "ride":
                cym = "ride"
            if mode == "16" and (I < 0.3 or spb == 3):
                mode = "8"
            crash_riding = bool(st.get("crash_ride")) and I > 0.6 and (
                kind in ("chorus", "solo") or (kind == "outro" and I >= 0.6))
            if crash_riding:
                cym, mode, opens = "crash", "4", False
            if mode == "jazz":
                cym = "ride"
            sloshy = bool(st.get("open_verse")) and cym == "hihat" and I > 0.55 and mode in ("8", "4")
            for s in range(steps):
                f = s % spb
                odd_beat = (s // spb) % 2 == 1
                if spb == 4:
                    on = {"8": f in (0, 2), "16": True, "off": f == 2, "foot": f == 0, "4": f == 0,
                          "jazz": f == 0 or (f == 2 and odd_beat)}[mode]
                    v = {0: 0.72, 1: 0.3, 2: 0.5, 3: 0.3}[f]
                else:
                    shuffle = gname == "Blues Shuffle"
                    on = {"8": f in ((0, 2) if shuffle else (0, 1, 2)), "16": True,
                          "off": f == 2, "foot": f == 0, "4": f == 0,
                          "jazz": f == 0 or (f == 2 and odd_beat)}[mode]
                    v = {0: 0.72, 1: 0.34, 2: 0.5}[f]
                if mode == "jazz" and f == 0 and odd_beat:
                    put(s, "hihat", 0.42)          # hi-hat foot on two and four
                if not on:
                    continue
                if crash_riding:
                    v = 0.6
                if sloshy:
                    put(s, "openhat", v * 0.8)
                    continue
                if mode == "foot":
                    v = 0.4
                if cym == "ride":
                    v = v * 0.8 + 0.12
                inst = cym
                if opens and cym == "hihat" and f == (2 if spb == 4 else 2):
                    inst, v = "openhat", 0.62
                put(s, inst, v)
            if kind == "prechorus" or (k_in % 4 == 3 and C > 0.35 and rng.random() < 0.3):
                s = steps - (2 if spb == 4 else 1)
                if cym == "hihat" and mode != "foot":
                    g.setdefault(s, {}).pop("hihat", None)
                    put(s, "openhat", 0.6)

            # ---- crash on section starts and after fills -------------------
            start_crash = k_in == 0 and (
                kind in ("chorus", "solo", "bridge", "outro") or I > 0.62)
            if crash_next or start_crash:
                for c in ("hihat", "openhat", "ride"):
                    g.setdefault(0, {}).pop(c, None)
                put(0, "crash", 0.92 if kind in ("chorus", "solo") else 0.8)
                put(0, "kick", 0.95)
            crash_next = False

            # ---- fills ----------------------------------------------------
            fill_beats = 0
            last_of_sec = bar == b1 - 1 and nxt is not None and nxt.kind != "break"
            if ov == "fill":
                fill_beats = min(2, bpb)
            elif d.fills >= 0.05 and last_of_sec and sec.fill:
                big = nxt.kind in ("chorus", "solo") or nxt.kind != kind
                if big and C >= 0.7 and rng.random() < 0.6:
                    fill_beats = bpb
                elif big or C >= 0.5:
                    fill_beats = min(2, bpb)
                else:
                    fill_beats = 1
            elif d.fills >= 0.4 and bar < b1 - 1:
                period = 4 if d.fills >= 0.75 else 8
                if (k_in + 1) % period == 0:
                    fill_beats = 1 if (C < 0.6 or rng.random() < 0.6) else min(2, bpb)
            limit = steps
            if end_pos is not None and bar_pos + bpb > end_pos - 1e-6:
                limit = int(round((end_pos - bar_pos) * spb))
                fill_beats = 0
                if d.fills >= 0.05 and C >= 0.3 and limit >= spb:
                    fill_beats = 1
            if fill_beats:
                fs = limit - fill_beats * spb
                if fs >= 0:
                    _fill(g, fs, limit, spb, I, C, rng, st.get("fill_w"), st.get("fill_dense", 0.0))
                    crash_next = I > 0.3

            for s in sorted(g):
                if s >= limit:
                    continue
                for inst, v in g[s].items():
                    add(bar, s, inst, v, I)
            prev_played = True

    if end_pos is not None and hits and prev_played:
        bar = int((end_pos - p.downbeat) // bpb)
        e = p.bar_energy[min(max(bar, 0), len(p.bar_energy) - 1)] if p.bar_energy else 0.5
        I = float(np.clip(I0 + d.dynamics * (e - 0.5) * 0.6, 0.2, 1.0))
        if True:
            # land the last hit exactly on the performer's final strum
            dt = float(p.end_time - p.pos_to_time(end_pos))
            dt = dt if abs(dt) < 0.12 else 0.0
            for inst, v in (("crash", 0.95), ("kick", 0.95), ("snare", 0.75 if I > 0.45 else 0)):
                if v:
                    hits.append(Hit(end_pos, inst, float(np.clip(v * (0.5 + 0.5 * I), 0.05, 1)), dt))
    return merge_user_hits(p, hits)


def merge_user_hits(p: Project, hits: list) -> list:
    """Add the notes the user played in. Optionally they replace the drummer in those bars."""
    user = [Hit(float(pos), inst, float(vel), 0.0, True) for pos, inst, vel in p.user_hits]
    if user and p.user_replace:
        bpb = p.beats_per_bar
        bars = {int((h.pos - p.downbeat + 1e-6) // bpb) for h in user}
        hits = [h for h in hits if int((h.pos - p.downbeat + 1e-6) // bpb) not in bars]
    hits = hits + user
    hits.sort(key=lambda h: h.pos)
    return hits


def _fill(g, fs, limit, spb, I, C, rng, weights=None, dense=0.0):
    """Replace steps fs..limit with a drum fill."""
    n = limit - fs
    for s in range(fs, limit):
        g.pop(s, None)
    if I < 0.3:   # quiet song: a small gesture, not a tom roll
        for s in range(max(fs, limit - spb), limit):
            if (s % spb) % 2 == 0:
                g.setdefault(s, {})["snare"] = 0.4 + 0.25 * (s - fs) / n
        return
    w = np.array(weights or [0.2, 0.35, 0.3, 0.15], float)
    kind = rng.choice(["roll", "down", "snaretoms", "syncop"], p=w / w.sum())
    order = ["snare", "tom1", "tom2", "floortom"]
    for j, s in enumerate(range(fs, limit)):
        prog = j / n
        f = s % spb
        strong = f % 2 == 0 if spb == 4 else True
        if not strong and rng.random() > 0.3 + 0.65 * C + dense:
            continue
        if kind == "roll":
            inst = "snare"
        elif kind == "down":
            inst = order[min(3, int(prog * 4))] if n >= 2 * spb else order[min(3, 1 + int(prog * 3))]
        elif kind == "snaretoms":
            inst = "snare" if prog < 0.5 else order[min(3, 1 + int((prog - 0.5) * 6))]
        else:
            inst = "snare" if (j % 4) in (0, 2, 3) else "kick"
        v = (0.55 + 0.42 * prog) * (1.0 if f == 0 else 0.86)
        g.setdefault(s, {})[inst] = v
        if f == 0 and kind != "syncop" and I > 0.4 and inst != "snare":
            g[s]["kick"] = 0.7
