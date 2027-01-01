# Beat Foundry

An intelligent virtual session drummer for Windows and macOS. Import a recording of
yourself playing guitar and singing; Beat Foundry listens to it, works out the tempo,
bars and song sections, and plays a drum part that follows you. Everything runs locally:
no account, no subscription, no network access.

## What it does

| Area | Details |
|---|---|
| Listening | Beat tracking as a full tempo map (drums follow your natural pushes and pulls), time signature (4/4, 3/4, 6/8, 12/8), downbeats, chords and key, section detection driven by where the chords change (intro, verse, pre-chorus, chorus, bridge, outro), loudness per bar, strumming accents, and your final strum |
| Drummer | 50 drummer presets "in the manner of" famous players (John Bonham, Travis Barker, Ringo Starr, Steve Gadd, Buddy Rich ...) across 14 groove templates. Picking one sets the groove, the performance sliders and playing habits such as crash-riding or sloshy hats; every slider stays adjustable. Also: fills into sections, crashes on entrances, an ending that lands on your last chord, and "Play it differently" for a new take |
| Keyboard player | A background texture by default: a quiet warm pad holding the chords, low in the mix. Hears the chords of your recording (key, tuning, a chord for every beat) and plays along on Electric Piano, Acoustic Piano, Organ, Warm Pad or Strings. Five styles: sustained chords, gentle ballad, rhythmic comping, driving eighths, arpeggios. It follows the same tempo map, sections, dynamics and swing as the drummer, voice-leads between chords and ends on your last strum. A CHORDS lane shows what it heard; right-click to fix a bar, part of a bar, or every occurrence of a chord at once |
| Play it yourself | On-screen drum pads (mouse or keys Q W E R / A S D F / Z X) and MIDI input from a pad controller or e-kit. Play along live, or press Record to keep what you play, either on top of the drummer or replacing the drummer in those bars. Timing can be tidied to the grid; "Assign a pad" maps any controller note |
| Editor | Zoomable waveform coloured by section, drag section boundaries, right-click to change, split or merge sections, set a section harder or softer, add a fill or a rest in any bar, move beat 1, set the ending, halve or double the tempo, change time signature, undo and redo |
| Mixer | Your take, 10 drum channels, room ambience, keyboard and master: volume, pan, mute, solo |
| Sounds | A recorded acoustic kit (Foundry Studio: real drums with velocity layers and round-robin takes, from the public-domain Virtuosity Drums library) and 15 genre kits made from it by re-tuning, damping, brightening, driving, gating and changing the room: Brushes & Acoustic, Classic Rock, Garage Rock, Post-Punk, Hardcore, Metal, Punk, Big Band, Reggae, Motorik, Funk, Motown & Soul, Country & Americana, 80s Gated, Indie Lo-Fi. Two synthesised kits remain: Hip-Hop 808 and Foundry Synth. Or load a folder of your own samples |
| Export | Complete song with the band, drums only, keyboard only, one stem per drum, and MIDI files (drums and keyboard) with a tempo map, in WAV 24/16-bit or FLAC |
| Projects | Save and reopen `.bfproj` files |
| Themes | Midnight Blue (default: light-blue waveform on dark blue), Ember, Graphite and Violet Dusk, switched from the Theme list in the bottom-right corner and remembered between sessions |

## Download

