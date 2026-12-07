"""Tests for CITRA Film v4 edited soundtrack, beat grid, and SFX assets."""

from __future__ import annotations

import json
import math
import re
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np
import pytest

AUDIO_DIR = Path(__file__).resolve().parent
if str(AUDIO_DIR) not in sys.path:
    sys.path.insert(0, str(AUDIO_DIR))

from edit_music_v4 import TRUE_PEAK_CEILING_DB, true_peak_limit, write_wav_24bit_stereo

ROOT = Path(__file__).resolve().parents[1]
MUSIC_WAV = ROOT / "public" / "audio" / "music_v4.wav"
SFX_CLICK_WAV = ROOT / "public" / "audio" / "sfx_click.wav"
SFX_LOW_HIT_WAV = ROOT / "public" / "audio" / "sfx_low_hit.wav"
BEATGRID_PATH = ROOT / "src" / "v4" / "beatgrid.json"

SR = 48_000
EXPECTED_SAMPLES = 4_320_000


def _require_artifact(path: Path) -> None:
    if not path.exists():
        pytest.skip(f"Missing generated artifact: {path}")


def _read_24bit_stereo(path: Path) -> tuple[int, int, int, np.ndarray]:
    with wave.open(str(path), "rb") as w:
        nch = w.getnchannels()
        sw = w.getsampwidth()
        sr = w.getframerate()
        nf = w.getnframes()
        raw = np.frombuffer(w.readframes(nf), dtype=np.uint8).reshape(nf, nch, sw)

    pcm = (
        raw[:, :, 0].astype(np.int32)
        | (raw[:, :, 1].astype(np.int32) << 8)
        | (raw[:, :, 2].astype(np.int32) << 16)
    )
    pcm = np.where(pcm & 0x800000, pcm - 0x1000000, pcm)
    samples = pcm.astype(np.float64) / float(2**23 - 1)
    return sr, nch, sw, samples


def _rms(x: np.ndarray) -> float:
    return float(np.sqrt(np.mean(x**2)))


def _dbfs(amp: float) -> float:
    return float(20.0 * np.log10(max(amp, 1e-12)))


