"""CITRA 90s Editorial Flagship Film — Shared-Room Organic Acoustic Score & Foley.

Synthesised 100% deterministically from first principles (48 kHz, 24-bit Stereo,
exact 90.0s / 4,320,000 frames) and locked to ``src/timeline.json`` (`beats` and
`foley`). Built around a D Major / B Minor chamber palette:
  - Warm felt Rhodes / electric piano (damped hammer attack + bell tine + warm decay)
  - Karplus-Strong physical wooden marimba & plucked harp counter-melodies
  - Warm resonant upright bass pluck
  - Tactile shared-room desk foley (pen scratch, parchment lifts, muted clicks,
    deep damped felt thud, warm marimba resolution)
All voices and foley share ONE wooden chamber convolution reverb (`IR_CHAMBER`),
with explicit -12 dB breath ducks before `[3] Kowalski`'s redline (`3.2-3.65s`) and
before the `HALLUCINATION` lock (`24.5-25.0s`), stripping cleanly to solo warm
felt Rhodes from `85.5s` to a natural silence before `89.9s`.

Usage:
    .venv/bin/python marketing/citra-promo/audio/make_music.py
"""

from __future__ import annotations

import json
import wave
from pathlib import Path

import numpy as np
from scipy import ndimage, signal

ROOT = Path(__file__).resolve().parents[1]
TL = json.loads((ROOT / "src" / "timeline.json").read_text(encoding="utf-8"))
SR = 48_000
DUR = float(TL["durationSec"])
N = int(round(SR * DUR))
rng = np.random.default_rng(20261129)


# ----------------------------------------------------------------- DSP helpers
def t_arr(n: int) -> np.ndarray:
    return np.arange(n, dtype=np.float64) / SR


def midi(m: float) -> float:
    return 440.0 * 2.0 ** ((m - 69.0) / 12.0)


def stereo_pan(mono: np.ndarray, pan: float) -> np.ndarray:
    """Equal-power stereo pan in [-0.9, 0.9]."""
    p = float(np.clip(pan, -0.9, 0.9))
    theta = (p + 1.0) * (np.pi / 4.0)
    return np.stack([mono * np.cos(theta), mono * np.sin(theta)], axis=1)


def place(
    dry_buf: np.ndarray,
    send_buf: np.ndarray | None,
    clip: np.ndarray,
    at: float,
    gain: float = 1.0,
    send_level: float = 0.25,
) -> None:
    """Mix mono or stereo `clip` into `dry_buf` and optional shared chamber `send_buf`."""
    i = int(round(at * SR))
    if i >= dry_buf.shape[0] or i + clip.shape[0] <= 0:
        return
    if clip.ndim == 1:
        clip = np.stack([clip, clip], axis=1)
    dst_start = max(i, 0)
    dst_end = min(dry_buf.shape[0], i + clip.shape[0])
    src_start = max(0, -i)
    src_end = src_start + (dst_end - dst_start)
    seg = gain * clip[src_start:src_end]
    dry_buf[dst_start:dst_end] += seg
    if send_buf is not None and send_level > 0.0:
        send_buf[dst_start:dst_end] += send_level * seg


def lp(x: np.ndarray, fc: float, order: int = 2) -> np.ndarray:
    cutoff = min(max(fc, 20.0), SR / 2 - 120.0) / (SR / 2)
    sos = signal.butter(order, cutoff, "low", output="sos")
    return signal.sosfilt(sos, x, axis=0)


def hp(x: np.ndarray, fc: float, order: int = 2) -> np.ndarray:
    cutoff = min(max(fc, 16.0), SR / 2 - 120.0) / (SR / 2)
    sos = signal.butter(order, cutoff, "high", output="sos")
    return signal.sosfilt(sos, x, axis=0)


def bp(x: np.ndarray, lo: float, hi: float, order: int = 2) -> np.ndarray:
    lo_n = max(20.0, lo) / (SR / 2)
    hi_n = min(hi, SR / 2 - 120.0) / (SR / 2)
    if lo_n >= hi_n:
        return np.zeros_like(x)
    sos = signal.butter(order, [lo_n, hi_n], "band", output="sos")
    return signal.sosfilt(sos, x, axis=0)


def build_wooden_chamber_ir(seconds: float = 1.9, predelay: float = 0.014) -> np.ndarray:
    """Create ONE shared warm wooden chamber IR (early reflections + damped wood tail)."""
    n = int(round(seconds * SR))
    t = t_arr(n)

    # Dual-band decay: warm wood lows/mids linger (1.9s), upper sheen absorbs smoothly
    low_noise = lp(rng.standard_normal((n, 2)), 1650.0, order=2)
    high_noise = hp(lp(rng.standard_normal((n, 2)), 5200.0, order=2), 1650.0, order=2)
    tail = low_noise * np.exp(-t * 3.0)[:, None] + high_noise * 0.42 * np.exp(-t * 7.2)[:, None]

    # Subtle asymmetric wooden early reflections (9ms .. 58ms)
    early = np.zeros((n, 2))
    reflections = [
        (0.0092, 0.55, 0.35),
        (0.0147, 0.34, 0.52),
        (0.0213, 0.44, 0.28),
        (0.0285, 0.25, 0.41),
        (0.0361, 0.34, 0.24),
        (0.0448, 0.20, 0.31),
        (0.0532, 0.25, 0.18),
        (0.0615, 0.15, 0.21),
    ]
    for delay_s, gl, gr in reflections:
        idx = int(round(delay_s * SR))
        if idx < n:
            early[idx, 0] += gl
            early[idx, 1] += gr
    early = lp(early, 3400.0, order=2) * 0.65

    pd = np.zeros((int(round(predelay * SR)), 2))
    ir = np.concatenate([pd, early + tail * 0.34], axis=0)[:n]
    ir *= np.clip((seconds - np.arange(len(ir)) / SR) / 0.12, 0.0, 1.0)[:, None]
    ir /= np.sqrt(np.sum(ir**2, axis=0)) + 1e-12
    return ir


