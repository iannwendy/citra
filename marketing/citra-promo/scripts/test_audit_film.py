"""Focused unit tests for v4/legacy timeline, seam, G0/G2/G3, CLI, and contact-sheet helpers in audit_film.py."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import audit_film

V4_TIMELINE = SCRIPTS_DIR.parent / "src" / "v4" / "timeline.v4.json"


def _sample_report(final_id: int | str = 18) -> dict[str, Any]:
    return {
        "overall_pass": True,
        "gates": {
            "G0": {"pass": True, "duration_sec": 90.0, "integrated_lufs": -14.0, "true_peak_dbtp": -1.2},
            "G2": {"pass": True, "max_blank_run_frames": 0, "max_freeze_run_sec": 0.5},
            "G3": {"pass": True, "end_hold_sec": 1.2, "final_beat_id": final_id, "final_beat_duration_sec": 5.97},
            "TEASER_LOOP": {"pass": True, "frame_0_vs_last_mad": 0.5, "center_band_spatial_std_mean": 4.0},
        },
    }


def test_parse_args_defaults_to_v4_timeline(monkeypatch: Any) -> None:
    monkeypatch.setattr(
        sys,
        "argv",
        ["audit_film.py", "--video", "v.mp4", "--poster", "p.png", "--teaser", "t.mp4", "--out", "qa"],
    )
    args = audit_film.parse_args()
    assert args.timeline.resolve() == V4_TIMELINE.resolve()
    assert args.seams is None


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


def test_legacy_beats_seams_fallback() -> None:
    legacy = {
        "durationSec": 90,
        "beats": [{"id": "1.1", "start": 0.0, "end": 4.0}, {"id": "5.6", "start": 84.5, "end": 90.0}],
    }
    assert audit_film.resolve_seams(None, legacy) == audit_film.LEGACY_SEAM_SPECS


def test_seams_override_accepts_timeline_path_and_csv(tmp_path: Path) -> None:
    timeline = json.loads(V4_TIMELINE.read_text(encoding="utf-8"))

    from_file = audit_film.resolve_seams(str(V4_TIMELINE), timeline)
    assert len(from_file) == 17

    from_csv = audit_film.resolve_seams("16.72, 66.81", timeline)
    assert from_csv == [(16.72, "16.72s"), (66.81, "66.81s")]

    list_json = tmp_path / "seams.json"
    list_json.write_text(json.dumps([[3.68, "Hook"], {"t": 16.72, "label": "Act2"}]), encoding="utf-8")
    assert audit_film.resolve_seams(str(list_json), timeline) == [(3.68, "Hook"), (16.72, "Act2")]


def test_evaluate_g0_audio_duration_gate_at_120fps_vs_30fps_skip(monkeypatch: Any, tmp_path: Path) -> None:
    monkeypatch.setattr(audit_film, "measure_loudness", lambda _path: (-14.2, -1.1))
    dummy_path = tmp_path / "film.mp4"

    base_meta = {
        "has_video": True,
        "has_audio": True,
        "width": 1920,
        "height": 1080,
        "duration_sec": 90.0,
    }

    # At 120 fps, short 56.9 s audio must fail G0
    g0_120_short = audit_film.evaluate_g0({**base_meta, "fps": 120.0, "audio_duration_sec": 56.9}, dummy_path)
    assert g0_120_short["audio_duration_checked"] is True
    assert g0_120_short["audio_duration_ok"] is False
    assert g0_120_short["pass"] is False

    # At 120 fps, synced 90.0 s audio passes G0
    g0_120_synced = audit_film.evaluate_g0({**base_meta, "fps": 120.0, "audio_duration_sec": 90.0}, dummy_path)
    assert g0_120_synced["audio_duration_checked"] is True
    assert g0_120_synced["audio_duration_ok"] is True
    assert g0_120_synced["pass"] is True

    # At 30 fps (subsampled draft), audio duration check is skipped
    g0_30_draft = audit_film.evaluate_g0({**base_meta, "fps": 30.0, "audio_duration_sec": 56.9}, dummy_path)
    assert g0_30_draft["audio_duration_checked"] is False
    assert g0_30_draft["audio_duration_ok"] is None
    assert g0_30_draft["pass"] is True


def test_evaluate_g2_120fps_stride_and_pre_hold_cutoff() -> None:
    fps = 120.0
    total_frames = 1200  # 10.0 s @ 120 fps
    resolve_at_sec = 7.1  # cutoff = 7.0 s -> 3.0 s static tail (> 2.0 s freeze limit if not excluded)
    # Spatially textured frame stack (checkerboard, std > 1.5) alternating luminance each 30 Hz step until cutoff
    yy, xx = np.indices((8, 8))
    checker = ((yy + xx) % 2).astype(np.float32) * 60.0
    frames = np.empty((total_frames, 8, 8), dtype=np.float32)
    cutoff_frame = int(round((resolve_at_sec - 0.1) * fps))  # 7.0 s => frame 840 (exact 30 Hz step)
    for idx in range(total_frames):
        offset = 20.0 if idx < cutoff_frame and ((idx // 4) % 2 == 0) else 80.0
        frames[idx] = checker + offset

    # Static 3.0 s tail after resolve_at_sec - 0.1 must be excluded by G2 freeze check
    g2_ok, luma_mad, eff_fps = audit_film.evaluate_g2(frames, fps=fps, resolve_at_sec=resolve_at_sec)
    assert g2_ok["temporal_stride"] == 4
    assert eff_fps == 30.0
    assert g2_ok["effective_fps"] == 30.0
    assert g2_ok["pre_hold_cutoff_sec"] == 7.0
    assert g2_ok["blank_ok"] is True
    assert g2_ok["max_freeze_run_frames"] <= 1
    assert g2_ok["max_freeze_run_sec"] < 0.1
    assert g2_ok["freeze_ok"] is True
    assert g2_ok["pass"] is True
    assert len(luma_mad) == (total_frames // 4) - 1

    # Inject a 2.5 s freeze before the cutoff (t = 1.0..3.5 s) -> must fail G2
    frames_frozen = frames.copy()
    frames_frozen[120:420] = frames_frozen[120]
    g2_fail, _, _ = audit_film.evaluate_g2(frames_frozen, fps=fps, resolve_at_sec=resolve_at_sec)
    assert g2_fail["freeze_ok"] is False
    assert g2_fail["max_freeze_run_sec"] > 2.0
    assert g2_fail["pass"] is False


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
    assert g3["end_hold_range_sec"] == [1.2, 1.4]

    legacy = {
        "durationSec": 90,
        "beats": [{"id": "5.6", "start": 84.5, "end": 90.0, "resolveAt": 88.75}],
    }
    g3_legacy = audit_film.evaluate_g3(mad, effective_fps=30.0, timeline_data=legacy)
    assert g3_legacy["pass"] is True
    assert g3_legacy["timeline_unit"] == "beat"
    assert g3_legacy["final_beat_id"] == "5.6"
    assert g3_legacy["end_hold_range_sec"] == [0.6, 1.4]


def test_evaluate_g3_end_hold_bounds_v4_vs_legacy() -> None:
    timeline = json.loads(V4_TIMELINE.read_text(encoding="utf-8"))
    legacy = {
        "durationSec": 90,
        "beats": [{"id": "5.6", "start": 84.5, "end": 90.0, "resolveAt": 88.75}],
    }

    def run_g3(hold_frames: int, data: dict[str, Any]) -> dict[str, Any]:
        mad = np.full(2699, 1.0, dtype=np.float32)
        if hold_frames > 0:
            mad[-hold_frames:] = 0.0
        return audit_film.evaluate_g3(mad, effective_fps=30.0, timeline_data=data)

    # v4 shots require >= 1.2 s (spec §4): 0.9 s and 1.1667 s fail, while 1.2667 s (38f master) passes
    g3_v4_09 = run_g3(27, timeline)
    assert g3_v4_09["end_hold_sec"] == 0.9
    assert g3_v4_09["end_hold_ok"] is False
    assert g3_v4_09["pass"] is False

    g3_v4_117 = run_g3(35, timeline)
    assert g3_v4_117["end_hold_ok"] is False
    assert g3_v4_117["pass"] is False

    g3_v4_master = run_g3(38, timeline)
    assert g3_v4_master["end_hold_sec"] == 1.2667
    assert g3_v4_master["end_hold_range_sec"] == [1.2, 1.4]
    assert g3_v4_master["end_hold_ok"] is True
    assert g3_v4_master["pass"] is True

    # If local gitignored master QA report exists, verify its measured G3 hold still passes tightened bounds
    master_report_path = SCRIPTS_DIR.parent / "out" / "qa-master" / "report.json"
    if master_report_path.exists():
        master_report = json.loads(master_report_path.read_text(encoding="utf-8"))
        prev_g3 = master_report["gates"]["G3"]
        re_eval = run_g3(int(prev_g3["end_hold_frames"]), timeline)
        assert re_eval["end_hold_sec"] == prev_g3["end_hold_sec"]
        assert re_eval["pass"] is True

    # Legacy beats preserve 0.6-1.4 s bounds
    g3_legacy_09 = run_g3(27, legacy)
    assert g3_legacy_09["end_hold_ok"] is True
    assert g3_legacy_09["pass"] is True

    g3_legacy_05 = run_g3(15, legacy)
    assert g3_legacy_05["end_hold_ok"] is False
    assert g3_legacy_05["pass"] is False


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

    report = _sample_report(18)

    contact_path = tmp_path / "contact_sheet_20.jpg"
    audit_film.generate_contact_sheet(tiles, shots, unit_kind, fps, total_frames, report, contact_path)
    with Image.open(contact_path) as img:
        assert img.size == (4 * audit_film.TileW, 5 * audit_film.TileH)

    sheet_1s_path = tmp_path / "sheet_1s.jpg"
    audit_film.generate_sheet_1s(tiles, fps, total_frames, 90, sheet_1s_path)
    with Image.open(sheet_1s_path) as img:
        assert img.size == (10 * audit_film.TileW, 9 * audit_film.TileH)
        assert audit_film.TileW >= 384 and audit_film.TileH >= 216


def test_legacy_beat_contact_sheet_dimensions(tmp_path: Path) -> None:
    fps = 30.0
    total_frames = 2700
    blank = Image.new("RGB", (audit_film.TileW, audit_film.TileH), (30, 30, 30))

    beats = [
        {"id": f"b{i + 1}", "start": i * 3.8, "end": (i + 1) * 3.8}
        for i in range(21)
    ] + [{"id": "5.6", "start": 84.5, "end": 90.0}]

    tiles = {
        min(total_frames - 1, int(round(audit_film.contact_sheet_sample_time(b, "beat") * fps))): blank
        for b in beats
    }
    tiles[min(total_frames - 1, int(round(89.4 * fps)))] = blank

    contact_path = tmp_path / "legacy_contact_sheet.jpg"
    audit_film.generate_contact_sheet(tiles, beats, "beat", fps, total_frames, _sample_report("5.6"), contact_path)
    with Image.open(contact_path) as img:
        assert img.size == (4 * audit_film.TileW, 6 * audit_film.TileH)