def _measure_ebur128(path: Path) -> tuple[float, float]:
    proc = subprocess.run(
        [
            "ffmpeg",
            "-hide_banner",
            "-nostats",
            "-i",
            str(path),
            "-filter_complex",
            "ebur128=peak=true",
            "-f",
            "null",
            "-",
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"ffmpeg ebur128 failed:\n{proc.stderr}"
    summary_idx = proc.stderr.rfind("Summary:")
    summary = proc.stderr[summary_idx:] if summary_idx != -1 else proc.stderr
    lufs_match = re.search(r"I:\s*([-+]?\d+(?:\.\d+)?)\s*LUFS", summary, re.IGNORECASE)
    peak_match = re.search(r"Peak:\s*([-+]?\d+(?:\.\d+)?)\s*dB(?:FS|TP)", summary, re.IGNORECASE)
    assert lufs_match and peak_match, f"Could not parse ebur128 summary:\n{summary}"
    return float(lufs_match.group(1)), float(peak_match.group(1))


def test_duration_exact() -> None:
    _require_artifact(MUSIC_WAV)
    sr, nch, sw, samples = _read_24bit_stereo(MUSIC_WAV)
    assert sr == SR, f"Expected {SR} Hz, got {sr}"
    assert nch == 2, f"Expected stereo (2 ch), got {nch}"
    assert sw == 3, f"Expected 24-bit (3 bytes), got {sw}"
    assert samples.shape == (EXPECTED_SAMPLES, 2), (
        f"Expected ({EXPECTED_SAMPLES}, 2) samples, got {samples.shape}"
    )


def test_loudness() -> None:
    _require_artifact(MUSIC_WAV)
    integrated_lufs, true_peak_db = _measure_ebur128(MUSIC_WAV)
    assert -15.0 <= integrated_lufs <= -13.0, (
        f"Expected integrated LUFS in [-15.0, -13.0], got {integrated_lufs:.2f}"
    )
    assert true_peak_db <= -1.0, (
        f"Expected true peak <= -1.0 dBTP, got {true_peak_db:.2f}"
    )


def test_natural_ending() -> None:
    _require_artifact(MUSIC_WAV)
    sr, _, _, samples = _read_24bit_stereo(MUSIC_WAV)
    last_100ms_rms = _rms(samples[-int(0.1 * sr) :])
    last_100ms_db = _dbfs(last_100ms_rms)
    assert last_100ms_db < -50.0, (
        f"Expected last 100 ms RMS < -50.0 dBFS, got {last_100ms_db:.2f} dBFS"
    )

    rms_88_89 = _rms(samples[88 * sr : 89 * sr])
    rms_899_90 = _rms(samples[int(89.9 * sr) : 90 * sr])
    assert rms_88_89 > rms_899_90, (
        f"Expected RMS 88-89 s ({rms_88_89:.6f}) > RMS 89.9-90.0 s ({rms_899_90:.6f})"
    )
    assert rms_88_89 > 1e-4, f"Expected audible tail in 88-89 s, got RMS={rms_88_89:.6f}"


def test_beatgrid_shape() -> None:
    _require_artifact(BEATGRID_PATH)
    grid = json.loads(BEATGRID_PATH.read_text(encoding="utf-8"))

    for key in ("bpm", "beats", "bars", "sections"):
        assert key in grid, f"Missing beatgrid key '{key}'"

    bpm = float(grid["bpm"])
    assert math.isfinite(bpm) and 60.0 <= bpm <= 180.0, f"Unexpected BPM: {bpm}"

    beats = [float(b) for b in grid["beats"]]
    assert len(beats) > 30, f"Too few beats: {len(beats)}"
    assert all(0.0 <= b <= 90.0 for b in beats), "Beats must fall within [0, 90]"
    assert all(beats[i] < beats[i + 1] for i in range(len(beats) - 1)), (
        "Beats must be strictly increasing"
    )

    expected_period = 60.0 / bpm
    diffs = np.diff(np.array(beats, dtype=np.float64))
    median_dt = float(np.median(diffs))
    rel_err = abs(median_dt - expected_period) / expected_period
    assert rel_err <= 0.03, (
        f"Median beat spacing {median_dt:.4f}s deviates >3% from 60/bpm={expected_period:.4f}s"
    )

    bars = [float(bar) for bar in grid["bars"]]
    assert len(bars) >= 10, f"Too few bars: {len(bars)}"
    assert all(0.0 <= b <= 90.0 for b in bars), "Bars must fall within [0, 90]"
    assert all(bars[i] < bars[i + 1] for i in range(len(bars) - 1)), (
        "Bars must be strictly increasing"
    )

    sections = grid["sections"]
    for sec_key in ("intro", "build", "drop", "breakdown", "lift", "outro"):
        assert sec_key in sections, f"Missing section '{sec_key}'"

    for rng_key in ("intro", "build", "breakdown", "lift", "outro"):
        pair = sections[rng_key]
        assert isinstance(pair, list) and len(pair) == 2, f"Section '{rng_key}' must be [s, e]"
        s, e = float(pair[0]), float(pair[1])
        assert 0.0 <= s < e <= 90.0, f"Section '{rng_key}' invalid range: {[s, e]}"

    drop = float(sections["drop"])
    assert 30.0 <= drop <= 40.0, f"Expected drop within [30.0, 40.0] s, got {drop:.3f}"
    nearest_bar_dist = min(abs(bar - drop) for bar in bars)
    assert nearest_bar_dist <= 0.002, (
        f"Drop at {drop:.4f}s is not aligned to a bar line (nearest {nearest_bar_dist:.4f}s)"
    )


def test_sfx_assets() -> None:
    _require_artifact(SFX_CLICK_WAV)
    sr_c, nch_c, sw_c, click = _read_24bit_stereo(SFX_CLICK_WAV)
    assert (sr_c, nch_c, sw_c) == (SR, 2, 3)
    click_dur = click.shape[0] / sr_c
    assert click_dur <= 0.040, f"Expected sfx_click <= 40 ms, got {click_dur * 1000:.2f} ms"
    click_peak_db = _dbfs(float(np.abs(click).max()))
    assert -31.0 <= click_peak_db <= -29.5, (
        f"Expected sfx_click peak around -30 dBFS ([-31, -29.5]), got {click_peak_db:.2f} dBFS"
    )

    _require_artifact(SFX_LOW_HIT_WAV)
    sr_h, nch_h, sw_h, hit = _read_24bit_stereo(SFX_LOW_HIT_WAV)
    assert (sr_h, nch_h, sw_h) == (SR, 2, 3)
    hit_dur = hit.shape[0] / sr_h
    assert hit_dur <= 1.200, f"Expected sfx_low_hit <= 1.2 s, got {hit_dur:.3f} s"
    hit_tail_db = _dbfs(_rms(hit[-int(0.05 * sr_h) :]))
    assert hit_tail_db < -50.0, f"Expected sfx_low_hit tail < -50 dBFS, got {hit_tail_db:.2f}"
    hit_peak_db = _dbfs(float(np.abs(hit).max()))
    assert -18.0 <= hit_peak_db <= -1.0, (
        f"Expected sfx_low_hit peak in [-18, -1] dBFS, got {hit_peak_db:.2f}"
    )


def test_true_peak_limiter_smooth_and_ceiling(tmp_path: Path) -> None:
    """Verify true_peak_limit enforces true-peak ceiling without 1-sample gain step edges."""
    n = int(0.40 * SR)
    t = np.arange(n, dtype=np.float64) / SR
    # Smooth burst (1.50 peak) + sharp 0.4ms transient spike (1.60 peak) above -1.25 dBTP ceiling
    burst = (
        0.30
        + 1.20 * np.exp(-((t - 0.14) / 0.025) ** 4)
        + 1.30 * np.exp(-((t - 0.28) / 0.0004) ** 2)
    )
    theta = 2.0 * np.pi * 440.0 * t
    sig = np.stack([burst * np.cos(theta), burst * np.sin(theta)], axis=1)

    limited = true_peak_limit(sig, ceiling_db=TRUE_PEAK_CEILING_DB, sr=SR)
    assert limited.shape == sig.shape

    # Measure applied per-sample gain directly via quadrature analytic magnitude
    in_env = np.hypot(sig[:, 0], sig[:, 1])
    out_env = np.hypot(limited[:, 0], limited[:, 1])
    applied_gain = out_env / np.maximum(in_env, 1e-12)
    max_delta_gain = float(np.max(np.abs(np.diff(applied_gain))))
    assert max_delta_gain < 0.01, (
        f"Expected smooth gain ramp (|Δgain| < 0.01/sample), got {max_delta_gain:.4f}"
    )

    # Confirm limiter engaged meaningfully and true peak stays <= ceiling via ebur128
    assert float(applied_gain.min()) < 0.60, "Expected limiter to attenuate 1.60 peak burst"
    tmp_wav = tmp_path / "limited_test.wav"
    write_wav_24bit_stereo(tmp_wav, limited, sr=SR)
    _, true_peak_db = _measure_ebur128(tmp_wav)
    assert true_peak_db <= TRUE_PEAK_CEILING_DB, (
        f"Expected true peak <= {TRUE_PEAK_CEILING_DB:.2f} dBTP, got {true_peak_db:.2f} dBTP"
    )

    # Also verify inter-sample peak (fs/4 shifted by pi/4: sample peak ~0.95, true peak ~1.35)
    isp_t = np.arange(int(0.20 * SR), dtype=np.float64) / SR
    isp_env = np.minimum(1.0, isp_t / 0.005) * np.minimum(1.0, (0.20 - isp_t) / 0.005)
    isp = isp_env * 1.35 * np.cos(2.0 * np.pi * (SR / 4.0) * isp_t + np.pi / 4.0)
    isp_stereo = np.stack([isp, isp], axis=1)
    isp_limited = true_peak_limit(isp_stereo, ceiling_db=TRUE_PEAK_CEILING_DB, sr=SR)
    isp_wav = tmp_path / "isp_test.wav"
    write_wav_24bit_stereo(isp_wav, isp_limited, sr=SR)
    _, isp_tp_db = _measure_ebur128(isp_wav)
    assert isp_tp_db <= TRUE_PEAK_CEILING_DB, (
        f"Expected inter-sample true peak <= {TRUE_PEAK_CEILING_DB:.2f} dBTP, got {isp_tp_db:.2f} dBTP"
    )