IR_CHAMBER = build_wooden_chamber_ir(seconds=1.9, predelay=0.014)


def convolve_chamber(send_buf: np.ndarray) -> np.ndarray:
    """Convolve a stereo room-send buffer through the single shared `IR_CHAMBER`."""
    wet = np.stack(
        [signal.fftconvolve(send_buf[:, c], IR_CHAMBER[:, c])[: send_buf.shape[0]] for c in range(2)],
        axis=1,
    )
    return wet


# ----------------------------------------------------------------- Organic Acoustic Instruments
def felt_rhodes(
    m: float,
    dur: float = 2.6,
    vel: float = 0.85,
    pan: float = 0.0,
    tine_amt: float = 0.11,
    felt_hammer: float = 0.10,
) -> np.ndarray:
    """Warm felt Rhodes / electric piano (damped hammer attack + bell tine + warm decay)."""
    n = max(64, int(round(dur * SR)))
    t = t_arr(n)
    f = midi(m)
    vel_c = float(np.clip(vel, 0.15, 1.15))

    # Fundamental + soft warm harmonics (upper partials decay faster for felt warmth)
    reg_scale = np.clip(440.0 / max(f, 80.0), 0.55, 1.5)
    d1 = 0.92 / reg_scale
    d2 = 1.95 / reg_scale
    d3 = 3.80 / reg_scale

    tone = (
        1.00 * np.sin(2.0 * np.pi * f * t) * np.exp(-t * d1)
        + 0.30 * vel_c * np.sin(2.0 * np.pi * 2.0 * f * t + 0.08) * np.exp(-t * d2)
        + 0.09 * vel_c * np.sin(2.0 * np.pi * 3.0 * f * t + 0.16) * np.exp(-t * d3)
    )

    # Bell tine attack (soft vintage Rhodes fork ping, damped quickly)
    tine_f = min(f * 4.0, 5200.0)
    tine = (
        tine_amt
        * vel_c
        * np.sin(2.0 * np.pi * tine_f * t)
        * np.exp(-t * 17.5)
    )

    # Soft felt hammer thump
    hammer = (
        bp(rng.standard_normal(n), 140.0, 560.0, order=2)
        * np.exp(-t * 105.0)
        * felt_hammer
        * vel_c
    )

    # Subtle gentle stereo chorus / warmth + slow tremolo breathe
    onset = 1.0 - np.exp(-t * 480.0)
    fade_n = min(n, int(0.045 * SR))
    release = np.ones(n)
    if fade_n > 0:
        release[-fade_n:] = 0.5 * (1.0 + np.cos(np.pi * np.arange(fade_n) / fade_n))

    core = (tone + tine + hammer) * onset * release * 0.088 * vel_c
    core = lp(core, 3500.0 + 1300.0 * vel_c, order=2)

    # Gentle stereo width: slight left/right micro-detune and soft pan
    trem_l = 1.0 + 0.045 * np.sin(2.0 * np.pi * 0.55 * t)
    trem_r = 1.0 - 0.045 * np.sin(2.0 * np.pi * 0.55 * t)
    shimmer = 0.02 * vel_c * np.sin(2.0 * np.pi * (f * 1.0012) * t) * np.exp(-t * d1 * 1.1) * onset * release
    st = stereo_pan(core, pan)
    st[:, 0] = (st[:, 0] + shimmer * 0.45) * trem_l
    st[:, 1] = (st[:, 1] - shimmer * 0.45) * trem_r
    return st


def _karplus_strong_waveguide(
    freq: float,
    dur: float,
    tau_sec: float,
    bright: float,
    b: float,
    excitation_tone: float,
) -> np.ndarray:
    """Tuned block-vectorized Karplus-Strong physical waveguide with fractional delay."""
    n = max(256, int(round(dur * SR)))
    d_eff = max(6.0, SR / freq - b)
    d_int = int(np.floor(d_eff))
    frac = d_eff - d_int
    init_len = min(n, d_int + 2)

    noise_burst = rng.standard_normal(init_len * 4)
    exc = lp(noise_burst, min(freq * bright, SR / 2 - 200.0), order=2)[-init_len:]
    exc = exc / (np.max(np.abs(exc)) + 1e-9)
    u = np.arange(init_len, dtype=np.float64) / max(init_len, 1)
    exc = exc * (1.0 - excitation_tone) + np.sin(2.0 * np.pi * u) * excitation_tone
    exc -= np.mean(exc)

    y = np.zeros(n, dtype=np.float64)
    y[:init_len] = exc

    rho = float(np.clip(np.exp(-1.0 / max(freq * tau_sec, 1e-3)), 0.90, 0.9993))
    step = max(1, d_int - 2)
    i = init_len
    while i < n:
        L = min(step, n - i)
        idx = np.arange(i, i + L)
        w0 = (1.0 - frac) * y[idx - d_int] + frac * y[idx - d_int - 1]
        w1 = (1.0 - frac) * y[idx - d_int - 1] + frac * y[idx - d_int - 2]
        y[i : i + L] = rho * ((1.0 - b) * w0 + b * w1)
        i += L

    # Soft onset & tail release
    t = t_arr(n)
    y *= 1.0 - np.exp(-t * 620.0)
    fade_n = min(n, int(0.03 * SR))
    if fade_n > 0:
        y[-fade_n:] *= np.linspace(1.0, 0.0, fade_n)
    return y


