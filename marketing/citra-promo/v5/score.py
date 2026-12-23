"""Original 120 BPM instrumental and synced foley. No recorded samples."""

from math import pi, tau
from pathlib import Path

import numpy as np
from scipy.io import wavfile
from scipy.signal import butter, fftconvolve, sosfilt

RATE = 48000
OUT = Path(__file__).resolve().parents[1] / "out/v5"
rng = np.random.default_rng(473)
music = np.zeros((90 * RATE, 2))
dry = np.zeros_like(music)


def seconds(length):
    return np.arange(round(length * RATE)) / RATE


def noise(t, low, high):
    filt = butter(2, (low, high), fs=RATE, btype="bandpass", output="sos")
    return sosfilt(filt, rng.normal(size=len(t)))


def mix(at, y, gain, pan=0, bus=music):
    i = round(at * RATE)
    part = bus[i : i + len(y)]
    part += gain * y[: len(part), None] * np.sqrt([1 - pan, 1 + pan])


def note(at, pitch, length, vel=1, pan=0, voice="keys"):
    f = 440 * 2 ** ((pitch - 69) / 12)
    t = seconds(length)
    phase = tau * f * t
    if voice == "keys":
        # Hammer transient, bell partials and two slightly detuned strings.
        y = 0.55 * np.sin(phase) + 0.45 * np.sin(phase * 1.0018)
        y += 0.38 * np.sin(phase * 2.002) * np.exp(-3 * t) + 0.17 * np.sin(phase * 3.008) * np.exp(
            -6 * t
        )
        y += 0.17 * np.sin(phase * 5.04) * np.exp(-22 * t) + 0.22 * noise(t, 500, 3300) * np.exp(
            -80 * t
        )
        y *= np.exp(-2.5 * t) * (1 - np.exp(-220 * t))
    elif voice == "pad":
        y = np.sin(phase) + 0.5 * np.sin(0.997 * phase) + 0.37 * np.sin(phase * 2.002)
        y *= (
            (1 - np.exp(-4 * t))
            * np.minimum(1, (length - t) / 0.85)
            * (0.83 - 0.17 * np.cos(t * 4 * pi))
        )
    elif voice == "pulse":
        y = np.sin(phase + 1.75 * np.sin(phase * 2) * np.exp(-23 * t)) + 0.25 * np.sin(phase * 2)
        y *= (1 - np.exp(-380 * t)) * np.exp(-11 * t)
    else:
        y = np.tanh(1.4 * np.sin(phase) + 0.36 * np.sin(phase * 2) + 0.19 * np.sin(phase * 3))
        y *= (1 - np.exp(-18 * t)) * np.minimum(1, (length - t) / 0.14) * np.exp(-0.72 * t)
    y *= np.minimum(1, (length - t) / 0.035)
    mix(at, y, vel, pan, dry if voice == "bass" else music)


def drums(at, vol, fill):
    t = seconds(0.41)
    kick = np.sin(tau * (51 * t + 2.28 * (1 - np.exp(-50 * t)))) * np.exp(-9 * t)
    kick += 0.26 * noise(t, 1000, 4400) * np.exp(-130 * t)
    for b in [0, 0.75, 1, 1.75] if fill else [0, 1]:
        mix(at + b, kick, vol * (0.68 if b % 1 else 1), bus=dry)
    for b in [0.5, 1.5]:
        t = seconds(0.20)
        snap = 0.38 * np.sin(tau * 190 * t) * np.exp(-40 * t) + noise(t, 920, 8500) * np.exp(
            -28 * t
        )
        mix(at + b, snap, vol * 0.55, 0.13)
        mix(at + b + 0.014, snap, vol * 0.27, -0.40)
    for i in range(8):
        t = seconds(0.106)
        y = noise(t, 7000, 15500) * np.exp(-(43 if i % 2 else 87) * t) * np.minimum(1, t * 430)
        mix(
            at + 0.25 * i + 0.012 * (i % 2),
            y,
            vol * (0.15 if i % 2 else 0.06),
            0.52 * (-1) ** i,
            dry,
        )


# Open voicings in D major. Sparse bridge for the DOI, then resolve on D6/9.
chords = {
    "D": (38, [54, 57, 61, 64, 69]),
    "G": (31, [50, 57, 59, 62, 66]),
    "B": (35, [54, 57, 61, 62, 66]),
    "A": (33, [52, 57, 59, 61, 64]),
    "E": (40, [52, 55, 59, 62, 66]),
    "F": (30, [52, 57, 61, 66, 69]),
    "Z": (38, [50, 57, 59, 64, 66]),
}
bars = "DGDB GAEB GDFB GEAD FGDA BEGF BGAD GFBE GADB FAEB GAZ".replace(" ", "")
for i, symbol in enumerate(bars):
    at = i * 2
    root, chord = chords[symbol]
    bridge = 40 <= at < 44 or 68 <= at < 72
    drop = 16 <= at < 30 or 34 <= at < 40 or 48 <= at < 60 or 62 <= at < 68 or 76 <= at < 84
    for j, pitch in enumerate(chord):
        note(
            at + 0.012 * j,
            pitch,
            5 if at == 84 else 2.82,
            0.045 if drop else 0.055,
            (j - 2) * 0.36,
            "pad",
        )
        if j < 4:
            note(at + 0.029 * j, pitch, 2, 0.105, (j - 2) * 0.25)
    if at >= 4 and not bridge and at < 84:
        drums(at, 0.58 if drop else 0.38, i % 4 in (0, 3) and drop)
    note(at, root, 1.88 if not drop else 0.71, 0.29 if drop else 0.22, voice="bass")
    if drop:
        note(at + 0.75, root + 12, 0.25, 0.18, voice="bass")
        note(at + 1, root, 0.91, 0.29, voice="bass")
    if 4 <= at < 84 and not bridge:
        for j, k in enumerate([0, 2, 1, 3, 2, 4, 1, 2]):
            if not drop and j % 2 == 0:
                continue
            note(
                at + j * 0.25,
                chord[k] + 12,
                0.48,
                0.084 if drop else 0.057,
                0.52 * (-1) ** j,
                "pulse",
            )