- **Windows 10/11:** [BeatFoundry-Setup.exe](https://github.com/camdizzle/beat-foundry/releases/latest/download/BeatFoundry-Setup.exe)
- **macOS (Apple Silicon):** [BeatFoundry-macOS.dmg](https://github.com/camdizzle/beat-foundry/releases/latest/download/BeatFoundry-macOS.dmg)

These are unsigned builds, so Windows SmartScreen ("More info" > "Run anyway") and macOS Gatekeeper
(right-click > Open) will ask you to confirm the first time.

## Install from source

### Option A: build the installer (recommended)

**Windows 10/11**

1. Install [Python 3.11 or 3.12](https://www.python.org/downloads/) (tick "Add python.exe to PATH").
2. Optional, for a real setup program: install [Inno Setup 6](https://jrsoftware.org/isdl.php).
3. Right-click `packaging\build_windows.ps1` and choose **Run with PowerShell**, or run
   `powershell -ExecutionPolicy Bypass -File packaging\build_windows.ps1`.

The script creates a virtual environment, runs the tests, builds `dist\BeatFoundry\BeatFoundry.exe`,
runs the packaged self-test, and (with Inno Setup) produces `dist\BeatFoundry-Setup-1.5.0.exe`
with Start Menu shortcut, uninstaller and `.bfproj` file association.

**macOS 12 or later**

```bash
bash packaging/build_macos.sh
```

Produces `dist/Beat Foundry.app` and `dist/BeatFoundry-1.5.0.dmg`. The app is unsigned, so the
first launch needs right-click > Open.

**No local build tools:** push this folder to a GitHub repository and the
**Build and test** workflow (`.github/workflows/build.yml`). It builds and self-tests both
installers on GitHub's Windows and macOS machines and attaches them as downloads.

### Option B: run from source

Double-click `run_windows.bat` (Windows) or `run_macos.command` (macOS). The first run
installs the dependencies into a local `.venv` folder.

WAV, MP3, FLAC, OGG, AIFF, M4A, AAC and WMA all import out of the box: FFmpeg is bundled
(via the `imageio-ffmpeg` package), so nothing extra needs installing. Copy-protected `.m4p`
files cannot be opened.

## Using it

1. **Import** a recording (button, Ctrl+I, or drag and drop).
2. Press **Space** to hear the drummer with your take.
3. Pick a **style** and shape the performance with the sliders on the right.
4. **Correct what it misheard** in the arrangement: right-click anywhere for section,
   fill, rest, beat-1 and ending tools; drag the edges of sections; use the time-signature
   and tempo buttons above the waveform.
5. Balance the kit in the **mixer**, then **Export**.

**Sound coming from the wrong place?** Use **Play through** at the top of the mixer to pick
speakers, headphones, Bluetooth or an audio interface. Open the list again after connecting
a new device. Bluetooth adds a noticeable delay, so use wired output when recording pads.

The side panel's sections (Your Drummer, Keyboard Player, Drum Kit) fold away when you click their headings, and show the current choice while folded.
The mixer has a **Hide** button (Ctrl+M) that folds it away so the arrangement gets the full height.

Shortcuts: Space play/pause, Ctrl+M hide/show mixer, Ctrl+P drum pads, Home to start, Ctrl+Z / Ctrl+Shift+Z undo/redo, Ctrl+S save,
Ctrl+E export, Ctrl+wheel zoom, wheel scroll, Ctrl+0 fit.

### Drum pads, MIDI controllers and recording

**Drum pads** (Ctrl+P) opens the pad window. Click a pad or use the keys shown on it to play
the kit at any time. To add your own hits or fills:

1. Put the playhead a little before the spot and press **Record** (the red button).
2. Play the pads, keys or your controller. Your hits appear outlined in white on the drum lanes.
3. Stop. One Undo removes the whole take; right-click a bar for "Erase what I played in this bar".

*Tidy my timing to the grid* snaps hits to the nearest sixteenth (or triplet) of your tempo.
*My playing replaces the drummer in those bars* silences the generated part wherever you played.

**MIDI:** plug in the controller, open Drum pads and choose it under MIDI controller (Rescan if it
was plugged in later). General MIDI drum notes work straight away. If a pad plays nothing, click
**Assign a pad**, click the on-screen pad, then hit the hardware pad. Windows needs no driver
package; macOS uses `python-rtmidi`, installed automatically where a build exists.

The presets are stylistic sketches built from the app's groove templates and settings, not
transcriptions, and are not endorsed by the players named.

### Your own drum samples

**Load sample kit** takes a folder of WAV/FLAC/AIFF files named after the drums:
`kick`, `snare`, `sidestick`, `hihat`, `openhat`, `ride`, `crash`, `tom1`, `tom2`, `floortom`.
Add several files per drum (`snare_1.wav`, `snare_2.wav` ...) and they are rotated so repeated
hits differ. Any drum that is missing uses the built-in sound.

### MIDI into a DAW

The MIDI export uses General MIDI drum notes on channel 10 and carries a tempo change on every
beat, so it lines up with your recording when both start at time zero. This is the route to
the most realistic result: point it at a sampled drum instrument.

## How it works

```
beatfoundry/
  analysis.py   listening: tempo map, meter, downbeats, sections, dynamics, accents
  drummer.py    the player: styles, grooves, fills, dynamics, humanisation
  chords.py     chord listening: tuning, key, a chord per beat
  keys.py       the keyboard player and its synthesised instruments
  kit.py        built-in synthesised kit and sample-kit loader
  render.py     stems, room, mixdown, audio and MIDI export
  audio.py      real-time playback (mixes pre-rendered stems, so the mixer is instant) and live pad voices
  midi.py       MIDI input (Windows multimedia API, python-rtmidi elsewhere)
  pads.py       on-screen drum pads, MIDI setup and record controls
  timeline.py   waveform and arrangement editor
  app.py        main window, mixer, drummer panel, files, undo
  model.py      project data and .bfproj serialisation
tests/          engine tests against synthetic recordings with known ground truth, UI smoke test
packaging/      PyInstaller spec, Windows and macOS build scripts, Inno Setup script, icon
```

Drum notes are stored in beats on the recording's own beat grid rather than in seconds, which
is why they stay with the performance when the tempo drifts.

## Tests

```bash
pip install -r requirements-dev.txt
python -m pytest tests -q        # engine and headless UI
python main.py --selftest        # the same check the packaged app runs
```

## Known limits

- Chord detection is a best guess too, and a wrong chord is far more audible than a wrong drum hit. Check the CHORDS lane; chords that share notes (for example Dm and F) are the usual confusion, and "Change every ... to" fixes them in one step.
- The keyboard sounds are synthesised. Electric piano, organ, pad and strings are serviceable; the acoustic piano is clearly artificial. Use the keyboard MIDI export with a real instrument for a finished recording.
- Section detection is a best guess from chords, tone and loudness. Songs whose verse and
  chorus share chords and volume will need labelling by hand.
- Recording latency: pad hits are placed using the audio device's reported delay. If recorded hits land consistently early or late, keep 'Tidy my timing' on.
- MIDI input reads note-ons only (no hi-hat pedal controller, no MIDI output).
- The recorded kit is one jazz-sized drum set. The genre kits reshape those recordings; they do not swap in different drums, so Metal is that kit tuned low and made clicky, not a metal kit. "Brushes" softens stick hits and is not real brush playing. For other drums, load samples or use the MIDI export.
- Very free-time passages (rubato intros, long pauses) may need the bar tools or a rest.
- The installers are unsigned, so Windows SmartScreen and macOS Gatekeeper will ask for confirmation.

## Credits

The Foundry Studio kit uses recorded samples from [Virtuosity Drums](https://github.com/sfzinstruments/virtuosity_drums)
(CC0 1.0, public domain), performed by Austin McMahon and recorded by Versilian Studios and Karoryfer Samples.
`tools/build_studio_kit.py` rebuilds the bundled kit from that library.