def karplus_marimba(m: float, dur: float = 0.78, vel: float = 0.80, pan: float = 0.0) -> np.ndarray:
    """Organic Karplus-Strong wooden marimba bar pluck with rosewood body resonance."""
    n = max(256, int(round(dur * SR)))
    t = t_arr(n)
    f = midi(m)
    vel_c = float(np.clip(vel, 0.15, 1.15))

    ks = _karplus_strong_waveguide(
        freq=f,
        dur=dur,
        tau_sec=0.46,
        bright=2.5 + 0.6 * vel_c,
        b=0.44,
        excitation_tone=0.58,
    )
    # Rosewood bar modal warmth (fundamental + 3.98x overtone transient) + yarn mallet knock
    wood_bar = (
        0.52 * np.sin(2.0 * np.pi * f * t) * np.exp(-t * 9.5)
        + 0.14 * vel_c * np.sin(2.0 * np.pi * min(3.98 * f, 6500.0) * t) * np.exp(-t * 36.0)
    )
    mallet = bp(rng.standard_normal(n), 280.0, 1450.0, order=2) * np.exp(-t * 170.0) * 0.16
    mono = lp(ks * 0.42 + wood_bar + mallet, 3400.0, order=2) * 0.155 * vel_c
    return stereo_pan(mono, pan)


def karplus_harp(m: float, dur: float = 1.85, vel: float = 0.74, pan: float = 0.0) -> np.ndarray:
    """Warm Karplus-Strong plucked chamber harp string."""
    f = midi(m)
    vel_c = float(np.clip(vel, 0.15, 1.1))
    ks = _karplus_strong_waveguide(
        freq=f,
        dur=dur,
        tau_sec=1.55,
        bright=4.2 + 1.1 * vel_c,
        b=0.28,
        excitation_tone=0.42,
    )
    mono = lp(ks, 4800.0, order=2) * 0.110 * vel_c
    return stereo_pan(mono, pan)


def upright_bass(m: float, dur: float = 1.65, vel: float = 0.86) -> np.ndarray:
    """Warm resonant acoustic upright bass finger pluck (fundamental + damped harmonics)."""
    n = max(128, int(round(dur * SR)))
    t = t_arr(n)
    f = midi(m)
    vel_c = float(np.clip(vel, 0.2, 1.15))

    # Subtle acoustic pitch settle on finger pluck (+1.4% settling in ~22ms)
    inst_f = f * (1.0 + 0.014 * np.exp(-t * 135.0))
    phase = 2.0 * np.pi * np.cumsum(inst_f) / SR

    body = (
        1.00 * np.sin(phase) * np.exp(-t * 1.45)
        + 0.46 * np.sin(2.0 * phase + 0.1) * np.exp(-t * 2.85)
        + 0.16 * np.sin(3.0 * phase + 0.2) * np.exp(-t * 5.20)
    )
    wood_knock = bp(rng.standard_normal(n), 95.0, 390.0, order=2) * np.exp(-t * 72.0) * 0.22
    mono = lp(body + wood_knock, 540.0, order=2)
    mono = np.tanh(mono * 1.15) * (1.0 - np.exp(-t * 280.0))

    fade_n = min(n, int(0.04 * SR))
    if fade_n > 0:
        mono[-fade_n:] *= np.linspace(1.0, 0.0, fade_n)

    mono *= 0.24 * vel_c
    return stereo_pan(mono, -0.05)


# ----------------------------------------------------------------- Shared-Room Tactile Foley
def foley_pen_scratch(dur: float = 0.62) -> np.ndarray:
    """Fountain-pen nib scratching thick cotton rag paper (2 fluid strokes)."""
    n = int(round(dur * SR))
    t = t_arr(n)
    nz = rng.standard_normal(n)
    nib_grit = bp(nz, 1500.0, 4400.0, order=2)
    fiber = bp(nz, 480.0, 1300.0, order=2)

    # Stroke 1: curved vermilion circle (0.04..0.37s); Stroke 2: quick strike (0.41..0.58s)
    s1 = np.exp(-((t - 0.21) / 0.10) ** 2) * (0.65 + 0.35 * np.sin(2.0 * np.pi * 16.0 * t))
    s2 = np.exp(-((t - 0.49) / 0.055) ** 2) * 1.15
    env = (s1 + s2) * np.clip(t / 0.055, 0.0, 1.0) * np.clip((dur - t) / 0.04, 0.0, 1.0)
    mono = (nib_grit * 0.72 + fiber * 0.48) * env * 0.30
    return stereo_pan(mono, 0.14)


def foley_parchment_lift(dur: float = 0.36, gain: float = 1.0) -> np.ndarray:
    """Soft archival parchment / page lift whisper."""
    n = int(round(dur * SR))
    t = t_arr(n)
    nz = rng.standard_normal(n)
    rustle = bp(nz, 620.0, 2500.0, order=2)
    air_bend = bp(nz, 190.0, 480.0, order=2)
    u = np.clip(t / dur, 0.0, 1.0)
    env = (np.sin(np.pi * u) ** 1.6) * (0.78 + 0.22 * np.sin(2.0 * np.pi * 11.0 * t))
    mono = (rustle * 0.68 + air_bend * 0.42) * env * 0.17 * gain
    return stereo_pan(mono, -0.10)


