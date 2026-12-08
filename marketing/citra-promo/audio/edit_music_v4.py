"""Edit approved Pixabay track ("Infographic Technology" #167600) to 90.000 s,
derive its beat/bar grid, generate minimal UI/sub SFX, and render a QA waveform.

Usage:
    .venv/bin/python marketing/citra-promo/audio/edit_music_v4.py
"""

from __future__ import annotations

import json
import re
import subprocess
import wave
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy import ndimage, signal

ROOT = Path(__file__).resolve().parents[1]
SOURCE_MP3 = ROOT / "audio" / "source" / "infographic_technology_167600.mp3"
MUSIC_WAV = ROOT / "public" / "audio" / "music_v4.wav"
SFX_CLICK_WAV = ROOT / "public" / "audio" / "sfx_click.wav"
SFX_LOW_HIT_WAV = ROOT / "public" / "audio" / "sfx_low_hit.wav"
BEATGRID_JSON = ROOT / "src" / "v4" / "beatgrid.json"
WAVEFORM_PNG = ROOT / "out" / "music_v4_waveform.png"

SR = 48_000
TARGET_DURATION_SEC = 90.0
TARGET_SAMPLES = int(round(SR * TARGET_DURATION_SEC))  # 4,320,000
CROSSFADE_MS = 24.0  # <= 30 ms equal-power crossfade centered on spliced bar lines
TARGET_LUFS = -14.0
TRUE_PEAK_CEILING_DB = -1.25  # margin below -1.0 dBTP gate

# Phrase-coherent bar plan (40 bars + natural resolve Bar 44..end = 90.000 s @ 115 BPM):
#   Intro  (0..8):   [0, 1, 2, 3, 2, 3, 4, 5]     -> 0.030 - 16.726s (repeats bars 2-3 inside sparse Act I)
#   Build  (8..16):  [2, 3, 4, 5, 6, 7, 8, 9]     -> 16.726 - 33.421s (unbroken 8-bar build into drop)
#   Drop+B (16..22): [10, 11, 12, 13, 14, 15]     -> 33.421 - 45.943s (cuts sustain bars 16-17; seam 15->18)
#   C      (22..26): [18, 19, 24, 25]             -> 45.943 - 54.291s (cuts sustain bars 20-23; seam 19->24)
#   Peak D (26..34): [26, 27, 28, 29, 30, 31, 32, 33] -> 54.291 - 70.987s (full 8-bar climax through Act III start)
#   Break  (34..36): [34, 35]                     -> 70.987 - 75.160s (2-bar breakdown breath)
#   Lift   (36..40): [36, 37, 42, 43]             -> 75.160 - 83.508s (cuts reprise bars 38-41; seam 37->42)
#   Outro  (40..end): source Bar 44..end          -> 83.508 - 89.690s + quiet hold to 90.000s
EDIT_BAR_INDICES: list[int] = [
    0, 1, 2, 3, 2, 3, 4, 5,
    2, 3, 4, 5, 6, 7, 8, 9,
    10, 11, 12, 13, 14, 15,
    18, 19, 24, 25,
    26, 27, 28, 29, 30, 31, 32, 33,
    34, 35,
    36, 37, 42, 43,
]
OUTRO_START_SOURCE_BAR = 44


def decode_audio(path: Path, sr: int = SR) -> np.ndarray:
    """Decode an audio file via ffmpeg into float64 stereo samples of shape (N, 2)."""
    if not path.exists():
        raise FileNotFoundError(f"Source audio not found: {path}")
    proc = subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-i",
            str(path),
            "-f",
            "f32le",
            "-acodec",
            "pcm_f32le",
            "-ac",
            "2",
            "-ar",
            str(sr),
            "pipe:1",
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg decode failed:\n{proc.stderr.decode('utf-8', errors='replace')}")
    return np.frombuffer(proc.stdout, dtype=np.float32).reshape(-1, 2).astype(np.float64)