# Answering phrases, with space around the two example findings.
for at, melody in [
    (0, [74, 81, 78, 76]),
    (2, [71, 74, 69]),
    (6, [66, 69, 73]),
    (10, [71, 74, 78, 76]),
    (14, [73, 74, 78]),
    (16, [81, 78, 74, 71]),
    (20, [69, 73, 76, 81]),
    (24, [74, 78, 81]),
    (28, [76, 73, 71]),
    (32, [69, 73, 78]),
    (34, [78, 81, 83, 81]),
    (38, [76, 73, 69]),
    (42, [71, 66]),
    (44, [69, 71, 74]),
    (48, [78, 74, 73, 71]),
    (52, [76, 73, 69]),
    (54, [74, 81, 78, 76]),
    (56, [71, 74, 78]),
    (60, [66, 69, 73, 74]),
    (64, [71, 74, 78, 81]),
    (68, [69, 66]),
    (72, [66, 69, 73]),
    (76, [71, 74, 78, 76]),
    (80, [74, 78, 81]),
    (82, [76, 73, 69]),
    (84, [74, 81, 78, 76]),
    (86, [69, 74]),
]:
    for j, pitch in enumerate(melody):
        note(
            at + [0, 0.375, 0.75, 1.5][j],
            pitch,
            2.7,
            0.157 + (0.035 if j == 0 else 0),
            0.16 * (-1) ** j,
        )

# Short paper sweeps, mouse clicks, scan pings and low punctuation.
for at in [4, 10, 16, 27, 30, 40, 44, 49, 56, 61, 68, 76, 84]:
    t = seconds(0.68)
    whoosh = noise(t, 290, 3500) * np.exp(-(((t - 0.32) / 0.134) ** 2))
    mix(at - 0.39, whoosh * (1 - t), 0.19, -0.66, dry)
    mix(at - 0.37, whoosh * t, 0.24, 0.66, dry)
for at in [5.93, 8.5, 29.55, 39.30, 62.79, 74.44]:
    t = seconds(0.10)
    click = (np.sin(tau * 1120 * t) + noise(t, 1700, 5600)) * np.exp(-165 * t)
    mix(at, click, 0.31, 0.16, dry)
    mix(at + 0.048, click, 0.13, 0.23, dry)
for k, at in enumerate([11.76, 12.6, 13.44, 23.28, 24.64, 33.52, 39.35, 51.45]):
    note(at, [78, 81, 83, 78, 74, 81, 85, 83][k], 0.65, 0.112, 0.26, "pulse")
for j, at in enumerate([77.28, 77.7, 78.12]):
    note(at, [76, 79, 83][j], 0.84, 0.116, (j - 1) * 0.3, "pulse")
for j in range(30):
    t = seconds(0.041)
    at = 68.95 + 0.114 * j + rng.uniform(-0.026, 0.026)
    mix(at, noise(t, 730, 3250) * np.exp(-190 * t), 0.087, rng.uniform(-0.28, 0.28), dry)
for at in [16, 22, 40, 41.9, 56, 68, 76, 84]:
    t = seconds(1.13)
    mix(at, np.sin(tau * (48 * t + 2 * (1 - np.exp(-27 * t)))) * np.exp(-4.3 * t), 0.36, bus=dry)

# Stereo early reflections and a short diffuse room, then fade to digital silence.
mixdown = dry + music
for ch in range(2):
    t = seconds(1.85)
    impulse = noise(t, 100, 6600) * np.exp(-3.65 * t) * (1 - np.exp(-40 * t))
    impulse *= 0.34 / np.linalg.norm(impulse)
    for offset, gain in [(0.034, 0.11), (0.184, 0.14), (0.375, 0.16), (0.75, 0.08)]:
        impulse[round((offset + 0.01 * ch) * RATE)] += gain
    mixdown[:, ch] += fftconvolve(music[:, 1 - ch], impulse)[: len(music)]
mixdown = np.tanh(mixdown * 1.34)
mixdown[-2 * RATE :] *= np.cos(np.linspace(0, pi / 2, 2 * RATE))[:, None] ** 2
mixdown[:480] *= np.linspace(0, 1, 480)[:, None]
OUT.mkdir(parents=True, exist_ok=True)
wavfile.write(OUT / "score.wav", RATE, (mixdown * 0.83).astype("float32"))