def foley_muted_click(pan: float = 0.08) -> np.ndarray:
    """Crisp, muted mechanical/trackpad press + soft release."""
    n = int(round(0.065 * SR))
    t = t_arr(n)
    nz = rng.standard_normal(n)

    # Press at 0ms
    press_thump = np.sin(2.0 * np.pi * 215.0 * t) * np.exp(-t * 240.0) * 0.42
    press_snap = bp(nz, 1400.0, 3600.0, order=2) * np.exp(-t * 480.0) * 0.38

    # Soft release at 24ms
    rel_idx = int(0.024 * SR)
    rel = np.zeros(n)
    tr = t_arr(n - rel_idx)
    rel[rel_idx:] = (
        np.sin(2.0 * np.pi * 285.0 * tr) * np.exp(-tr * 290.0) * 0.18
        + bp(nz[rel_idx:], 1600.0, 3900.0, order=2) * np.exp(-tr * 520.0) * 0.15
    )

    mono = (press_thump + press_snap + rel) * 0.38
    return stereo_pan(mono, pan)


def foley_felt_thud() -> np.ndarray:
    """Deep, damped felt mallet / ledger stamp thud for the 25.0s HALLUCINATION lock."""
    n = int(round(0.72 * SR))
    t = t_arr(n)
    f = 48.0 + 52.0 * np.exp(-t * 28.0)
    ph = 2.0 * np.pi * np.cumsum(f) / SR
    sub = np.sin(ph) * np.exp(-t * 5.6) * (1.0 - np.exp(-t * 360.0))
    felt = lp(rng.standard_normal(n), 410.0, order=2) * np.exp(-t * 42.0) * 0.55
    wood = bp(rng.standard_normal(n), 110.0, 290.0, order=2) * np.exp(-t * 24.0) * 0.32
    mono = np.tanh((sub * 0.88 + felt + wood) * 1.25) * 0.46
    fade_n = int(0.04 * SR)
    mono[-fade_n:] *= np.linspace(1.0, 0.0, fade_n)
    return stereo_pan(mono, 0.0)


# ----------------------------------------------------------------- Composition (D Major / B Minor)
music_dry = np.zeros((N, 2), dtype=np.float64)
music_send = np.zeros((N, 2), dtype=np.float64)
foley_dry = np.zeros((N, 2), dtype=np.float64)
foley_send = np.zeros((N, 2), dtype=np.float64)


def add_rhodes_chord(
    notes: list[int],
    at: float,
    dur: float,
    vel: float = 0.78,
    roll_sec: float = 0.018,
    tine_amt: float = 0.10,
) -> None:
    """Play a gently rolled warm felt Rhodes chord with subtle human micro-timing."""
    for idx, note in enumerate(notes):
        micro = float(rng.uniform(-0.004, 0.004))
        pan = -0.18 + 0.36 * (idx / max(len(notes) - 1, 1))
        v = vel * (0.94 + 0.10 * (idx == len(notes) - 1))
        place(
            music_dry,
            music_send,
            felt_rhodes(note, dur=dur, vel=v, pan=pan, tine_amt=tine_amt),
            at + idx * roll_sec + micro,
            gain=1.0,
            send_level=0.30,
        )


def add_marimba_line(
    events: list[tuple[float, int, float, float]],
    instrument: str = "marimba",
    send_level: float = 0.28,
) -> None:
    """Place `(time_sec, midi_note, vel, dur)` wooden marimba or harp plucks."""
    for idx, (at, note, vel, dur) in enumerate(events):
        pan = float(np.clip((note - 66.0) / 22.0, -0.45, 0.45)) + (0.08 if idx % 2 else -0.08)
        micro = float(rng.uniform(-0.003, 0.003))
        clip = (
            karplus_marimba(note, dur=dur, vel=vel, pan=pan)
            if instrument == "marimba"
            else karplus_harp(note, dur=dur, vel=vel, pan=pan)
        )
        place(music_dry, music_send, clip, at + micro, gain=1.0, send_level=send_level)


def add_bass(at: float, note: int, dur: float = 1.6, vel: float = 0.84) -> None:
    place(music_dry, music_send, upright_bass(note, dur=dur, vel=vel), at, gain=1.0, send_level=0.10)


# Harmonic voicings in D Major / B Minor (Dmaj9 -> Bm9 -> Gmaj7 -> A6/9 + Em9/F#m7 color)
DMAJ9 = [50, 57, 64, 66, 73]
BM9 = [47, 54, 61, 62, 69]
GMAJ7 = [43, 50, 54, 59, 62, 69]
A6_9 = [45, 52, 54, 59, 61, 64]
EM9 = [40, 52, 55, 59, 62, 66]
FSM7 = [42, 54, 57, 61, 64, 69]
BM_DARK = [47, 54, 61, 62, 66]

beats_by_id = {b["id"]: b for b in TL["beats"]}


def beat_span(bid: str) -> tuple[float, float, float]:
    """Return `(start, mid, end)` in seconds for a beat ID from `timeline.json`."""
    b = beats_by_id[bid]
    s, e = float(b["start"]), float(b["end"])
    return s, 0.5 * (s + e), e


fx = TL["foley"]
rb0, rb1 = (float(x) for x in fx["redlineBreath"])
hb0, hb1 = (float(x) for x in fx["hallucinationBreath"])
t_pen = float(fx["penStroke"])
t_hit = float(fx["hallucinationHit"])
t_resolve = float(fx["autoHealResolve"])

# === Movement I (Beats 1.1 - 1.3): The Quiet Crack ===
s11, m11, e11 = beat_span("1.1")
s12, _, e12 = beat_span("1.2")
s13, m13, e13 = beat_span("1.3")

