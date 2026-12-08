#!/usr/bin/env python3
"""Automated Quality Oracle (Gates G0, G2, G3, TEASER_LOOP) and QA Contact Sheets for CITRA Film."""

from __future__ import annotations

import argparse
import json
import math
import re
import subprocess
import sys
from dataclasses import asdict, dataclass
from fractions import Fraction
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

AnalysisWidth = 320
AnalysisHeight = 180

TileW = 480
TileH = 270
TeaserTileW = 640
TeaserTileH = 360

PosterW = 1920
PosterH = 1080

LEGACY_SEAM_SPECS: list[tuple[float, str]] = [
    (6.8, "6.8s · 1.2->1.3"),
    (8.6, "8.6s · M1->M2"),
    (25.6, "25.6s · M2->M3"),
    (48.0, "48.0s · M3->M4"),
    (63.5, "63.5s · M4->M5"),
    (73.0, "73.0s · 5.2->5.3"),
    (86.0, "86.0s · 5.5->5.6"),
]


def extract_timeline_segments(timeline_data: dict[str, Any]) -> tuple[str, list[dict[str, Any]]]:
    """Return ('shot', shots) for v4 timelines or ('beat', beats) for legacy v3 timelines."""
    if "shots" in timeline_data and isinstance(timeline_data["shots"], list) and timeline_data["shots"]:
        return "shot", timeline_data["shots"]
    if "beats" in timeline_data and isinstance(timeline_data["beats"], list) and timeline_data["beats"]:
        return "beat", timeline_data["beats"]
    raise ValueError("Timeline JSON must contain a non-empty 'shots' or 'beats' list")


def derive_shot_seams(shots: list[dict[str, Any]]) -> list[tuple[float, str]]:
    """Derive internal shot boundary seams (prev->next) from v4 shots."""
    seams: list[tuple[float, str]] = []
    for prev_shot, next_shot in zip(shots[:-1], shots[1:]):
        boundary = float(next_shot["start"])
        seams.append((boundary, f"{boundary:.2f}s · S{prev_shot['id']}->S{next_shot['id']}"))
    return seams


