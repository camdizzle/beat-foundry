"""Headless smoke test of the whole application window."""
import os, sys, time
import pytest
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
QtWidgets = pytest.importorskip("PySide6.QtWidgets")
import soundfile as sf
from synth_song import make_song


def pump(app, cond, timeout=90):
    t = time.time()
    while not cond() and time.time() - t < timeout:
        app.processEvents()
        time.sleep(0.01)
    assert cond(), "timed out"


def test_full_session(tmp_path):
    from beatfoundry import theme, app as bfapp
    from beatfoundry.model import SR
    qapp = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    theme.apply(theme.DEFAULT_THEME)
    qapp.setStyle("Fusion"); qapp.setStyleSheet(theme.QSS)
    song, truth = make_song(bpm=96, meter=4)
    wav = str(tmp_path / "My Song.wav")
    sf.write(wav, song, SR)
    w = bfapp.MainWindow()
    w._confirm_discard = lambda: True
    w.resize(1440, 900); w.show()
    shot = os.environ.get("BF_SHOT")
    if shot:
        qapp.processEvents(); w.grab().save(shot.replace(".png", "_empty.png"))
    w.import_audio(wav)
    pump(qapp, lambda: w.project is not None and w.stems is not None and not w._rendering)
    assert w.project.meter == "4/4" and len(w.hits) > 300
    n0 = len(w.hits)
    # change style and a knob -> regenerates
    assert w.c_style.itemText(w.c_style.findData("Travis Barker")) == "Travis Barker  ·  Blink-182"
    w.c_style.setCurrentIndex(w.c_style.findData("Travis Barker")); w._style_changed(0)
    w.knobs["complexity"].s.setValue(200)
    pump(qapp, lambda: not w.regen_timer.isActive() and not w._rendering)
    assert w.project.drummer.style == "Travis Barker" and len(w.hits) != n0
    # undo twice returns to the original performance
    assert w.project.drummer.intensity == 0.9 and w.knobs["fills"].value() == 0.85   # preset moved the sliders
    w.do_undo(); w.do_undo()
    pump(qapp, lambda: not w.regen_timer.isActive() and not w._rendering)
    assert w.project.drummer.style == "Session Pro (neutral)" and len(w.hits) == n0
    assert w.project.drummer.intensity == 0.6
    # drum pads: play live, record a take from pads, keys and MIDI, undo it
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    w.show_pads(); qapp.processEvents()
    assert w.pads.isVisible()
    w.pads._pad_clicked("snare")
    assert len(w.player._voices) == 1 and not w.project.user_hits          # audible, not recorded
    w.seek(10.0); w.set_recording(True)
    assert w.recording and w.player.playing and w.b_rec.isChecked() and w.pads.b_rec.isChecked()
    w.pads._pad_clicked("kick")
    QTest.keyClick(w.pads, Qt.Key_X)                                        # X = snare
    w._midi_from_thread(49, 1.0); qapp.processEvents()                      # crash from a controller
    assert [h[1] for h in w.project.user_hits] == ["kick", "snare", "crash"]
    spb = w.project.steps_per_beat
    assert all(abs(h[0] * spb - round(h[0] * spb)) < 1e-6 for h in w.project.user_hits)   # snapped to the grid
    w.pads.b_learn.setChecked(True); w.pads._pad_clicked("ride"); w._midi_from_thread(60, 0.8); qapp.processEvents()
    assert w.note_map[60] == "ride" and not w.pads.b_learn.isChecked()
    w.player.playing = False; w._tick()
    assert not w.recording and not w.b_rec.isChecked()
    pump(qapp, lambda: not w.regen_timer.isActive() and not w._rendering)
    assert len(w.hits) == n0 + 3 and sum(h.user for h in w.hits) == 3
    if shot:
        qapp.processEvents(); w.pads.grab().save(shot.replace(".png", "_pads.png"))
    w.do_undo()
    pump(qapp, lambda: not w.regen_timer.isActive() and not w._rendering)
    assert not w.project.user_hits and len(w.hits) == n0
    w.pads.hide()
    # layout: on a small laptop screen nothing is covered, and the mixer can be hidden
    w.resize(1456, 760); qapp.processEvents()
    tl = w.timeline
    assert tl._lanes()[5].bottom() <= tl.height() and tl.geometry().bottom() < w.hscroll.geometry().top() + 1
    assert tl._lanes()[3].height() / 10 >= 9
    if shot:
        w.grab().save(shot.replace(".png", "_small.png"))
    h_open = tl.height()
    w.set_mixer_visible(False); qapp.processEvents()
    assert not w.mixer_body.isVisible() and tl.height() > h_open + 120 and w.b_mixer.text() == "Show"
    assert tl._lanes()[5].bottom() <= tl.height()
    if shot:
        w.grab().save(shot.replace(".png", "_nomixer.png"))
    w.set_mixer_visible(True); w.resize(1440, 900); qapp.processEvents()
    assert w.mixer_body.isVisible() and w.strips["kick"].fader.height() >= 48
    # side panel sections fold away, showing a summary, and bring later sections above the fold
    sec = w.sections
    assert set(sec) == {"drummer", "keys", "kit"}
    for s in sec.values():
        s.set_open(True)
    for _ in range(20):
        qapp.processEvents()
    y_keys = sec["keys"].y()
    sec["drummer"].head.click()
    pump(qapp, lambda: sec["keys"].y() < y_keys - 300, timeout=5)
    assert not sec["drummer"].is_open() and not w.knobs["intensity"].isVisible() and not w.c_style.isVisible()
    assert sec["keys"].y() < y_keys - 300 and "Session Pro" in sec["drummer"].head.text()
    assert sec["kit"].geometry().bottom() < w.height() - 60 and w.c_kit.isVisible()      # everything now fits
    if shot:
        w.grab().save(shot.replace(".png", "_folded.png"))
    sec["drummer"].head.click()
    pump(qapp, lambda: sec["keys"].y() == y_keys, timeout=5)
    assert sec["drummer"].is_open() and w.knobs["intensity"].isVisible() and "Session Pro" not in sec["drummer"].head.text()
    # themes: the default is light blue on dark blue, and switching restyles everything
    assert theme.DEFAULT_THEME == "Midnight Blue" and theme.THEMES["Midnight Blue"]["WAVE"] == "#8ccfff"
    assert theme.CURRENT == "Midnight Blue" and theme.ACCENT == "#5db8ff"
    for name in theme.THEMES:
        w.set_theme(name)
        qapp.processEvents()
        assert theme.CURRENT == name and theme.ACCENT == theme.THEMES[name]["ACCENT"] and theme.ACCENT in qapp.styleSheet()
        if shot:
            w.grab().save(shot.replace(".png", "_" + name.split()[0].lower() + ".png"))
    w.set_theme("not a theme")
    assert theme.CURRENT == "Midnight Blue" and w.c_theme.currentText() == "Midnight Blue"
    # keyboard player and chords
    p0 = w.project
    assert len(p0.chords) == len(p0.beats) - 1 and p0.key and len(w.key_notes) > 60
    assert w.stems.get("keys") is not None and abs(w.stems["keys"]).max() > 0.01
    nk = len(w.key_notes)
    w.c_keys_style.setCurrentText("Driving eighths"); w.c_keys_style.activated.emit(3)
    w.c_keys_sound.setCurrentText("Organ"); w.c_keys_sound.activated.emit(2)
    pump(qapp, lambda: not w.regen_timer.isActive() and not w._rendering)
    assert w.project.keys.style == "Driving eighths" and w.project.keys.sound == "Organ" and len(w.key_notes) > nk
    first = w.project.chords[w.project.downbeat + 20]
    w.timeline._set_chords([i for i, c in enumerate(w.project.chords) if c == first], "Bb")
    assert first not in w.project.chords and "Bb" in w.project.chords
    w.do_undo()
    assert first in w.project.chords
    w.c_keys_on.click()
    pump(qapp, lambda: not w.regen_timer.isActive() and not w._rendering)
    assert not w.key_notes and w.stems.get("keys") is None and not w.c_keys_sound.isEnabled()
    w.do_undo(); w.do_undo(); w.do_undo()
    pump(qapp, lambda: not w.regen_timer.isActive() and not w._rendering)
    assert w.project.keys.style == "Sustained chords" and w.project.keys.enabled and len(w.key_notes) == nk
    assert w.project.keys.sound == "Warm Pad" and w.project.mixer["keys"].volume_db == -9
    # genre kits
    w.c_kit.setCurrentText("Metal"); w._kit_chosen(0)
    pump(qapp, lambda: not w.regen_timer.isActive() and not w._rendering)
    assert w.project.kit_name == "Metal" and w.kit.name == "Metal" and w.player.kit is w.kit
    w.do_undo()
    pump(qapp, lambda: not w.regen_timer.isActive() and not w._rendering)
    assert w.project.kit_name == "Foundry Studio" and w.kit.name == "Foundry Studio"
    # grid edits
    w.grid_edit("half", bfapp.analysis.halve)
    assert abs(w.project.bpm() - 48) < 2
    w.do_undo()
    assert abs(w.project.bpm() - 96) < 2
    # mixer
    w.strips["snare"].fader.setValue(-60)
    assert w.project.mixer["snare"].volume_db == -6.0
    w.strips["kick"].s.setChecked(True)
    g = w.player.gains
    assert g["snare"] == (0.0, 0.0) and g["kick"][0] > 0 and g["song"][0] == 0
    w.strips["kick"].s.setChecked(False)
    # section edit through the timeline, bar override, save and reopen
    tl = w.timeline
    tl._do("x", lambda: tl._override(5, "fill"))
    w.seek(30.0); tl.zoom(3.0)
    pump(qapp, lambda: not w.regen_timer.isActive() and not w._rendering)
    if shot:
        qapp.processEvents(); w.grab().save(shot)
    proj = str(tmp_path / "s.bfproj")
    w.path = proj
    assert w.save_project() and not w.dirty
    saved = w.project.to_dict()
    w.open_project(proj)
    pump(qapp, lambda: w.project is not None and w.project.to_dict() == saved and w.stems is not None and not w._rendering)
    # playback mixing callback produces audio
    import numpy as np
    out = np.zeros((1024, 2), np.float32)
    w.player.seek(20.0); w.player.playing = True
    w.player._callback(out, 1024, None, None)
    assert np.abs(out).max() > 0.001
    w.player.playing = False
    w.dirty = False
    w.close()