add_rhodes_chord(DMAJ9, s11 + 0.04, dur=(m11 - s11) + 0.20, vel=0.66, roll_sec=0.022, tine_amt=0.07)
add_rhodes_chord(BM9, m11 + 0.02, dur=(e11 - m11) + 0.55, vel=0.72, roll_sec=0.022, tine_amt=0.07)
add_bass(s11 + 0.04, 38, dur=(m11 - s11), vel=0.68)
add_bass(m11 + 0.02, 47, dur=(e11 - m11) + 0.45, vel=0.72)
add_marimba_line(
    [
        (s11 + 0.42, 74, 0.56, 1.5),
        (s11 + 0.84, 78, 0.60, 1.5),
        (s11 + 1.26, 76, 0.54, 1.5),
        (m11 + 0.42, 73, 0.60, 1.3),
        (m11 + 0.88, 69, 0.58, 1.1),
    ],
    instrument="harp",
)

# Beat 1.2: redlineBreath (-12 dB duck) -> penStroke -> minor turn
m12_post = 0.5 * (rb1 + e12)
add_rhodes_chord(BM9, rb1 + 0.01, dur=(m12_post - rb1) + 0.15, vel=0.80, roll_sec=0.018, tine_amt=0.10)
add_rhodes_chord(GMAJ7, m12_post, dur=(e12 - m12_post) + 0.10, vel=0.82, roll_sec=0.018, tine_amt=0.10)
add_bass(rb1 + 0.01, 35, dur=(m12_post - rb1), vel=0.82)
add_bass(m12_post, 43, dur=(e12 - m12_post), vel=0.84)
add_marimba_line(
    [
        (rb1 + 0.40, 69, 0.66, 0.72),
        (rb1 + 0.80, 73, 0.70, 0.72),
        (rb1 + 1.20, 74, 0.66, 0.72),
        (m12_post + 0.38, 71, 0.70, 0.78),
        (m12_post + 0.82, 74, 0.74, 0.78),
        (e12 - 0.38, 78, 0.72, 0.78),
    ],
    instrument="marimba",
)

# Beat 1.3: Botanical Brand Stamp
add_rhodes_chord(DMAJ9, s13, dur=(m13 - s13) + 0.20, vel=0.88, roll_sec=0.015, tine_amt=0.12)
add_rhodes_chord(A6_9, m13 + 0.05, dur=(e13 - m13) + 0.15, vel=0.86, roll_sec=0.015, tine_amt=0.12)
add_bass(s13, 42, dur=(m13 - s13) + 0.05, vel=0.88)
add_bass(m13 + 0.05, 45, dur=(e13 - m13) + 0.05, vel=0.88)
add_marimba_line(
    [
        (s13 + 0.25, 74, 0.76, 1.4),
        (s13 + 0.60, 78, 0.78, 1.4),
        (m13 + 0.25, 81, 0.80, 1.4),
        (e13 - 0.32, 76, 0.74, 1.3),
    ],
    instrument="harp",
)


def schedule_pulse_section(
    t_start: float,
    t_end: float,
    chord: list[int],
    bass_note: int,
    marimba_pattern: list[int],
    intensity: float = 1.0,
    chord_dur: float | None = None,
    use_harp: bool = False,
) -> None:
    """Fill an editorial phrase with warm Rhodes chord, upright bass pulse, and KS marimba/harp."""
    span = t_end - t_start
    c_dur = chord_dur if chord_dur is not None else min(span + 0.25, 2.8)
    add_rhodes_chord(chord, t_start, dur=c_dur, vel=0.78 * intensity, roll_sec=0.016, tine_amt=0.10 * intensity)
    if span > 2.2:
        # Gentle mid-phrase Rhodes re-voicing so harmonic body stays rich
        mid_notes = [chord[1], chord[2], chord[3], chord[-1] + 12] if len(chord) >= 4 else chord
        add_rhodes_chord(
            mid_notes,
            t_start + span * 0.5,
            dur=min(span * 0.52 + 0.2, 2.4),
            vel=0.66 * intensity,
            roll_sec=0.020,
            tine_amt=0.08 * intensity,
        )

    # Upright bass on downbeat and gentle half-phrase step
    add_bass(t_start, bass_note, dur=min(1.5, span * 0.55), vel=0.86 * intensity)
    if span > 1.7:
        add_bass(t_start + span * 0.5, bass_note + 7 if span > 2.1 else bass_note, dur=min(1.4, span * 0.48), vel=0.74 * intensity)

    # Wooden marimba / harp rhythmic steps (~0.36-0.42s natural chamber pulse)
    step = 0.38 if intensity >= 0.95 else 0.42
    n_steps = max(2, int((span - 0.14) / step))
    ev = []
    for k in range(n_steps):
        tk = t_start + 0.14 + k * ((span - 0.20) / n_steps)
        m_note = marimba_pattern[k % len(marimba_pattern)]
        vel = (0.78 if k % 2 == 0 else 0.62) * intensity
        ev.append((tk, m_note, vel, 0.76 if not use_harp else 1.45))
    add_marimba_line(ev, instrument="harp" if use_harp else "marimba")


# === Movement II (Beats 2.1 - 2.4): Ingest & Federated Verification ===
s21, m21, e21 = beat_span("2.1")
s22, m22, e22 = beat_span("2.2")
s23, m23, e23 = beat_span("2.3")
s24, _, e24 = beat_span("2.4")

schedule_pulse_section(s21, m21, DMAJ9, 38, [66, 69, 74, 73, 69], intensity=0.92)
schedule_pulse_section(m21, e21, BM9, 35, [62, 66, 69, 73, 74], intensity=0.94)
schedule_pulse_section(s22, m22, GMAJ7, 43, [62, 66, 67, 71, 74], intensity=0.96)
schedule_pulse_section(m22, e22, A6_9, 45, [64, 66, 69, 73, 76], intensity=0.98)
schedule_pulse_section(s23, m23, DMAJ9, 38, [66, 73, 74, 78, 76, 73], intensity=1.02)
schedule_pulse_section(m23, e23, FSM7, 42, [64, 69, 73, 76, 73, 69], intensity=1.00)