def resolve_seams(seams_arg: str | None, timeline_data: dict[str, Any]) -> list[tuple[float, str]]:
    """Resolve seam inspection list from --seams override or timeline defaults."""
    if seams_arg:
        candidate_path = Path(seams_arg)
        if candidate_path.exists():
            data = json.loads(candidate_path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                unit_kind, segments = extract_timeline_segments(data)
                if unit_kind == "shot":
                    return derive_shot_seams(segments)
                return [
                    (float(nxt["start"]), f"{float(nxt['start']):.2f}s · {prv['id']}->{nxt['id']}")
                    for prv, nxt in zip(segments[:-1], segments[1:])
                ]
            if isinstance(data, list):
                parsed: list[tuple[float, str]] = []
                for item in data:
                    if isinstance(item, (int, float)):
                        t = float(item)
                        parsed.append((t, f"{t:.2f}s"))
                    elif isinstance(item, (list, tuple)) and len(item) >= 2:
                        parsed.append((float(item[0]), str(item[1])))
                    elif isinstance(item, dict) and ("t" in item or "time" in item):
                        t = float(item.get("t", item.get("time")))
                        parsed.append((t, str(item.get("label", f"{t:.2f}s"))))
                return parsed
            raise ValueError(f"Unsupported --seams JSON payload in {candidate_path}")

        parsed_csv: list[tuple[float, str]] = []
        for token in seams_arg.split(","):
            tok = token.strip()
            if not tok:
                continue
            t = float(tok)
            parsed_csv.append((t, f"{t:.2f}s"))
        if not parsed_csv:
            raise ValueError(f"Could not parse any seam timestamps from --seams={seams_arg!r}")
        return parsed_csv

    unit_kind, segments = extract_timeline_segments(timeline_data)
    if unit_kind == "shot":
        return derive_shot_seams(segments)
    return list(LEGACY_SEAM_SPECS)


@dataclass
class RunSegment:
    """Contiguous frame or transition run for blank/freeze diagnostics."""

    start_idx: int
    end_idx: int
    length: int
    start_sec: float
    end_sec: float
    duration_sec: float


def load_font(size: int, mono: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """Load a crisp system font on macOS/Linux with graceful default fallback."""
    candidates = (
        [
            "/System/Library/Fonts/SFNSMono.ttf",
            "/System/Library/Fonts/Menlo.ttc",
            "/System/Library/Fonts/Supplemental/Courier New.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
        ]
        if mono
        else [
            "/System/Library/Fonts/SFNS.ttf",
            "/System/Library/Fonts/Supplemental/Arial.ttf",
            "/System/Library/Fonts/Helvetica.ttc",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        ]
    )
    for font_path in candidates:
        if Path(font_path).exists():
            try:
                return ImageFont.truetype(font_path, size)
            except OSError:
                continue
    return ImageFont.load_default()


def run_cmd(cmd: list[str], capture_binary: bool = False) -> subprocess.CompletedProcess[Any]:
    """Execute a subprocess and raise a descriptive error on failure."""
    proc = subprocess.run(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=not capture_binary,
        check=False,
    )
    if proc.returncode != 0:
        err = proc.stderr.decode("utf-8", errors="replace") if capture_binary else proc.stderr
        raise RuntimeError(f"Command failed ({proc.returncode}): {' '.join(cmd)}\n{err.strip()}")
    return proc


def parse_fps(rate_str: str | None) -> float:
    """Parse ffprobe rational frame rate string (e.g. '30/1' or '120000/1001')."""
    if not rate_str or rate_str == "0/0":
        return 0.0
    try:
        return float(Fraction(rate_str))
    except (ValueError, ZeroDivisionError):
        return 0.0


def probe_media(media_path: Path) -> dict[str, Any]:
    """Run ffprobe on a media file and extract video/audio stream metadata."""
    proc = run_cmd(
        [
            "ffprobe",
            "-v",
            "error",
            "-print_format",
            "json",
            "-show_format",
            "-show_streams",
            str(media_path),
        ]
    )
    info = json.loads(proc.stdout)
    streams = info.get("streams", [])
    fmt = info.get("format", {})
    video_streams = [s for s in streams if s.get("codec_type") == "video"]
    audio_streams = [s for s in streams if s.get("codec_type") == "audio"]
    v = video_streams[0] if video_streams else {}
    a = audio_streams[0] if audio_streams else {}

    duration_raw = fmt.get("duration") or v.get("duration") or "0"
    duration_sec = float(duration_raw)
    audio_dur_raw = a.get("duration") if a else None
    audio_duration_sec = round(float(audio_dur_raw), 4) if audio_dur_raw is not None else None
    fps = parse_fps(v.get("avg_frame_rate")) or parse_fps(v.get("r_frame_rate"))
    nb_frames_raw = v.get("nb_frames")
    nb_frames = int(nb_frames_raw) if nb_frames_raw and str(nb_frames_raw).isdigit() else None

    return {
        "has_video": bool(video_streams),
        "has_audio": bool(audio_streams),
        "width": int(v.get("width", 0)) if v else 0,
        "height": int(v.get("height", 0)) if v else 0,
        "fps": round(fps, 4),
        "duration_sec": round(duration_sec, 4),
        "audio_duration_sec": audio_duration_sec,
        "nb_frames": nb_frames,
        "video_codec": v.get("codec_name"),
        "audio_codec": a.get("codec_name"),
    }


def _parse_ebur_num(token: str) -> float | None:
    """Convert an ebur128 numeric token (including -inf) into a finite float or None."""
    val = float(token)
    return round(val, 2) if math.isfinite(val) else None


def measure_loudness(video_path: Path) -> tuple[float | None, float | None]:
    """Run ffmpeg ebur128=peak=true and parse Summary integrated LUFS and true peak dBFS."""
    proc = run_cmd(
        [
            "ffmpeg",
            "-hide_banner",
            "-nostats",
            "-i",
            str(video_path),
            "-filter_complex",
            "ebur128=peak=true",
            "-f",
            "null",
            "-",
        ]
    )
    stderr_text = proc.stderr
    summary_idx = stderr_text.rfind("Summary:")
    summary_block = stderr_text[summary_idx:] if summary_idx != -1 else stderr_text

    lufs_match = re.search(r"I:\s*(-?inf|[-+]?\d+(?:\.\d+)?)\s*LUFS", summary_block, re.IGNORECASE)
    peak_match = re.search(r"Peak:\s*(-?inf|[-+]?\d+(?:\.\d+)?)\s*dB(?:FS|TP)", summary_block, re.IGNORECASE)
    if not lufs_match or not peak_match:
        raise RuntimeError(f"Could not parse ebur128 summary from ffmpeg stderr:\n{summary_block}")
    return _parse_ebur_num(lufs_match.group(1)), _parse_ebur_num(peak_match.group(1))


def decode_gray_frames(video_path: Path, width: int = AnalysisWidth, height: int = AnalysisHeight) -> np.ndarray:
    """Decode all video frames as float32 grayscale array of shape (N, height, width)."""
    proc = run_cmd(
        [
            "ffmpeg",
            "-v",
            "error",
            "-i",
            str(video_path),
            "-vf",
            f"scale={width}:{height}:flags=bilinear",
            "-pix_fmt",
            "gray",
            "-f",
            "rawvideo",
            "pipe:1",
        ],
        capture_binary=True,
    )
    frame_bytes = width * height
    raw = proc.stdout
    n_frames = len(raw) // frame_bytes
    if n_frames == 0 or len(raw) % frame_bytes != 0:
        raise RuntimeError(
            f"Unexpected raw grayscale byte count {len(raw)} for {width}x{height} in {video_path}"
        )
    return np.frombuffer(raw, dtype=np.uint8).reshape((n_frames, height, width)).astype(np.float32)


def extract_rgb_frames_by_index(
    video_path: Path,
    target_indices: set[int],
    width: int,
    height: int,
) -> dict[int, Image.Image]:
    """Stream video once through ffmpeg and capture exact frame indices as RGB PIL Images."""
    if not target_indices:
        return {}
    max_idx = max(target_indices)
    frame_bytes = width * height * 3
    proc = subprocess.Popen(
        [
            "ffmpeg",
            "-v",
            "error",
            "-i",
            str(video_path),
            "-vf",
            f"scale={width}:{height}:flags=lanczos",
            "-pix_fmt",
            "rgb24",
            "-f",
            "rawvideo",
            "pipe:1",
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    assert proc.stdout is not None and proc.stderr is not None
    captured: dict[int, Image.Image] = {}
    idx = 0
    try:
        while idx <= max_idx:
            buf = proc.stdout.read(frame_bytes)
            if not buf or len(buf) < frame_bytes:
                break
            if idx in target_indices:
                captured[idx] = Image.frombytes("RGB", (width, height), buf)
            idx += 1
    finally:
        proc.stdout.close()
        if proc.poll() is None:
            proc.terminate()
        stderr_out = proc.stderr.read().decode("utf-8", errors="replace")
        proc.stderr.close()
        ret = proc.wait()
        if len(captured) < len(target_indices) and ret not in (0, -15):
            raise RuntimeError(f"Failed extracting RGB frames from {video_path}: {stderr_out.strip()}")
    return captured


def find_boolean_runs(mask: np.ndarray, fps: float) -> list[RunSegment]:
    """Find contiguous True runs in a 1D boolean mask sorted descending by length."""
    runs: list[RunSegment] = []
    n = int(mask.shape[0])
    i = 0
    while i < n:
        if not mask[i]:
            i += 1
            continue
        start = i
        while i < n and mask[i]:
            i += 1
        end = i - 1
        length = end - start + 1
        runs.append(
            RunSegment(
                start_idx=start,
                end_idx=end,
                length=length,
                start_sec=round(start / fps, 4),
                end_sec=round((end + 1) / fps, 4),
                duration_sec=round(length / fps, 4),
            )
        )
    runs.sort(key=lambda r: (-r.length, r.start_idx))
    return runs


def evaluate_g0(video_meta: dict[str, Any], video_path: Path) -> dict[str, Any]:
    """Gate G0: verify stream presence, 90s duration tolerance, audio sync, and EBU R128 loudness."""
    streams_ok = bool(video_meta["has_video"] and video_meta["has_audio"])
    duration_sec = video_meta["duration_sec"]
    audio_duration_sec = video_meta.get("audio_duration_sec")
    fps = float(video_meta.get("fps") or 0.0)

    duration_ok = 89.9 <= duration_sec <= 90.1
    check_audio_dur = fps >= 60.0
    audio_duration_ok: bool | None = (
        (audio_duration_sec is not None and abs(audio_duration_sec - duration_sec) <= 0.5)
        if check_audio_dur
        else None
    )

    if video_meta["has_audio"]:
        integrated_lufs, true_peak_dbtp = measure_loudness(video_path)
    else:
        integrated_lufs, true_peak_dbtp = None, None

    lufs_ok = integrated_lufs is not None and (-16.5 <= integrated_lufs <= -12.5)
    true_peak_ok = true_peak_dbtp is not None and (true_peak_dbtp <= -1.0)
    audio_dur_gate = True if audio_duration_ok is None else audio_duration_ok

    return {
        "pass": bool(streams_ok and duration_ok and audio_dur_gate and lufs_ok and true_peak_ok),
        "has_video": video_meta["has_video"],
        "has_audio": video_meta["has_audio"],
        "streams_ok": streams_ok,
        "duration_sec": duration_sec,
        "duration_ok": duration_ok,
        "audio_duration_sec": audio_duration_sec,
        "audio_duration_checked": check_audio_dur,
        "audio_duration_ok": audio_duration_ok,
        "integrated_lufs": integrated_lufs,
        "lufs_ok": lufs_ok,
        "true_peak_dbtp": true_peak_dbtp,
        "true_peak_ok": true_peak_ok,
    }


def evaluate_g2(frames: np.ndarray, fps: float, resolve_at_sec: float) -> tuple[dict[str, Any], np.ndarray, float]:
    """Gate G2: verify no blank stretches (all frames) and no unintended freezes (30Hz stride)."""
    luma_std = frames.std(axis=(1, 2))
    blank_runs = find_boolean_runs(luma_std < 1.5, fps=fps)
    max_blank = blank_runs[0] if blank_runs else None
    max_blank_frames = max_blank.length if max_blank else 0
    blank_ok = max_blank_frames <= 3

    stride = max(1, int(round(fps / 30.0)))
    sampled = frames[::stride]
    effective_fps = fps / stride
    luma_mad = np.abs(sampled[1:] - sampled[:-1]).mean(axis=(1, 2))

    cutoff_sec = resolve_at_sec - 0.1
    cutoff_transitions = max(0, min(len(luma_mad), int(math.floor(cutoff_sec * effective_fps))))
    freeze_runs = find_boolean_runs(luma_mad[:cutoff_transitions] < 0.08, fps=effective_fps)
    max_freeze = freeze_runs[0] if freeze_runs else None
    max_freeze_frames = max_freeze.length if max_freeze else 0
    freeze_limit_frames = int(round(2.0 * effective_fps))
    freeze_ok = max_freeze_frames <= freeze_limit_frames

    result = {
        "pass": bool(blank_ok and freeze_ok),
        "fps": fps,
        "temporal_stride": stride,
        "effective_fps": round(effective_fps, 4),
        "total_frames": int(frames.shape[0]),
        "pre_hold_cutoff_sec": round(cutoff_sec, 3),
        "max_blank_run_frames": max_blank_frames,
        "max_blank_run_sec": max_blank.duration_sec if max_blank else 0.0,
        "max_blank_range": asdict(max_blank) if max_blank else None,
        "blank_ok": blank_ok,
        "max_freeze_run_frames": max_freeze_frames,
        "max_freeze_run_sec": max_freeze.duration_sec if max_freeze else 0.0,
        "freeze_limit_frames": freeze_limit_frames,
        "freeze_limit_sec": 2.0,
        "freeze_ok": freeze_ok,
        "top_low_motion_runs": [asdict(r) for r in freeze_runs[:3]],
        "luma_std_min": round(float(luma_std.min()), 4),
        "luma_mad_median": round(float(np.median(luma_mad)), 4) if len(luma_mad) > 0 else 0.0,
    }
    return result, luma_mad, effective_fps


def evaluate_g3(luma_mad: np.ndarray, effective_fps: float, timeline_data: dict[str, Any]) -> dict[str, Any]:
    """Gate G3: verify intentional resolved end hold and final shot/beat duration <= 10% of film."""
    unit_kind, segments = extract_timeline_segments(timeline_data)
    min_hold_sec = 1.2 if unit_kind == "shot" else 0.6
    max_hold_sec = 1.4

    hold_transitions = 0
    for val in reversed(luma_mad):
        if float(val) < 0.15:
            hold_transitions += 1
        else:
            break
    end_hold_sec = round(hold_transitions / effective_fps, 4) if effective_fps > 0 and len(luma_mad) > 0 else 0.0
    end_hold_ok = min_hold_sec <= end_hold_sec <= max_hold_sec

    final_segment = segments[-1]
    final_duration = round(float(final_segment["end"]) - float(final_segment["start"]), 4)
    duration_limit = round(0.10 * float(timeline_data["durationSec"]), 4)
    final_ok = final_duration <= duration_limit

    return {
        "pass": bool(end_hold_ok and final_ok),
        "effective_fps": round(effective_fps, 4),
        "end_hold_frames": hold_transitions,
        "end_hold_sec": end_hold_sec,
        "end_hold_range_sec": [min_hold_sec, max_hold_sec],
        "end_hold_ok": end_hold_ok,
        "timeline_unit": unit_kind,
        "final_beat_id": final_segment["id"],
        "final_beat_duration_sec": final_duration,
        "final_beat_limit_sec": duration_limit,
        "final_beat_ok": final_ok,
        "resolve_at_sec": final_segment.get("resolveAt", 88.75),
    }


def evaluate_teaser_loop(teaser_path: Path, teaser_meta: dict[str, Any]) -> dict[str, Any]:
    """Gate TEASER_LOOP: verify 4s duration, seamless frame 0 vs last boundary, and serene center band."""
    duration_sec = teaser_meta["duration_sec"]
    has_video = bool(teaser_meta["has_video"])
    duration_ok = has_video and (3.9 <= duration_sec <= 4.1)

    if not has_video:
        return {
            "pass": False,
            "duration_sec": duration_sec,
            "duration_ok": duration_ok,
            "has_audio": teaser_meta["has_audio"],
            "total_frames": 0,
            "frame_0_vs_last_mad": None,
            "frame_0_vs_1_mad": None,
            "loop_boundary_mad_ok": False,
            "center_band_spatial_std_mean": None,
            "center_band_temporal_std_mean": None,
            "center_band_calm_ok": False,
        }

    frames = decode_gray_frames(teaser_path)
    frame_0_vs_last_mad = float(np.abs(frames[0] - frames[-1]).mean())
    frame_0_vs_1_mad = float(np.abs(frames[0] - frames[1]).mean()) if frames.shape[0] > 1 else 0.0
    loop_boundary_mad_ok = frame_0_vs_last_mad < 2.0

    y0 = int(round(0.36 * AnalysisHeight))
    y1 = int(round(0.62 * AnalysisHeight))
    x0 = int(round(0.30 * AnalysisWidth))
    x1 = int(round(0.70 * AnalysisWidth))
    center_band = frames[:, y0:y1, x0:x1]
    center_spatial_std = float(center_band.std(axis=(1, 2)).mean())
    center_temporal_std = float(center_band.std(axis=0).mean())
    center_band_calm_ok = center_spatial_std < 12.0

    return {
        "pass": bool(duration_ok and loop_boundary_mad_ok and center_band_calm_ok),
        "duration_sec": duration_sec,
        "duration_ok": duration_ok,
        "has_audio": teaser_meta["has_audio"],
        "total_frames": int(frames.shape[0]),
        "frame_0_vs_last_mad": round(frame_0_vs_last_mad, 4),
        "frame_0_vs_1_mad": round(frame_0_vs_1_mad, 4),
        "loop_boundary_mad_ok": loop_boundary_mad_ok,
        "center_band_spatial_std_mean": round(center_spatial_std, 4),
        "center_band_temporal_std_mean": round(center_temporal_std, 4),
        "center_band_calm_ok": center_band_calm_ok,
    }


def draw_badge(
    canvas: Image.Image,
    xy: tuple[int, int],
    text: str,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    bg_rgba: tuple[int, int, int, int] = (28, 26, 21, 218),
    fg_rgba: tuple[int, int, int, int] = (251, 250, 246, 255),
) -> None:
    """Draw a clean rounded dark badge with crisp text at top-left coordinates."""
    overlay = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    bbox = draw.textbbox((0, 0), text, font=font)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    pad_x, pad_y = 9, 5
    x0, y0 = xy
    x1, y1 = x0 + tw + pad_x * 2, y0 + th + pad_y * 2 + 2
    draw.rounded_rectangle((x0, y0, x1, y1), radius=6, fill=bg_rgba, outline=(255, 255, 255, 36), width=1)
    draw.text((x0 + pad_x - bbox[0], y0 + pad_y - bbox[1]), text, font=font, fill=fg_rgba)
    composited = Image.alpha_composite(canvas.convert("RGBA"), overlay)
    canvas.paste(composited.convert("RGB"))


def composite_play_pill_overlay(base_img: Image.Image, draw_clearance_ticks: bool = True) -> Image.Image:
    """Apply CitraFilm.tsx radial vignette and centered dark Play pill onto a 1920x1080 image."""
    img = base_img.convert("RGB")
    if img.size != (PosterW, PosterH):
        img = img.resize((PosterW, PosterH), Image.Resampling.LANCZOS)

    # Radial vignette matching: radial-gradient(75% 75% at 50% 55%, rgba(28,26,21,0) 45%, rgba(28,26,21,0.32) 100%)
    xs = (np.arange(PosterW, dtype=np.float32) + 0.5 - 0.50 * PosterW) / (0.75 * PosterW)
    ys = (np.arange(PosterH, dtype=np.float32) + 0.5 - 0.55 * PosterH) / (0.75 * PosterH)
    dist = np.sqrt(xs[None, :] ** 2 + ys[:, None] ** 2)
    vignette_alpha = np.clip((dist - 0.45) / (1.0 - 0.45), 0.0, 1.0) * 0.32

    arr = np.asarray(img, dtype=np.float32)
    vignette_rgb = np.array([28.0, 26.0, 21.0], dtype=np.float32)
    blended = arr * (1.0 - vignette_alpha[:, :, None]) + vignette_rgb[None, None, :] * vignette_alpha[:, :, None]
    out = Image.fromarray(np.clip(blended, 0, 255).astype(np.uint8), mode="RGB").convert("RGBA")

    # Supersampled 2x Play pill layer for crisp vector anti-aliasing
    scale = 2
    sans_font = load_font(31 * scale, mono=False)
    mono_font = load_font(19 * scale, mono=True)

    probe_draw = ImageDraw.Draw(Image.new("RGBA", (10, 10)))
    title_text = "Watch the film"
    sub_text = "1:30 · SOUND ON"
    tb1 = probe_draw.textbbox((0, 0), title_text, font=sans_font)
    tb2 = probe_draw.textbbox((0, 0), sub_text, font=mono_font)
    text_w = max(tb1[2] - tb1[0], tb2[2] - tb2[0])

    disc_d = 96 * scale
    pill_h = 124 * scale
    pad_l = 14 * scale
    gap = 26 * scale
    pad_r = 44 * scale
    pill_w = max(430 * scale, pad_l + disc_d + gap + text_w + pad_r)

    cx, cy = PosterW // 2, PosterH // 2
    shadow_pad = 40 * scale
    pill_canvas = Image.new("RGBA", (pill_w + shadow_pad * 2, pill_h + shadow_pad * 2), (0, 0, 0, 0))
    px0, py0 = shadow_pad, shadow_pad
    px1, py1 = px0 + pill_w, py0 + pill_h

    # Soft drop shadow matching shadow-[0_20px_50px_-12px_rgba(0,0,0,0.6)]
    shadow_layer = Image.new("RGBA", pill_canvas.size, (0, 0, 0, 0))
    sdraw = ImageDraw.Draw(shadow_layer)
    sdraw.rounded_rectangle(
        (px0, py0 + 16 * scale, px1, py1 + 16 * scale),
        radius=pill_h // 2,
        fill=(0, 0, 0, 115),
    )
    shadow_layer = shadow_layer.filter(ImageFilter.GaussianBlur(radius=18 * scale))
    pill_canvas = Image.alpha_composite(pill_canvas, shadow_layer)

    pdraw = ImageDraw.Draw(pill_canvas)
    # Dark pill fill rgba(28, 26, 21, 0.90) + ring-1 ring-white/10
    pdraw.rounded_rectangle(
        (px0, py0, px1, py1),
        radius=pill_h // 2,
        fill=(28, 26, 21, int(round(0.90 * 255))),
        outline=(255, 255, 255, 28),
        width=2,
    )

    # White circular Play disc (#FBFAF6)
    disc_x0 = px0 + pad_l
    disc_y0 = py0 + (pill_h - disc_d) // 2
    pdraw.ellipse((disc_x0, disc_y0, disc_x0 + disc_d, disc_y0 + disc_d), fill=(251, 250, 246, 255))

    # Crisp #1C1A15 play triangle shifted slightly right for optical centering
    tri_cx = disc_x0 + disc_d * 0.5 + 3 * scale
    tri_cy = disc_y0 + disc_d * 0.5
    tri_r = 19 * scale
    triangle = [
        (tri_cx - tri_r * 0.65, tri_cy - tri_r * 0.95),
        (tri_cx - tri_r * 0.65, tri_cy + tri_r * 0.95),
        (tri_cx + tri_r * 1.05, tri_cy),
    ]
    pdraw.polygon(triangle, fill=(28, 26, 21, 255))

    # Stacked text labels
    text_x = disc_x0 + disc_d + gap
    h1 = tb1[3] - tb1[1]
    h2 = tb2[3] - tb2[1]
    line_gap = 10 * scale
    block_top = py0 + (pill_h - (h1 + line_gap + h2)) // 2
    pdraw.text((text_x - tb1[0], block_top - tb1[1]), title_text, font=sans_font, fill=(251, 250, 246, 255))
    pdraw.text(
        (text_x - tb2[0], block_top + h1 + line_gap - tb2[1]),
        sub_text,
        font=mono_font,
        fill=(251, 250, 246, int(round(0.60 * 255))),
    )

    pill_down = pill_canvas.resize(
        (pill_canvas.width // scale, pill_canvas.height // scale),
        Image.Resampling.LANCZOS,
    )
    paste_x = cx - pill_down.width // 2
    paste_y = cy - pill_down.height // 2
    out.alpha_composite(pill_down, (paste_x, paste_y))

    if draw_clearance_ticks:
        tick_layer = Image.new("RGBA", out.size, (0, 0, 0, 0))
        tdraw = ImageDraw.Draw(tick_layer)
        tick_font = load_font(15, mono=True)
        for pct, label in ((0.35, "y=35%"), (0.63, "y=63%")):
            y = int(round(pct * PosterH))
            tdraw.line((0, y, 28, y), fill=(28, 26, 21, 130), width=2)
            tdraw.line((PosterW - 28, y, PosterW, y), fill=(28, 26, 21, 130), width=2)
            tdraw.text((34, y - 9), label, font=tick_font, fill=(28, 26, 21, 125))
        out = Image.alpha_composite(out, tick_layer)

    return out.convert("RGB")


def build_summary_tile(report: dict[str, Any], unit_kind: str = "shot") -> Image.Image:
    """Create a warm editorial telemetry card for the final tile of the contact sheet."""
    tile = Image.new("RGB", (TileW, TileH), (250, 248, 243))
    draw = ImageDraw.Draw(tile)
    draw.rectangle((14, 14, TileW - 15, TileH - 15), outline=(218, 212, 198), width=2)

    title_font = load_font(20, mono=False)
    mono_font = load_font(15, mono=True)

    g0 = report["gates"]["G0"]
    g2 = report["gates"]["G2"]
    g3 = report["gates"]["G3"]
    tl = report["gates"]["TEASER_LOOP"]
    overall_color = (46, 98, 74) if report["overall_pass"] else (184, 50, 39)

    header = "CITRA v4 · AUDIT TELEMETRY" if unit_kind == "shot" else "CITRA v3.2 · AUDIT TELEMETRY"
    draw.text((28, 26), header, font=title_font, fill=(28, 26, 21))
    draw.text(
        (28, 56),
        f"STATUS: {'ALL GATES PASS' if report['overall_pass'] else 'GATE FAILURE'}",
        font=mono_font,
        fill=overall_color,
    )
    lufs_str = f"{g0['integrated_lufs']:.1f}" if g0["integrated_lufs"] is not None else "N/A"
    peak_str = f"{g0['true_peak_dbtp']:.1f}" if g0["true_peak_dbtp"] is not None else "N/A"
    mad_str = f"{tl['frame_0_vs_last_mad']:.3f}" if tl["frame_0_vs_last_mad"] is not None else "N/A"
    std_str = f"{tl['center_band_spatial_std_mean']:.2f}" if tl["center_band_spatial_std_mean"] is not None else "N/A"
    final_label = f"S{g3['final_beat_id']}" if unit_kind == "shot" else str(g3["final_beat_id"])

    lines = [
        f"G0 {'PASS' if g0['pass'] else 'FAIL'}  {g0['duration_sec']:.2f}s  {lufs_str} LUFS  {peak_str} dBTP",
        f"G2 {'PASS' if g2['pass'] else 'FAIL'}  blank={g2['max_blank_run_frames']}f  freeze={g2['max_freeze_run_sec']:.2f}s",
        f"G3 {'PASS' if g3['pass'] else 'FAIL'}  hold={g3['end_hold_sec']:.2f}s  {final_label}={g3['final_beat_duration_sec']:.1f}s",
        f"LOOP {'PASS' if tl['pass'] else 'FAIL'}  MAD={mad_str}  std={std_str}",
    ]
    y = 96
    for line in lines:
        draw.text((28, y), line, font=mono_font, fill=(56, 52, 44))
        y += 34
    return tile


def contact_sheet_sample_time(segment: dict[str, Any], unit_kind: str) -> float:
    """Return the representative sample time (s) for a shot (midpoint) or legacy beat (0.62)."""
    start = float(segment["start"])
    end = float(segment["end"])
    ratio = 0.5 if unit_kind == "shot" else 0.62
    return start + ratio * (end - start)


def generate_contact_sheet(
    captured_tiles: dict[int, Image.Image],
    segments: list[dict[str, Any]],
    unit_kind: str,
    fps: float,
    total_frames: int,
    report: dict[str, Any],
    out_path: Path,
) -> None:
    """Assemble contact sheet of all shots (4x5 = 18 shots + hold + telemetry) or legacy beats (4x6)."""
    cols = 4
    if unit_kind == "shot":
        rows = max(1, math.ceil((len(segments) + 2) / cols))
    else:
        rows = 6
    max_frame_slots = cols * rows - 1

    sheet = Image.new("RGB", (cols * TileW, rows * TileH), (28, 26, 21))
    badge_font = load_font(15, mono=True)

    items: list[tuple[int, str]] = []
    prefix = "Shot" if unit_kind == "shot" else "Beat"
    for seg in segments:
        t_sample = contact_sheet_sample_time(seg, unit_kind)
        idx = min(total_frames - 1, max(0, int(round(t_sample * fps))))
        items.append((idx, f"{prefix} {seg['id']} · {t_sample:.2f}s"))

    hold_t = 89.40
    hold_idx = min(total_frames - 1, max(0, int(round(hold_t * fps))))
    items.append((hold_idx, f"End Hold · {hold_t:.2f}s"))

    for slot, (idx, label) in enumerate(items[:max_frame_slots]):
        tile = captured_tiles[idx].copy()
        draw_badge(tile, (10, 10), label, font=badge_font)
        r, c = divmod(slot, cols)
        sheet.paste(tile, (c * TileW, r * TileH))

    summary_tile = build_summary_tile(report, unit_kind=unit_kind)
    sheet.paste(summary_tile, ((cols - 1) * TileW, (rows - 1) * TileH))
    sheet.save(out_path, format="JPEG", quality=92, optimize=True)


def generate_seam_strips(
    captured_tiles: dict[int, Image.Image],
    fps: float,
    total_frames: int,
    seams: list[tuple[float, str]],
    out_path: Path,
) -> None:
    """Assemble 4xN seam continuity verification strips across shot/beat boundaries."""
    if not seams:
        return
    cols, rows = 4, len(seams)
    sheet = Image.new("RGB", (cols * TileW, rows * TileH), (28, 26, 21))
    badge_font = load_font(14, mono=True)
    offsets = (-0.15, 0.0, 0.15, 0.30)

    for r, (seam_sec, seam_name) in enumerate(seams):
        for c, delta in enumerate(offsets):
            t_sample = seam_sec + delta
            idx = min(total_frames - 1, max(0, int(round(t_sample * fps))))
            tile = captured_tiles[idx].copy()
            sign = f"{delta:+.2f}s" if delta != 0.0 else "seam"
            draw_badge(tile, (10, 10), f"{seam_name} · {t_sample:.2f}s ({sign})", font=badge_font)
            sheet.paste(tile, (c * TileW, r * TileH))

    sheet.save(out_path, format="JPEG", quality=92, optimize=True)


def generate_sheet_1s(
    captured_tiles: dict[int, Image.Image],
    fps: float,
    total_frames: int,
    duration_sec: int,
    out_path: Path,
) -> None:
    """Assemble a 10x9 contact sheet with one frame per second (0s..89s), each tile >= 384x216."""
    cols, rows = 10, 9
    sheet = Image.new("RGB", (cols * TileW, rows * TileH), (28, 26, 21))
    badge_font = load_font(15, mono=True)

    count = min(cols * rows, max(0, duration_sec))
    for sec in range(count):
        idx = min(total_frames - 1, max(0, int(round(sec * fps))))
        tile = captured_tiles[idx].copy()
        draw_badge(tile, (10, 10), f"{sec:02d}s", font=badge_font)
        r, c = divmod(sec, cols)
        sheet.paste(tile, (c * TileW, r * TileH))

    sheet.save(out_path, format="JPEG", quality=90, optimize=True)


def generate_teaser_loop_strip(
    teaser_path: Path,
    total_frames: int,
    teaser_fps: float,
    loop_mad: float,
    out_path: Path,
) -> None:
    """Assemble 2x3 teaser loop strip (0, 1/4, 1/2, 3/4, last frame + frame 0 with Play pill)."""
    n = max(1, total_frames)
    fps_safe = teaser_fps if teaser_fps > 0 else 30.0
    sample_list = [0, n // 4, n // 2, (3 * n) // 4, n - 1]
    sample_frames = set(sample_list)
    tiles_640 = extract_rgb_frames_by_index(teaser_path, sample_frames, width=TeaserTileW, height=TeaserTileH)
    frame0_full = extract_rgb_frames_by_index(teaser_path, {0}, width=PosterW, height=PosterH)[0]
    frame0_with_pill = composite_play_pill_overlay(frame0_full, draw_clearance_ticks=False).resize(
        (TeaserTileW, TeaserTileH), Image.Resampling.LANCZOS
    )

    cols, rows = 3, 2
    sheet = Image.new("RGB", (cols * TeaserTileW, rows * TeaserTileH), (28, 26, 21))
    badge_font = load_font(13, mono=True)

    ordered = [
        (tiles_640[idx], f"Frame {idx} · {idx / fps_safe:.2f}s") for idx in sample_list
    ] + [
        (frame0_with_pill, f"f0 + Play Pill · Loop MAD (f0 vs f{n - 1}): {loop_mad:.3f}"),
    ]
    for slot, (tile, label) in enumerate(ordered):
        img = tile.copy()
        draw_badge(img, (12, 12), label, font=badge_font)
        r, c = divmod(slot, cols)
        sheet.paste(img, (c * TeaserTileW, r * TeaserTileH))

    sheet.save(out_path, format="JPEG", quality=92, optimize=True)


def parse_args() -> argparse.Namespace:
    """Parse CLI arguments."""
    default_timeline = Path(__file__).resolve().parent.parent / "src" / "v4" / "timeline.v4.json"
    parser = argparse.ArgumentParser(description="Automated CITRA film quality audit (G0-G3 + Teaser Loop)")
    parser.add_argument("--video", required=True, type=Path, help="Rendered video MP4 path")
    parser.add_argument("--poster", required=True, type=Path, help="Rendered poster PNG path")
    parser.add_argument("--teaser", required=True, type=Path, help="Rendered teaser MP4 path")
    parser.add_argument("--out", required=True, type=Path, help="Output QA directory")
    parser.add_argument(
        "--timeline",
        default=default_timeline,
        type=Path,
        help="Path to timeline JSON (defaults to src/v4/timeline.v4.json; supports v4 'shots' or legacy 'beats')",
    )
    parser.add_argument(
        "--seams",
        default=None,
        help="Optional seams override: path to timeline/seams JSON or comma-separated timestamps in seconds",
    )
    return parser.parse_args()


def main() -> int:
    """Run all audit gates, emit QA imagery and report.json, and return exit code."""
    args = parse_args()
    for required_path in (args.video, args.poster, args.teaser, args.timeline):
        if not required_path.exists():
            print(f"ERROR: Missing required input file: {required_path}", file=sys.stderr)
            return 1

    args.out.mkdir(parents=True, exist_ok=True)
    timeline_data = json.loads(args.timeline.read_text(encoding="utf-8"))
    unit_kind, segments = extract_timeline_segments(timeline_data)
    resolve_at_sec = float(segments[-1].get("resolveAt", 88.75))
    seams = resolve_seams(args.seams, timeline_data)
    duration_sec_int = max(1, int(round(float(timeline_data.get("durationSec", 90)))))

    video_meta = probe_media(args.video)
    teaser_meta = probe_media(args.teaser)
    with Image.open(args.poster) as poster_raw:
        poster_img = poster_raw.convert("RGB")
    poster_meta = {"width": poster_img.width, "height": poster_img.height}

    fps = video_meta["fps"] if video_meta["fps"] > 0 else 30.0
    g0 = evaluate_g0(video_meta, args.video)

    if video_meta["has_video"]:
        gray_frames = decode_gray_frames(args.video)
        total_frames = int(gray_frames.shape[0])
        g2, luma_mad, effective_fps = evaluate_g2(gray_frames, fps=fps, resolve_at_sec=resolve_at_sec)
        g3 = evaluate_g3(luma_mad, effective_fps=effective_fps, timeline_data=timeline_data)
    else:
        total_frames = 0
        g2 = {
            "pass": False,
            "fps": fps,
            "temporal_stride": 1,
            "effective_fps": fps,
            "total_frames": 0,
            "pre_hold_cutoff_sec": round(resolve_at_sec - 0.1, 3),
            "max_blank_run_frames": 0,
            "max_blank_run_sec": 0.0,
            "max_blank_range": None,
            "blank_ok": False,
            "max_freeze_run_frames": 0,
            "max_freeze_run_sec": 0.0,
            "freeze_limit_frames": int(round(2.0 * fps)),
            "freeze_limit_sec": 2.0,
            "freeze_ok": False,
            "top_low_motion_runs": [],
            "luma_std_min": 0.0,
            "luma_mad_median": 0.0,
        }
        g3 = evaluate_g3(np.empty(0, dtype=np.float32), effective_fps=fps, timeline_data=timeline_data)

    teaser_loop = evaluate_teaser_loop(args.teaser, teaser_meta)

    overall_pass = bool(g0["pass"] and g2["pass"] and g3["pass"] and teaser_loop["pass"])

    report_path = args.out / "report.json"
    contact_sheet_path = args.out / "contact_sheet_20.jpg"
    poster_pill_path = args.out / "poster_with_play_pill.jpg"
    teaser_strip_path = args.out / "teaser_loop_strip.jpg"
    seam_strips_path = args.out / "seam_strips.jpg"
    sheet_1s_path = args.out / "sheet_1s.jpg"

    report: dict[str, Any] = {
        "overall_pass": overall_pass,
        "video": {"path": str(args.video), **video_meta},
        "poster": {"path": str(args.poster), **poster_meta},
        "teaser": {"path": str(args.teaser), **teaser_meta},
        "gates": {
            "G0": g0,
            "G2": g2,
            "G3": g3,
            "TEASER_LOOP": teaser_loop,
        },
        "artifacts": {
            "report_json": str(report_path),
            "contact_sheet_20": str(contact_sheet_path) if video_meta["has_video"] else None,
            "sheet_1s": str(sheet_1s_path) if video_meta["has_video"] else None,
            "poster_with_play_pill": str(poster_pill_path),
            "teaser_loop_strip": str(teaser_strip_path) if teaser_meta["has_video"] else None,
            "seam_strips": str(seam_strips_path) if (video_meta["has_video"] and seams) else None,
        },
    }

    if video_meta["has_video"] and total_frames > 0:
        # Collect exact RGB frame indices needed for contact sheet, sheet_1s & seam strips in one pass
        needed_indices: set[int] = set()
        for seg in segments:
            t_sample = contact_sheet_sample_time(seg, unit_kind)
            needed_indices.add(min(total_frames - 1, max(0, int(round(t_sample * fps)))))
        needed_indices.add(min(total_frames - 1, max(0, int(round(89.40 * fps)))))
        for seam_sec, _ in seams:
            for delta in (-0.15, 0.0, 0.15, 0.30):
                needed_indices.add(min(total_frames - 1, max(0, int(round((seam_sec + delta) * fps)))))
        for sec in range(min(90, duration_sec_int)):
            needed_indices.add(min(total_frames - 1, max(0, int(round(sec * fps)))))

        captured_tiles = extract_rgb_frames_by_index(args.video, needed_indices, width=TileW, height=TileH)
        generate_contact_sheet(
            captured_tiles,
            segments,
            unit_kind=unit_kind,
            fps=fps,
            total_frames=total_frames,
            report=report,
            out_path=contact_sheet_path,
        )
        generate_seam_strips(captured_tiles, fps=fps, total_frames=total_frames, seams=seams, out_path=seam_strips_path)
        generate_sheet_1s(
            captured_tiles,
            fps=fps,
            total_frames=total_frames,
            duration_sec=min(90, duration_sec_int),
            out_path=sheet_1s_path,
        )

    composite_play_pill_overlay(poster_img, draw_clearance_ticks=True).save(
        poster_pill_path, format="JPEG", quality=92, optimize=True
    )
    if teaser_meta["has_video"] and teaser_loop["total_frames"] > 0:
        teaser_fps = teaser_meta["fps"] if teaser_meta["fps"] > 0 else 30.0
        generate_teaser_loop_strip(
            args.teaser,
            total_frames=teaser_loop["total_frames"],
            teaser_fps=teaser_fps,
            loop_mad=float(teaser_loop["frame_0_vs_last_mad"] or 0.0),
            out_path=teaser_strip_path,
        )

    report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

    lufs_txt = f"{g0['integrated_lufs']:.2f}" if g0["integrated_lufs"] is not None else "N/A"
    peak_txt = f"{g0['true_peak_dbtp']:.2f}" if g0["true_peak_dbtp"] is not None else "N/A"
    mad_txt = f"{teaser_loop['frame_0_vs_last_mad']:.4f}" if teaser_loop["frame_0_vs_last_mad"] is not None else "N/A"
    std_txt = (
        f"{teaser_loop['center_band_spatial_std_mean']:.2f}"
        if teaser_loop["center_band_spatial_std_mean"] is not None
        else "N/A"
    )

    print(
        f"G0: {'PASS' if g0['pass'] else 'FAIL'} "
        f"(duration={g0['duration_sec']:.2f}s, LUFS={lufs_txt}, peak={peak_txt} dBTP)"
    )
    print(
        f"G2: {'PASS' if g2['pass'] else 'FAIL'} "
        f"(max_blank={g2['max_blank_run_frames']}f, max_freeze={g2['max_freeze_run_sec']:.2f}s)"
    )
    final_tag = f"shot_{g3['final_beat_id']}" if unit_kind == "shot" else f"beat_{g3['final_beat_id']}"
    print(
        f"G3: {'PASS' if g3['pass'] else 'FAIL'} "
        f"(end_hold={g3['end_hold_sec']:.2f}s, {final_tag}={g3['final_beat_duration_sec']:.2f}s)"
    )
    print(
        f"TEASER_LOOP: {'PASS' if teaser_loop['pass'] else 'FAIL'} "
        f"(duration={teaser_loop['duration_sec']:.2f}s, f0_vs_last_mad={mad_txt}, "
        f"center_std={std_txt})"
    )

    return 0 if overall_pass else 1


if __name__ == "__main__":
    sys.exit(main())
