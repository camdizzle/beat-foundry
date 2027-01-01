"""Headless self-test: proves the audio engine works inside a packaged build.
Run:  BeatFoundry --selftest   (exit code 0 = pass)"""
import os
import sys
import tempfile
import numpy as np


def run() -> int:
    from . import analysis, drummer, render, kit
    from .model import SR, Project
    try:
        rng = np.random.default_rng(0)
        bpm, bars = 100, 16
        ib = 60 / bpm
        y = np.zeros(int((bars * 4 * ib + 3) * SR))
        t = np.arange(int(0.6 * SR)) / SR
        for b in range(bars * 4):
            for off, amp in ((0, 1.0), (0.5, 0.5)):
                root = (110, 87.3, 130.8, 98)[(b // 4) % 4] * (1.5 if b // 32 else 1)
                x = sum(np.sin(2 * np.pi * root * h * t + rng.random() * 6) / h for h in (1, 2, 3, 4, 5, 6))
                x = x * np.exp(-t * 6) * amp * (1.2 if b % 4 == 0 else 0.8)
                s = int((0.5 + (b + off) * ib) * SR)
                y[s:s + len(x)] += x
        song = np.stack([y, y], axis=1).astype(np.float32) / np.abs(y).max() * 0.6
        p, f = analysis.analyze("selftest.wav", song)
        assert abs(p.bpm() - bpm) < 3, f"tempo {p.bpm():.1f}"
        hits = drummer.generate(p)
        assert len(hits) > 60, "no drums generated"
        assert kit.builtin_kit().recorded, "the recorded drum kit is missing from this build"
        stems = render.render_stems(p, hits, kit.builtin_kit(), len(song))
        room = render.render_room(stems)
        with tempfile.TemporaryDirectory() as d:
            files = render.export_all(p, song, stems, room, hits, d, "selftest")
            assert len(files) >= 5
            p.save(os.path.join(d, "t.bfproj"))
            assert Project.load(os.path.join(d, "t.bfproj")).to_dict() == p.to_dict()
        print(f"SELFTEST OK: {p.bpm():.1f} BPM, {p.meter}, {p.n_bars} bars, {len(hits)} hits, {len(files)} files")
        return 0
    except Exception as e:
        import traceback
        traceback.print_exc()
        print("SELFTEST FAILED:", e)
        return 1
