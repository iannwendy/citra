"""Focused unit tests for v4 timeline, seam, G3, and contact-sheet helpers in audit_film.py."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import audit_film

V4_TIMELINE = SCRIPTS_DIR.parent / "src" / "v4" / "timeline.v4.json"


def test_default_v4_timeline_seams_and_midpoints() -> None:
    timeline = json.loads(V4_TIMELINE.read_text(encoding="utf-8"))
    unit_kind, shots = audit_film.extract_timeline_segments(timeline)
    assert unit_kind == "shot"
    assert len(shots) == 18

    seams = audit_film.resolve_seams(None, timeline)
    assert len(seams) == 17
    assert seams[0][0] == shots[1]["start"]
    assert seams[0][1].endswith("S1->S2")
    assert seams[-1][0] == shots[-1]["start"]
    assert seams[-1][1].endswith("S17->S18")

    # Shot midpoint sampling for v4 vs 0.62 for legacy beats
    assert audit_film.contact_sheet_sample_time({"start": 10.0, "end": 14.0}, "shot") == 12.0
    assert abs(audit_film.contact_sheet_sample_time({"start": 10.0, "end": 20.0}, "beat") - 16.2) < 1e-9


def test_seams_override_accepts_timeline_path_and_csv(tmp_path: Path) -> None:
    timeline = json.loads(V4_TIMELINE.read_text(encoding="utf-8"))

    from_file = audit_film.resolve_seams(str(V4_TIMELINE), timeline)
    assert len(from_file) == 17

    from_csv = audit_film.resolve_seams("16.72, 66.81", timeline)
    assert from_csv == [(16.72, "16.72s"), (66.81, "66.81s")]

    list_json = tmp_path / "seams.json"
    list_json.write_text(json.dumps([[3.68, "Hook"], {"t": 16.72, "label": "Act2"}]), encoding="utf-8")
    assert audit_film.resolve_seams(str(list_json), timeline) == [(3.68, "Hook"), (16.72, "Act2")]


def test_evaluate_g3_with_v4_shots_and_legacy_beats() -> None:
    timeline = json.loads(V4_TIMELINE.read_text(encoding="utf-8"))
    # 30Hz MAD for 90s (~2699 transitions): 36 static transitions at end => 1.2s hold
    mad = np.full(2699, 1.0, dtype=np.float32)
    mad[-36:] = 0.0

    g3 = audit_film.evaluate_g3(mad, effective_fps=30.0, timeline_data=timeline)
    assert g3["pass"] is True
    assert g3["timeline_unit"] == "shot"
    assert g3["final_beat_id"] == 18
    assert g3["resolve_at_sec"] == 88.722752
    assert g3["end_hold_sec"] == 1.2

    legacy = {
        "durationSec": 90,
        "beats": [{"id": "5.6", "start": 84.5, "end": 90.0, "resolveAt": 88.75}],
    }
    g3_legacy = audit_film.evaluate_g3(mad, effective_fps=30.0, timeline_data=legacy)
    assert g3_legacy["pass"] is True
    assert g3_legacy["timeline_unit"] == "beat"
    assert g3_legacy["final_beat_id"] == "5.6"


def test_contact_sheet_and_sheet_1s_dimensions(tmp_path: Path) -> None:
    timeline = json.loads(V4_TIMELINE.read_text(encoding="utf-8"))
    unit_kind, shots = audit_film.extract_timeline_segments(timeline)
    fps = 30.0
    total_frames = 2700
    blank = Image.new("RGB", (audit_film.TileW, audit_film.TileH), (30, 30, 30))

    needed: set[int] = {min(total_frames - 1, int(round(audit_film.contact_sheet_sample_time(s, unit_kind) * fps))) for s in shots}
    needed.add(min(total_frames - 1, int(round(89.4 * fps))))
    for sec in range(90):
        needed.add(min(total_frames - 1, int(round(sec * fps))))
    tiles = {idx: blank for idx in needed}

    report = {
        "overall_pass": True,
        "gates": {
            "G0": {"pass": True, "duration_sec": 90.0, "integrated_lufs": -14.0, "true_peak_dbtp": -1.2},
            "G2": {"pass": True, "max_blank_run_frames": 0, "max_freeze_run_sec": 0.5},
            "G3": {"pass": True, "end_hold_sec": 1.2, "final_beat_id": 18, "final_beat_duration_sec": 5.97},
            "TEASER_LOOP": {"pass": True, "frame_0_vs_last_mad": 0.5, "center_band_spatial_std_mean": 4.0},
        },
    }

    contact_path = tmp_path / "contact_sheet_20.jpg"
    audit_film.generate_contact_sheet(tiles, shots, unit_kind, fps, total_frames, report, contact_path)
    with Image.open(contact_path) as img:
        assert img.size == (4 * audit_film.TileW, 5 * audit_film.TileH)

    sheet_1s_path = tmp_path / "sheet_1s.jpg"
    audit_film.generate_sheet_1s(tiles, fps, total_frames, 90, sheet_1s_path)
    with Image.open(sheet_1s_path) as img:
        assert img.size == (10 * audit_film.TileW, 9 * audit_film.TileH)
        assert audit_film.TileW >= 384 and audit_film.TileH >= 216