# Beat 2.4 sustains gently into the hallucinationBreath (-12 dB duck) before t_hit
schedule_pulse_section(s24, hb0, EM9, 40, [64, 67, 71, 74, 71, 67], intensity=0.94, chord_dur=(hb0 - s24) + 0.4)

# HALLUCINATION lock (deep felt thud + low dark Bm resonance)
lock_dur = max(0.55, (e24 - t_hit) + 0.35)
add_rhodes_chord(BM_DARK, t_hit, dur=lock_dur, vel=0.92, roll_sec=0.008, tine_amt=0.14)
add_bass(t_hit, 35, dur=min(0.80, lock_dur), vel=0.96)
add_marimba_line([(t_hit + 0.18, 62, 0.72, 0.55), (t_hit + 0.38, 66, 0.68, 0.50)], instrument="marimba")

# === Movement III (Beats 3.1 - 3.5): Explainable Forensic Proof ===
s31, m31, e31 = beat_span("3.1")
s32, m32, e32 = beat_span("3.2")
s33, m33, e33 = beat_span("3.3")
s34, m34, e34 = beat_span("3.4")
s35, _, e35 = beat_span("3.5")

schedule_pulse_section(s31, m31, BM9, 35, [62, 66, 69, 74, 73], intensity=0.92)
schedule_pulse_section(m31, e31, GMAJ7, 43, [62, 67, 71, 74, 78], intensity=0.92)
schedule_pulse_section(s32, m32, DMAJ9, 42, [66, 69, 73, 74, 78, 76], intensity=0.95)
schedule_pulse_section(m32, e32, A6_9, 45, [64, 69, 73, 76, 73, 69], intensity=0.95, use_harp=True)
schedule_pulse_section(s33, m33, GMAJ7, 43, [62, 66, 71, 74, 71, 67], intensity=0.96)
schedule_pulse_section(m33, e33, EM9, 40, [64, 67, 71, 74, 76, 71], intensity=0.96)
schedule_pulse_section(s34, m34, DMAJ9, 38, [66, 69, 74, 78, 76], intensity=0.94, use_harp=True)
schedule_pulse_section(m34, e34, BM9, 35, [62, 66, 69, 73, 74], intensity=0.92)

# Beat 3.5: 5-Stage Trace ascending wooden marimba steps
trace_span = e35 - s35
add_rhodes_chord(A6_9, s35, dur=max(1.0, trace_span - 0.15), vel=0.84, roll_sec=0.015, tine_amt=0.11)
add_bass(s35, 45, dur=max(0.8, trace_span - 0.55), vel=0.82)
trace_notes = [62, 64, 66, 69, 73]
add_marimba_line(
    [
        (s35 + 0.25 + k * ((trace_span - 0.90) / max(len(trace_notes) - 1, 1)), note, 0.72 + 0.04 * k, 0.72)
        for k, note in enumerate(trace_notes)
    ],
    instrument="marimba",
)

# === Movement IV (Beats 4.1 - 4.4): One-Click Auto-Remediation ===
s41, _, e41 = beat_span("4.1")
s42, m42, e42 = beat_span("4.2")
s43, m43, e43 = beat_span("4.3")
s44, _, e44 = beat_span("4.4")

# Beat 4.1: Charcoal plate — solitary deep warm Bm9 statement
charcoal_span = e41 - s41
add_rhodes_chord(BM9, s41 + 0.02, dur=charcoal_span + 0.05, vel=0.86, roll_sec=0.024, tine_amt=0.09)
add_bass(s41 + 0.02, 35, dur=max(0.8, charcoal_span - 0.15), vel=0.90)
add_marimba_line(
    [(s41 + 0.375 * charcoal_span, 74, 0.68, 1.35), (s41 + 0.675 * charcoal_span, 73, 0.66, 1.25)],
    instrument="harp",
)

# Beats 4.2 - 4.3
schedule_pulse_section(s42, m42, GMAJ7, 43, [62, 66, 69, 71, 74], intensity=0.96)
schedule_pulse_section(m42, e42, A6_9, 45, [64, 69, 73, 76, 78], intensity=1.00)
schedule_pulse_section(s43, m43, DMAJ9, 38, [66, 69, 74, 78, 81, 78], intensity=1.04)
schedule_pulse_section(m43, e43, BM9, 35, [62, 66, 73, 74, 78, 74], intensity=1.02)

# Beat 4.4: Pre-resolution lift into autoHealResolve luminous Dmaj9 bloom
pre_res = max(0.35, t_resolve - s44)
add_rhodes_chord(GMAJ7, s44, dur=pre_res + 0.12, vel=0.78, roll_sec=0.012, tine_amt=0.10)
add_bass(s44, 43, dur=pre_res, vel=0.80)

res_dur = max(1.5, (e44 - t_resolve) - 0.10)
add_rhodes_chord([50, 57, 64, 66, 73, 78], t_resolve, dur=res_dur, vel=0.92, roll_sec=0.020, tine_amt=0.13)
add_bass(t_resolve, 38, dur=min(2.60, res_dur * 0.82), vel=0.90)
add_marimba_line(
    [
        (t_resolve + 0.00, 62, 0.80, 0.85),
        (t_resolve + 0.06, 66, 0.82, 0.85),
        (t_resolve + 0.12, 69, 0.84, 0.90),
        (t_resolve + 0.18, 73, 0.86, 1.00),
        (t_resolve + 0.25, 76, 0.88, 1.15),
        (t_resolve + 0.33, 78, 0.90, 1.45),
        (t_resolve + 0.95, 74, 0.72, 1.40),
        (t_resolve + 1.65, 73, 0.68, 1.40),
        (t_resolve + 2.35, 69, 0.66, 1.30),
    ],
    instrument="harp",
)
add_marimba_line(
    [(t_resolve + 0.70, 69, 0.72, 0.8), (t_resolve + 1.30, 74, 0.74, 0.8), (t_resolve + 2.00, 78, 0.72, 0.8)],
    instrument="marimba",
)