def write_wav_24bit_stereo(path: Path, samples: np.ndarray, sr: int = SR) -> None:
    """Write float64 stereo array in [-1, 1] as 24-bit PCM stereo WAV."""
    path.parent.mkdir(parents=True, exist_ok=True)
    pcm = np.round(np.clip(samples, -1.0, 1.0) * float(2**23 - 1)).astype(np.int32)
    raw = np.zeros((pcm.shape[0], 2, 3), dtype=np.uint8)
    for byte_idx in range(3):
        raw[:, :, byte_idx] = (pcm >> (8 * byte_idx)) & 0xFF
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(3)
        w.setframerate(sr)
        w.writeframes(raw.tobytes())


def measure_ebur128(wav_path: Path) -> tuple[float, float]:
    """Measure integrated LUFS and true peak (dBTP) using ffmpeg ebur128=peak=true."""
    proc = subprocess.run(
        [
            "ffmpeg",
            "-hide_banner",
            "-nostats",
            "-i",
            str(wav_path),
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
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg ebur128 failed:\n{proc.stderr}")
    summary_idx = proc.stderr.rfind("Summary:")
    summary = proc.stderr[summary_idx:] if summary_idx != -1 else proc.stderr
    lufs_match = re.search(r"I:\s*([-+]?\d+(?:\.\d+)?)\s*LUFS", summary, re.IGNORECASE)
    peak_match = re.search(r"Peak:\s*([-+]?\d+(?:\.\d+)?)\s*dB(?:FS|TP)", summary, re.IGNORECASE)
    if not lufs_match or not peak_match:
        raise RuntimeError(f"Failed to parse ebur128 output:\n{summary}")
    return float(lufs_match.group(1)), float(peak_match.group(1))


def _best_phase_for_bpm(
    flux_hp: np.ndarray,
    dur: float,
    frame_rate: float,
    bpm: float,
    n_phases: int,
) -> tuple[float, float]:
    """Find beat phase (sec) maximizing mean local onset-flux peaks on the beat grid."""
    period = 60.0 / bpm
    best_score = -1.0
    best_phase = 0.0
    for ph in np.linspace(0.0, period, n_phases, endpoint=False):
        beat_times = np.arange(ph, dur - 2.0, period)
        idx = np.clip(np.round(beat_times * frame_rate).astype(int), 0, len(flux_hp) - 1)
        score = float(
            np.mean([flux_hp[max(0, i - 1) : min(len(flux_hp), i + 2)].max() for i in idx])
        )
        if score > best_score:
            best_score = score
            best_phase = float(ph)
    return best_score, best_phase


def estimate_bpm_and_bar_phase(audio: np.ndarray, sr: int = SR) -> tuple[float, float]:
    """Estimate tempo (BPM) and first downbeat phase (sec) via onset-strength autocorrelation
    and comb-filter alignment."""
    mono = audio.mean(axis=1)
    dur = len(mono) / sr
    hop = 128
    nperseg = 1024
    _, _, zxx = signal.stft(mono, fs=sr, nperseg=nperseg, noverlap=nperseg - hop)
    mag = np.log1p(100.0 * np.abs(zxx))
    flux = np.maximum(0.0, np.diff(mag, axis=1)).mean(axis=0)
    # Local adaptive baseline subtraction emphasizes crisp beat transients
    kernel = np.ones(25, dtype=np.float64) / 25.0
    flux_hp = np.maximum(0.0, flux - np.convolve(flux, kernel, mode="same"))

    frame_rate = sr / hop
    centered = flux_hp - flux_hp.mean()
    ac = np.correlate(centered, centered, mode="full")[len(centered) - 1 :]
    min_lag = int(round(frame_rate * 60.0 / 160.0))
    max_lag = int(round(frame_rate * 60.0 / 70.0))
    best_lag = min_lag + int(np.argmax(ac[min_lag : max_lag + 1]))
    coarse_bpm = 60.0 * frame_rate / best_lag

    # Refine BPM and beat phase around autocorrelation peak via comb-filter resonance
    best_score = -1.0
    best_bpm = coarse_bpm
    best_beat_phase = 0.0
    lo_bpm = max(70.0, coarse_bpm - 3.0)
    hi_bpm = min(160.0, coarse_bpm + 3.0)
    for bpm in np.linspace(lo_bpm, hi_bpm, 121):
        score, ph = _best_phase_for_bpm(flux_hp, dur, frame_rate, float(bpm), n_phases=100)
        if score > best_score:
            best_score = score
            best_bpm = float(bpm)
            best_beat_phase = ph

    # Round to nearest 0.5 BPM if within 0.25 BPM (studio tracks use exact BPMs)
    snapped_bpm = round(best_bpm * 2.0) / 2.0
    if abs(best_bpm - snapped_bpm) < 0.25:
        best_bpm = snapped_bpm
        _, best_beat_phase = _best_phase_for_bpm(flux_hp, dur, frame_rate, best_bpm, n_phases=250)

    # Align phase to the true onset edge of Bar 0 (compensating STFT window half-width)
    bar_phase = best_beat_phase
    first_energy = int(np.argmax(np.abs(mono) > 0.008)) / sr
    if abs(bar_phase - first_energy) < 0.040:
        bar_phase = round(max(0.0, min(bar_phase, first_energy)), 4)

    return round(best_bpm, 3), bar_phase


def _apply_equal_power_seam(
    left: np.ndarray,
    right: np.ndarray,
    source: np.ndarray,
    left_end_idx: int,
    right_start_idx: int,
    half_xf: int,
) -> None:
    """Apply a centered equal-power crossfade across a spliced bar boundary in-place,
    using natural audio before right_start_idx and after left_end_idx to keep timing exact."""
    out_post = source[left_end_idx : left_end_idx + half_xf]
    in_pre = source[right_start_idx - half_xf : right_start_idx]
    u = np.linspace(0.0, 1.0, 2 * half_xf, endpoint=False)
    w_out = np.cos(0.5 * np.pi * u)[:, None]
    w_in = np.sin(0.5 * np.pi * u)[:, None]
    blended = (
        np.vstack([left[-half_xf:], out_post]) * w_out
        + np.vstack([in_pre, right[:half_xf]]) * w_in
    )
    left[-half_xf:] = blended[:half_xf]
    right[:half_xf] = blended[half_xf:]


def assemble_edit(
    source: np.ndarray,
    bpm: float,
    phase: float,
    bar_sequence: list[int],
    outro_source_bar: int,
    crossfade_ms: float = CROSSFADE_MS,
    sr: int = SR,
) -> tuple[np.ndarray, list[float]]:
    """Assemble bar_sequence + natural outro tail with centered <=30ms equal-power crossfades
    strictly at non-contiguous bar seams, preserving exact bar timing with zero drift."""
    bar_dt = 240.0 / bpm
    half_xf = int(round((crossfade_ms * 0.5 / 1000.0) * sr))

    def bar_bounds(src_bar_idx: int) -> tuple[int, int]:
        s = int(round((phase + src_bar_idx * bar_dt) * sr))
        e = int(round((phase + (src_bar_idx + 1) * bar_dt) * sr))
        return s, e

    pieces: list[np.ndarray] = []
    # Keep initial lead-in before Bar 0 (0 .. phase)
    lead_end = int(round(phase * sr))
    if lead_end > 0:
        pieces.append(source[:lead_end].copy())

    splice_times: list[float] = []
    cur_sample = lead_end

    for pos, src_bar in enumerate(bar_sequence):
        s, e = bar_bounds(src_bar)
        seg = source[s:e].copy()
        pieces.append(seg)

        if pos > 0 and src_bar != bar_sequence[pos - 1] + 1:
            _, prev_e = bar_bounds(bar_sequence[pos - 1])
            _apply_equal_power_seam(pieces[-2], pieces[-1], source, prev_e, s, half_xf)
            splice_times.append(round(cur_sample / sr, 4))

        cur_sample += len(seg)

    # Append natural resolve from outro_source_bar to end of source
    outro_s, _ = bar_bounds(outro_source_bar)
    outro_tail = source[outro_s:].copy()
    if bar_sequence[-1] + 1 != outro_source_bar:
        _, prev_e = bar_bounds(bar_sequence[-1])
        _apply_equal_power_seam(pieces[-1], outro_tail, source, prev_e, outro_s, half_xf)
        splice_times.append(round(cur_sample / sr, 4))

    # Gentle cosine taper over last 250 ms of the natural tail so silence pad has zero step
    taper_n = min(int(0.25 * sr), len(outro_tail))
    taper = 0.5 * (1.0 + np.cos(np.linspace(0.0, np.pi, taper_n)))
    outro_tail[-taper_n:] *= taper[:, None]
    pieces.append(outro_tail)

    assembled = np.vstack(pieces)
    if len(assembled) < TARGET_SAMPLES:
        pad = np.zeros((TARGET_SAMPLES - len(assembled), 2), dtype=np.float64)
        assembled = np.vstack([assembled, pad])
    elif len(assembled) > TARGET_SAMPLES:
        assembled = assembled[:TARGET_SAMPLES].copy()
        taper_end = int(0.40 * sr)
        assembled[-taper_end:] *= (
            0.5 * (1.0 + np.cos(np.linspace(0.0, np.pi, taper_end)))
        )[:, None]

    # Gentle 15 ms cosine fade-in at t=0 for guaranteed click-free frame 0
    fade_in_n = int(0.015 * sr)
    assembled[:fade_in_n] *= (0.5 * (1.0 - np.cos(np.linspace(0.0, np.pi, fade_in_n))))[:, None]
    return assembled, splice_times


def true_peak_limit(samples: np.ndarray, ceiling_db: float = TRUE_PEAK_CEILING_DB, sr: int = SR) -> np.ndarray:
    """Transparent vectorized 4x-oversampled lookahead peak limiter preventing inter-sample clipping."""
    ceiling = 10.0 ** (ceiling_db / 20.0)
    up = signal.resample_poly(samples, 4, 1, axis=0)
    up_abs = np.max(np.abs(up), axis=1)
    # Downsample per-sample true peak back to 48 kHz via block maximum
    n_orig = samples.shape[0]
    true_peak_env = up_abs[: n_orig * 4].reshape(n_orig, 4).max(axis=1)

    if float(true_peak_env.max()) <= ceiling:
        return samples

    # Slight internal headroom (-0.04 dB) prevents smooth-gain FIR edge overshoot above ceiling
    raw_gain = np.minimum(1.0, (ceiling * 0.995) / np.maximum(true_peak_env, 1e-12))

    # Minimum-hold over [-half_win, +half_win] followed by normalized Hann smoothing over the same
    # radius guarantees env[i] <= raw_gain[i] everywhere while bounding |d(env)/di| <= 2 / (2*half_win + 1).
    half_win = max(1, int(round(0.005 * sr)))
    held = ndimage.minimum_filter1d(raw_gain, size=2 * half_win + 1, mode="nearest")
    hann = np.hanning(2 * half_win + 3)[1:-1]
    hann /= hann.sum()
    padded = np.pad(held, half_win, mode="edge")
    env = np.clip(signal.fftconvolve(padded, hann, mode="valid"), 0.0, 1.0)

    limited = samples * env[:, None]
    out_tp = float(np.abs(signal.resample_poly(limited, 4, 1, axis=0)).max())
    if out_tp > ceiling:
        limited = limited * ((ceiling / out_tp) * 0.9999)
    return limited


def normalize_lufs(
    samples: np.ndarray,
    tmp_wav: Path,
    target_lufs: float = TARGET_LUFS,
    ceiling_db: float = TRUE_PEAK_CEILING_DB,
) -> tuple[np.ndarray, float, float]:
    """Iteratively gain-match integrated LUFS via ffmpeg ebur128 while protecting true peak."""
    cur = true_peak_limit(samples, ceiling_db=ceiling_db)
    for _ in range(3):
        write_wav_24bit_stereo(tmp_wav, cur)
        lufs, tp = measure_ebur128(tmp_wav)
        if abs(lufs - target_lufs) <= 0.15 and tp <= -1.05:
            return cur, lufs, tp
        gain_db = target_lufs - lufs
        cur = true_peak_limit(cur * (10.0 ** (gain_db / 20.0)), ceiling_db=ceiling_db)
    write_wav_24bit_stereo(tmp_wav, cur)
    lufs, tp = measure_ebur128(tmp_wav)
    return cur, lufs, tp


def build_beatgrid(bpm: float, phase: float, bar_sequence: list[int]) -> dict[str, Any]:
    """Construct beatgrid JSON aligned to the edited 90.0 s waveform."""
    beat_dt = 60.0 / bpm
    bar_dt = 4.0 * beat_dt

    beats: list[float] = []
    k = 0
    while True:
        t = phase + k * beat_dt
        if t > TARGET_DURATION_SEC - 1e-6:
            break
        beats.append(round(t, 6))
        k += 1

    bars: list[float] = []
    b = 0
    while True:
        t = phase + b * bar_dt
        if t > TARGET_DURATION_SEC - 1e-6:
            break
        bars.append(round(t, 6))
        b += 1

    def bar_t(idx: int) -> float:
        return round(phase + idx * bar_dt, 6)

    # Bar offsets matching EDIT_BAR_INDICES sections:
    # 0..8 intro, 8..16 build, 16 drop (+ sustain 16..34), 34..36 breakdown, 36..40 lift, 40..90 outro
    sections = {
        "intro": [0.0, bar_t(8)],
        "build": [bar_t(8), bar_t(16)],
        "drop": bar_t(16),
        "breakdown": [bar_t(34), bar_t(36)],
        "lift": [bar_t(36), bar_t(len(bar_sequence))],
        "outro": [bar_t(len(bar_sequence)), TARGET_DURATION_SEC],
    }
    return {
        "bpm": bpm,
        "beats": beats,
        "bars": bars,
        "sections": sections,
    }


def generate_sfx_assets(sr: int = SR) -> None:
    """Synthesize sfx_click.wav (<=40ms, -30 dBFS peak) and sfx_low_hit.wav (<=1.2s decay)."""
    rng = np.random.default_rng(20261130)

    # 1. Soft UI tactile click (28 ms, exact -30.0 dBFS peak)
    n_click = int(round(0.028 * sr))
    t_c = np.arange(n_click, dtype=np.float64) / sr
    # Rapidly damped woody pitch body + gentle band-passed air micro-transient
    freq_c = 340.0 + 420.0 * np.exp(-t_c / 0.0022)
    phase_c = 2.0 * np.pi * np.cumsum(freq_c) / sr
    body_c = np.sin(phase_c) * np.exp(-t_c / 0.0032)

    sos_air = signal.butter(2, [1800.0 / (sr / 2), 4800.0 / (sr / 2)], "band", output="sos")
    air_c = signal.sosfilt(sos_air, rng.standard_normal(n_click)) * np.exp(-t_c / 0.0018)
    air_c /= max(float(np.abs(air_c).max()), 1e-9)

    mono_c = body_c + 0.32 * air_c
    # Smooth 0.6 ms attack and 4 ms tail cosine fade so endpoints are exact 0.0
    atk_c = int(round(0.0006 * sr))
    rel_c = int(round(0.0040 * sr))
    mono_c[:atk_c] *= 0.5 * (1.0 - np.cos(np.linspace(0.0, np.pi, atk_c)))
    mono_c[-rel_c:] *= 0.5 * (1.0 + np.cos(np.linspace(0.0, np.pi, rel_c)))
    mono_c *= (10.0 ** (-30.0 / 20.0)) / max(float(np.abs(mono_c).max()), 1e-12)
    click_stereo = np.stack([mono_c, mono_c], axis=1)
    write_wav_24bit_stereo(SFX_CLICK_WAV, click_stereo, sr=sr)

    # 2. Deep cinematic low sub hit for "never published" (1.10 s total, <= 1.2 s decay)
    n_hit = int(round(1.100 * sr))
    t_h = np.arange(n_hit, dtype=np.float64) / sr
    freq_h = 41.0 + 40.0 * np.exp(-t_h / 0.060)
    phase_h = 2.0 * np.pi * np.cumsum(freq_h) / sr
    sub_body = (
        np.sin(phase_h) * np.exp(-t_h / 0.22)
        + 0.14 * np.sin(2.0 * phase_h) * np.exp(-t_h / 0.12)
    )
    sos_thump = signal.butter(2, 130.0 / (sr / 2), "low", output="sos")
    thump = signal.sosfilt(sos_thump, rng.standard_normal(n_hit)) * np.exp(-t_h / 0.018)
    thump /= max(float(np.abs(thump).max()), 1e-9)

    # Subtle stereo air layer above 120 Hz while keeping < 100 Hz strictly mono-centered
    sos_felt = signal.butter(2, [120.0 / (sr / 2), 420.0 / (sr / 2)], "band", output="sos")
    felt_l = signal.sosfilt(sos_felt, rng.standard_normal(n_hit)) * np.exp(-t_h / 0.045)
    felt_r = signal.sosfilt(sos_felt, rng.standard_normal(n_hit)) * np.exp(-t_h / 0.045)
    felt_norm = max(float(np.abs(felt_l).max()), float(np.abs(felt_r).max()), 1e-9)

    core = sub_body + 0.18 * thump
    hit_l = core + 0.06 * (felt_l / felt_norm)
    hit_r = core + 0.06 * (felt_r / felt_norm)
    hit_stereo = np.stack([hit_l, hit_r], axis=1)

    atk_h = int(round(0.005 * sr))
    rel_h = int(round(0.140 * sr))
    hit_stereo[:atk_h] *= (0.5 * (1.0 - np.cos(np.linspace(0.0, np.pi, atk_h))))[:, None]
    hit_stereo[-rel_h:] *= (0.5 * (1.0 + np.cos(np.linspace(0.0, np.pi, rel_h))))[:, None]
    hit_stereo *= (10.0 ** (-6.0 / 20.0)) / max(float(np.abs(hit_stereo).max()), 1e-12)
    write_wav_24bit_stereo(SFX_LOW_HIT_WAV, hit_stereo, sr=sr)


def render_waveform_qa(
    samples: np.ndarray,
    beatgrid: dict[str, Any],
    splice_times: list[float],
    out_path: Path,
    sr: int = SR,
) -> None:
    """Render waveform + bar lines + section bands + drop/splice markers for visual QA."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    w, h = 2400, 760
    pad_l, pad_r, pad_t, pad_b = 70, 30, 88, 70
    plot_w = w - pad_l - pad_r
    plot_h = h - pad_t - pad_b
    mid_y = pad_t + plot_h // 2

    img = Image.new("RGB", (w, h), (15, 15, 14))
    draw = ImageDraw.Draw(img, "RGBA")

    def x_of(t: float) -> int:
        return int(round(pad_l + (t / TARGET_DURATION_SEC) * plot_w))

    sec = beatgrid["sections"]
    bands = [
        ("INTRO", sec["intro"][0], sec["intro"][1], (55, 78, 110, 42)),
        ("BUILD", sec["build"][0], sec["build"][1], (90, 95, 65, 42)),
        ("DROP+GROOVE", sec["drop"], sec["breakdown"][0], (165, 65, 48, 42)),
        ("BREAKDOWN", sec["breakdown"][0], sec["breakdown"][1], (60, 100, 95, 52)),
        ("LIFT", sec["lift"][0], sec["lift"][1], (75, 115, 82, 42)),
        ("OUTRO", sec["outro"][0], sec["outro"][1], (70, 70, 85, 42)),
    ]
    font_sm = ImageFont.load_default()
    for label, t0, t1, rgba in bands:
        x0, x1 = x_of(t0), x_of(t1)
        draw.rectangle([x0, pad_t, x1, pad_t + plot_h], fill=rgba)
        draw.text((x0 + 8, pad_t + 8), f"{label}\n{t0:.2f}-{t1:.2f}s", fill=(230, 226, 218, 220), font=font_sm)

    # Bar lines
    for b_idx, bar_t in enumerate(beatgrid["bars"]):
        xb = x_of(bar_t)
        col = (244, 241, 234, 65) if b_idx % 4 == 0 else (244, 241, 234, 28)
        draw.line([(xb, pad_t), (xb, pad_t + plot_h)], fill=col, width=1)
        if b_idx % 4 == 0:
            draw.text((xb + 2, pad_t + plot_h + 8), f"B{b_idx} ({bar_t:.1f}s)", fill=(195, 190, 180, 210), font=font_sm)

    # Waveform min/max envelope per pixel column
    mono = samples.mean(axis=1)
    half_h = int(plot_h * 0.42)
    draw.line([(pad_l, mid_y), (pad_l + plot_w, mid_y)], fill=(255, 255, 255, 35), width=1)
    for px in range(plot_w):
        i0 = int(px * len(mono) / plot_w)
        i1 = max(i0 + 1, int((px + 1) * len(mono) / plot_w))
        chunk = mono[i0:i1]
        pk = float(np.max(np.abs(chunk)))
        rms = float(np.sqrt(np.mean(chunk**2)))
        x = pad_l + px
        ypk = int(round(pk * half_h))
        yrms = int(round(rms * half_h))
        draw.line([(x, mid_y - ypk), (x, mid_y + ypk)], fill=(120, 175, 220, 145), width=1)
        draw.line([(x, mid_y - yrms), (x, mid_y + yrms)], fill=(235, 230, 215, 210), width=1)

    # Splice seam markers (amber)
    for st in splice_times:
        xs = x_of(st)
        draw.line([(xs, pad_t + 36), (xs, pad_t + plot_h)], fill=(255, 195, 65, 220), width=2)
        draw.text((xs + 4, pad_t + plot_h - 22), f"SPLICE {st:.2f}s", fill=(255, 205, 95, 240), font=font_sm)

    # Drop marker (vermilion)
    xd = x_of(sec["drop"])
    draw.line([(xd, pad_t), (xd, pad_t + plot_h)], fill=(235, 68, 56, 255), width=3)
    draw.text((xd + 6, pad_t + 44), f"DROP {sec['drop']:.2f}s (Bar 16)", fill=(255, 110, 95, 255), font=font_sm)

    draw.text(
        (pad_l, 24),
        f"CITRA Film v4 Music Edit | BPM {beatgrid['bpm']} | 90.000s (4,320,000 samples @ 48kHz) | Amber = Splice Seams | Red = Drop",
        fill=(244, 241, 234, 255),
        font=font_sm,
    )
    img.save(out_path)


def main() -> None:
    source = decode_audio(SOURCE_MP3)
    bpm, phase = estimate_bpm_and_bar_phase(source)
    edited, splice_times = assemble_edit(
        source,
        bpm=bpm,
        phase=phase,
        bar_sequence=EDIT_BAR_INDICES,
        outro_source_bar=OUTRO_START_SOURCE_BAR,
    )
    normalized, lufs, true_peak = normalize_lufs(edited, MUSIC_WAV)
    beatgrid = build_beatgrid(bpm=bpm, phase=phase, bar_sequence=EDIT_BAR_INDICES)

    BEATGRID_JSON.parent.mkdir(parents=True, exist_ok=True)
    BEATGRID_JSON.write_text(json.dumps(beatgrid, indent=2) + "\n", encoding="utf-8")

    generate_sfx_assets()
    render_waveform_qa(normalized, beatgrid=beatgrid, splice_times=splice_times, out_path=WAVEFORM_PNG)

    sec = beatgrid["sections"]
    print(f"Estimated BPM={bpm:.3f}, phase={phase:.4f}s")
    print(f"Wrote {MUSIC_WAV} ({len(normalized)} samples, {len(normalized)/SR:.3f}s)")
    print(f"Loudness: {lufs:.2f} LUFS, True Peak: {true_peak:.2f} dBTP")
    print(f"Splice seams (s): {splice_times}")
    print(
        "Sections: "
        f"intro={sec['intro']} | build={sec['build']} | drop={sec['drop']} | "
        f"breakdown={sec['breakdown']} | lift={sec['lift']} | outro={sec['outro']}"
    )
    print(f"Wrote {BEATGRID_JSON} ({len(beatgrid['beats'])} beats, {len(beatgrid['bars'])} bars)")
    print(f"Wrote {SFX_CLICK_WAV} and {SFX_LOW_HIT_WAV}")
    print(f"Wrote QA waveform {WAVEFORM_PNG}")


if __name__ == "__main__":
    main()
