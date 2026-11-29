from __future__ import annotations

import json
import wave
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
WAV_PATH = ROOT / "public" / "audio" / "soundtrack.wav"
TIMELINE_PATH = ROOT / "src" / "timeline.json"


def _rms(x: np.ndarray) -> float:
    return float(np.sqrt(np.mean(x**2)))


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
    # Sign-extend 24-bit signed PCM
    pcm = np.where(pcm & 0x800000, pcm - 0x1000000, pcm)
    samples = pcm.astype(np.float64) / float(2**23 - 1)
    return sr, nch, sw, samples


def test_soundtrack_is_exact_90s_48khz_24bit_stereo_with_full_act_coverage() -> None:
    assert WAV_PATH.exists(), f"Missing {WAV_PATH}"
    sr, nch, sw, samples = _read_24bit_stereo(WAV_PATH)

    assert sr == 48_000
    assert nch == 2
    assert sw == 3
    assert samples.shape == (4_320_000, 2), f"Expected 90.0s (4,320,000 frames), got {samples.shape}"

    peak = float(np.abs(samples).max())
    assert 0.70 <= peak <= 0.92, f"Expected normalized peak in [0.70, 0.92], got {peak:.4f}"

    # Verify every 15-second act window across all 90s has active musical energy (no dead air)
    for window_idx in range(6):
        a = window_idx * 15 * sr
        b = (window_idx + 1) * 15 * sr
        rms = _rms(samples[a:b])
        assert rms > 0.015, f"Window {window_idx * 15}-{(window_idx + 1) * 15}s is too quiet (RMS={rms:.5f})"

    # Verify clean master fade-out in final 100ms (zero pop/click at frame 10,800)
    tail_rms = _rms(samples[-int(0.1 * sr) :])
    assert tail_rms < 0.01, f"Expected clean tail fade (<0.01 RMS), got {tail_rms:.5f}"


def test_soundtrack_respects_designed_silence_before_hallucination_and_no_harsh_clipping() -> None:
    assert WAV_PATH.exists(), f"Missing {WAV_PATH}"
    sr, _, _, samples = _read_24bit_stereo(WAV_PATH)
    tl = json.loads(TIMELINE_PATH.read_text(encoding="utf-8"))
    foley = tl["foley"]

    # Comfortable editorial loudness (integrated RMS in [-22, -11] dBFS)
    overall_rms = _rms(samples)
    overall_rms_db = float(20.0 * np.log10(max(overall_rms, 1e-12)))
    assert -22.0 <= overall_rms_db <= -11.0, (
        f"Expected overall RMS in [-22.0, -11.0] dBFS, got {overall_rms_db:.2f} dBFS"
    )

    # Zero consecutive sample clipping (abs >= 0.98)
    clipped = np.abs(samples) >= 0.98
    consecutive_clips = int(np.sum(clipped[:-1] & clipped[1:]))
    assert consecutive_clips == 0, f"Detected {consecutive_clips} consecutive clipped sample pairs (>= 0.98)"
    assert int(np.sum(clipped)) == 0, f"Detected {int(np.sum(clipped))} samples >= 0.98"

    # Audible dynamic contrast between the 24.5-25.0s breath and the 25.0-25.6s HALLUCINATION lock
    breath_start, breath_end = (float(x) for x in foley["hallucinationBreath"])
    hit_at = float(foley["hallucinationHit"])
    rms_breath = _rms(samples[int(breath_start * sr) : int(breath_end * sr)])
    rms_post_hit = _rms(samples[int(hit_at * sr) : int((hit_at + 0.6) * sr)])
    assert rms_breath < 0.65 * rms_post_hit, (
        f"Expected {breath_start:.2f}-{breath_end:.2f}s breath dip (<0.65x post-hit RMS), "
        f"got rms_breath={rms_breath:.5f}, rms_post_hit={rms_post_hit:.5f}"
    )

    # Audible dynamic contrast for the 3.2-3.65s redline breath before the pen stroke resolves
    red_start, red_end = (float(x) for x in foley["redlineBreath"])
    rms_redline_breath = _rms(samples[int(red_start * sr) : int(red_end * sr)])
    rms_after_redline = _rms(samples[int(red_end * sr) : int((red_end + 1.0) * sr)])
    assert rms_redline_breath < 0.65 * rms_after_redline, (
        f"Expected {red_start:.2f}-{red_end:.2f}s redline breath dip (<0.65x post-redline RMS), "
        f"got rms_redline_breath={rms_redline_breath:.5f}, rms_after_redline={rms_after_redline:.5f}"
    )