# === Movement V (Beats 5.1 - 5.6): Cohort Scale, Honest Proof & Quiet Authority ===
s51, m51, e51 = beat_span("5.1")
s52, m52, e52 = beat_span("5.2")
s53, m53, e53 = beat_span("5.3")
s54, m54, e54 = beat_span("5.4")
s55, m55, _ = beat_span("5.5")
s56, _, e56 = beat_span("5.6")
t_resolve_end = float(beats_by_id["5.6"].get("resolveAt", e56 - 1.25))
t_solo_rhodes = s56 - 0.50  # 85.5s: strict solo warm felt Rhodes handoff

schedule_pulse_section(s51, m51, DMAJ9, 38, [66, 69, 73, 74, 78], intensity=1.02)
schedule_pulse_section(m51, e51, A6_9, 49, [64, 69, 73, 76, 78], intensity=1.02)
schedule_pulse_section(s52, m52, BM9, 35, [62, 66, 69, 74, 78], intensity=1.04)
schedule_pulse_section(m52, e52, GMAJ7, 43, [62, 67, 71, 74, 78], intensity=1.04)
schedule_pulse_section(s53, m53, EM9, 40, [64, 67, 71, 74, 76, 78], intensity=1.08)
schedule_pulse_section(m53, e53, A6_9, 45, [64, 69, 73, 76, 81, 78], intensity=1.10)
schedule_pulse_section(s54, m54, DMAJ9, 38, [66, 73, 74, 78, 81], intensity=1.06, use_harp=True)
schedule_pulse_section(m54, e54, GMAJ7, 43, [62, 66, 71, 74, 78], intensity=1.00)

# Beat 5.5 (up to t_solo_rhodes = 85.5s): Ensemble taper; ALL marimba/harp/bass finish before 85.5s
m55_taper = m55 - 0.15  # 83.45s
add_rhodes_chord(A6_9, s55, dur=(m55_taper - s55), vel=0.84, roll_sec=0.022, tine_amt=0.09)
add_bass(s55, 45, dur=min(1.80, (m55_taper - s55) * 0.82), vel=0.80)
add_marimba_line(
    [
        (s55 + 0.35, 73, 0.72, 1.4),
        (s55 + 0.80, 76, 0.70, 1.4),
        (s55 + 1.30, 78, 0.68, 1.4),
        (s55 + 1.80, 74, 0.64, min(1.3, m55_taper - (s55 + 1.80))),
    ],
    instrument="harp",
)

add_rhodes_chord(DMAJ9, m55_taper, dur=max(1.2, t_solo_rhodes - m55_taper), vel=0.76, roll_sec=0.025, tine_amt=0.08)
add_bass(m55_taper, 38, dur=max(0.5, t_solo_rhodes - m55_taper - 0.10), vel=0.74)

# Clamp final marimba notes so dry energy completes strictly before 85.5s (t_solo_rhodes)
taper_marimba = [
    (m55_taper + 0.35, 73, 0.62, 0.85),
    (m55_taper + 0.85, 69, 0.58, 0.70),
    (m55_taper + 1.30, 66, 0.52, 0.55),
]
add_marimba_line(
    [
        (t_note, note, vel, min(d_note, max(0.20, t_solo_rhodes - t_note - 0.05)))
        for t_note, note, vel, d_note in taper_marimba
        if t_note + 0.25 < t_solo_rhodes
    ],
    instrument="marimba",
)

# 85.5s -> 90.0s (Beat 5.6): SOLO warm felt Rhodes decaying naturally to clean silence before 89.9s
solo_start = t_solo_rhodes + 0.15  # 85.65s
add_rhodes_chord([50, 57, 64, 66, 73], solo_start, dur=(e56 - solo_start) - 0.80, vel=0.78, roll_sec=0.032, tine_amt=0.07)
place(music_dry, music_send, felt_rhodes(78, dur=2.75, vel=0.66, pan=0.14, tine_amt=0.08), s56 + 0.45, send_level=0.34)
place(music_dry, music_send, felt_rhodes(76, dur=2.30, vel=0.60, pan=0.10, tine_amt=0.07), s56 + 1.10, send_level=0.34)
place(music_dry, music_send, felt_rhodes(74, dur=2.05, vel=0.58, pan=0.04, tine_amt=0.06), t_resolve_end - 1.00, send_level=0.36)

# === Synchronized Tactile Foley from timeline.json["foley"] ===
place(foley_dry, foley_send, foley_pen_scratch(0.62), t_pen, gain=0.92, send_level=0.15)

hero_turns = {round(float(beats_by_id[bid]["start"]), 2) for bid in ("1.3", "4.1", "5.5")}
for t_turn in fx.get("paperTurns", []):
    g = 0.85 if round(float(t_turn), 2) in hero_turns else 0.52
    place(foley_dry, foley_send, foley_parchment_lift(0.36, gain=g), float(t_turn), gain=1.0, send_level=0.14)

for idx, t_click in enumerate(fx.get("clicks", [])):
    pan = -0.10 + 0.22 * (idx % 2)
    place(foley_dry, foley_send, foley_muted_click(pan=pan), float(t_click), gain=0.88, send_level=0.12)

place(foley_dry, foley_send, foley_felt_thud(), t_hit, gain=1.08, send_level=0.20)


# ----------------------------------------------------------------- Shared Chamber Bus, Breaths & Mastering
music_wet = convolve_chamber(music_send)
foley_wet = convolve_chamber(foley_send)

music_bus = music_dry + 0.58 * music_wet
foley_bus = foley_dry + 0.40 * foley_wet

# Apply explicit -12 dB breath envelopes (smoothed cosine transitions, no clicks)
tt = t_arr(N)
breath_env = np.ones(N, dtype=np.float64)


def apply_breath_duck(
    env: np.ndarray,
    t0: float,
    t1: float,
    dip_gain: float = 0.251,
    ramp_in: float = 0.065,
    ramp_out: float = 0.035,
) -> None:
    i0 = int(round((t0 - ramp_in * 0.5) * SR))
    i1 = int(round((t0 + ramp_in * 0.5) * SR))
    i2 = int(round((t1 - ramp_out * 0.5) * SR))
    i3 = int(round((t1 + ramp_out * 0.5) * SR))
    if i1 > i0:
        u = np.linspace(0.0, np.pi, i1 - max(i0, 0), endpoint=False)
        env[max(i0, 0) : i1] = np.minimum(env[max(i0, 0) : i1], 1.0 - (1.0 - dip_gain) * 0.5 * (1.0 - np.cos(u)))
    env[max(i1, 0) : min(i2, N)] = np.minimum(env[max(i1, 0) : min(i2, N)], dip_gain)
    if i3 > i2:
        u = np.linspace(0.0, np.pi, min(i3, N) - max(i2, 0), endpoint=False)
        env[max(i2, 0) : min(i3, N)] = np.minimum(
            env[max(i2, 0) : min(i3, N)],
            dip_gain + (1.0 - dip_gain) * 0.5 * (1.0 - np.cos(u)),
        )


apply_breath_duck(breath_env, rb0, rb1, dip_gain=0.251, ramp_in=0.07, ramp_out=0.045)
apply_breath_duck(breath_env, hb0, hb1, dip_gain=0.251, ramp_in=0.07, ramp_out=0.030)

mix = music_bus * breath_env[:, None] + foley_bus
mix = hp(mix, 26.0, order=2)

# Gentle transparent RMS bus glue (ratio 1.65:1, soft 5 dB knee) preserving dynamic range
rms_alpha = float(np.exp(-1.0 / (0.045 * SR)))
power_lpf = signal.lfilter([1.0 - rms_alpha], [1.0, -rms_alpha], np.mean(mix**2, axis=1))
env_rms = np.sqrt(np.maximum(power_lpf, 1e-12))
env_db = 20.0 * np.log10(env_rms)

thresh_db = -17.5
ratio = 1.65
knee_db = 5.0
over_db = env_db - thresh_db
gain_db = np.zeros_like(env_db)

in_knee = np.abs(over_db) <= (knee_db / 2.0)
above_knee = over_db > (knee_db / 2.0)
gain_db[in_knee] = (1.0 / ratio - 1.0) * ((over_db[in_knee] + knee_db / 2.0) ** 2) / (2.0 * knee_db)
gain_db[above_knee] = (1.0 / ratio - 1.0) * over_db[above_knee]

rel_alpha = float(np.exp(-1.0 / (0.240 * SR)))
smooth_gain_db = signal.lfilter([1.0 - rel_alpha], [1.0, -rel_alpha], gain_db)
mix *= (10.0 ** (smooth_gain_db / 20.0))[:, None]

# Gentle gain trim + transparent lookahead peak ceiling (target ~ -15 LUFS & WAV ceiling <= -2.7 dBFS so AAC true peak <= -1.0 dBTP)
mix *= 1.44
lookahead_n = int(0.008 * SR)
peak_env = ndimage.maximum_filter1d(np.max(np.abs(mix), axis=1), size=lookahead_n)
smooth_peak = lp(peak_env, 160.0, order=1)
ceiling = 0.725
lim_gain = np.minimum(1.0, ceiling / np.maximum(smooth_peak, 1e-9))
mix *= lim_gain[:, None]

# Subtle tape warmth without flattening dynamics; ensure WAV peak in [0.70, 0.75] for >= 1.2 dB AAC headroom
mix = np.tanh(mix * 1.03) / np.tanh(1.03)
peak_now = float(np.abs(mix).max())
if peak_now > 0.745:
    mix *= 0.725 / peak_now
elif peak_now < 0.705:
    mix *= 0.720 / peak_now

# Clean 35ms fade-in and natural acoustic decay fade over 89.20s..89.88s so final 100ms is silent
fade_in = np.clip(tt / 0.035, 0.0, 1.0)
fade_out = np.where(tt < 89.20, 1.0, np.clip((89.88 - tt) / 0.68, 0.0, 1.0) ** 1.65)
mix *= (fade_in * fade_out)[:, None]


# ----------------------------------------------------------------- Export 24-bit Stereo WAV
out_dir = ROOT / "public" / "audio"
out_dir.mkdir(parents=True, exist_ok=True)
wav_file = out_dir / "soundtrack.wav"

pcm = (np.clip(mix, -1.0, 1.0) * (2**23 - 1)).astype(np.int32)
raw = np.zeros((N, 2, 3), dtype=np.uint8)
for byte_idx in range(3):
    raw[:, :, byte_idx] = (pcm >> (8 * byte_idx)) & 0xFF

with wave.open(str(wav_file), "wb") as w:
    w.setnchannels(2)
    w.setsampwidth(3)
    w.setframerate(SR)
    w.writeframes(raw.tobytes())

overall_rms_db = 20.0 * np.log10(max(float(np.sqrt(np.mean(mix**2))), 1e-12))
print(f"wrote {wav_file} ({DUR:.1f}s, {N} frames, peak={np.abs(mix).max():.4f}, rms={overall_rms_db:.2f} dBFS)")
