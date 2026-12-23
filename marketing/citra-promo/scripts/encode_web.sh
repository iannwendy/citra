#!/usr/bin/env bash
# Encode the grain-free 1440p120 master, 1080p30 periodic CitraTeaser loop, and 1440p CitraPoster
# into the 17-asset hybrid 120fps + 60fps web delivery ladder for citra.io.vn:
#   - High-Refresh ProMotion / 120Hz Tier: 1440p120 AV1 · 1080p120 AV1 · 1080p120 H.264 (Level 5.1) · 720p120 H.264
#   - Universal Hardware-Safe 60Hz Tier:   1440p60 AV1  · 1080p60 AV1/HEVC/H.264 · 720p60 AV1/H.264
#   - 4.0s Periodic Muted 30fps Teaser Loop (CitraTeaser) + AVIF/WebP/JPG Posters (CitraPoster)
# Preserves existing bilingual WebVTT tracks (subtitles-vi.vtt, subtitles-en.vtt) in $OUT.
set -euo pipefail
cd "$(dirname "$0")/.."

SRC=${SRC:-out/v5/CITRA_90s_1440p120.mp4}
TEASER_SRC=${TEASER_SRC:-out/v5/teaser.mp4}
POSTER_SRC=${POSTER_SRC:-out/v5/poster.png}
OUT=${1:-../../web/public/media/citra-film-v2}

for required in "$SRC" "$TEASER_SRC" "$POSTER_SRC"; do
  if [ ! -f "$required" ]; then
    echo "ERROR: Required input asset not found: $required" >&2
    echo "Hint: run 'npm run render:v5' first." >&2
    exit 1
  fi
done

FF="ffmpeg -hide_banner -loglevel error -y"
mkdir -p "$OUT"

# The standalone master carries soft subtitles. HTML video uses the WebVTT tracks.
AUDIO="-map 0:v:0 -map 0:a:0 -c:a copy"
COMMON120="-pix_fmt yuv420p -fps_mode passthrough -g 240 -movflags +faststart -map_metadata -1"
COMMON60="-pix_fmt yuv420p -fps_mode passthrough -g 120 -movflags +faststart -map_metadata -1"
AV1="-c:v libsvtav1 -preset 8 -svtav1-params tune=0"
HEVC60="-c:v libx265 -preset veryfast -tag:v hvc1 -x265-params log-level=error:keyint=120:min-keyint=120"
H264="-c:v libx264 -preset medium -profile:v high"
S1080="-vf scale=1920:1080:flags=lanczos"
S720="-vf scale=1280:720:flags=lanczos"
F1080="-vf fps=60,scale=1920:1080:flags=lanczos"
F720="-vf fps=60,scale=1280:720:flags=lanczos"

enc() {
  local name=$1
  shift
  echo "→ $name"
  local t0=$SECONDS
  $FF "$@" "$OUT/$name"
  echo "  $(du -h "$OUT/$name" | cut -f1) in $((SECONDS - t0))s"
}

# ---- 120fps High-Refresh Tier (ProMotion / 120Hz Desktop & Flagship Devices) ----
enc film-1440p-120.av1.mp4  -i "$SRC"        $AV1  -crf 35 $COMMON120 $AUDIO
enc film-1080p-120.av1.mp4  -i "$SRC" $S1080 $AV1  -crf 35 $COMMON120 $AUDIO
enc film-1080p-120.h264.mp4 -i "$SRC" $S1080 $H264 -level 5.1 -crf 21 -maxrate 12M -bufsize 24M $COMMON120 $AUDIO
enc film-720p-120.h264.mp4  -i "$SRC" $S720  $H264 -level 4.2 -crf 22 -maxrate 6M -bufsize 12M $COMMON120 $AUDIO

# ---- 60fps Universal Hardware-Safe Tier (Standard Displays, iOS & Mobile) -------
enc film-1440p.av1.mp4  -i "$SRC"  -vf fps=60 $AV1 -crf 36 $COMMON60 $AUDIO
enc film-1080p.av1.mp4  -i "$SRC" $F1080 $AV1    -crf 36 $COMMON60 $AUDIO
enc film-720p.av1.mp4   -i "$SRC" $F720  $AV1    -crf 38 $COMMON60 $AUDIO
enc film-1080p.hevc.mp4 -i "$SRC" $F1080 $HEVC60 -crf 25 $COMMON60 $AUDIO
enc film-1080p.h264.mp4 -i "$SRC" $F1080 $H264   -level 4.2 -crf 22 -maxrate 5M -bufsize 10M $COMMON60 $AUDIO
enc film-720p.h264.mp4  -i "$SRC" $F720  $H264   -level 3.2 -crf 23 -maxrate 2500k -bufsize 5M $COMMON60 $AUDIO

# ---- Teaser: Mathematically Periodic 4.0s CitraTeaser Loop, muted 30fps --------
TEASER="-pix_fmt yuv420p -fps_mode passthrough -g 60 -movflags +faststart -map_metadata -1 -an"
enc teaser-1080p.av1.mp4  -i "$TEASER_SRC" $S1080 $AV1  -crf 37 $TEASER
enc teaser-1080p.h264.mp4 -i "$TEASER_SRC" $S1080 $H264 -level 4.0 -crf 23 $TEASER

# ---- Responsive Posters: Dedicated CitraPoster Still (1440p source) -----------
PY_BIN="out/v5/env/bin/python"
if [ ! -x "$PY_BIN" ]; then PY_BIN="python3"; fi
"$PY_BIN" - "$OUT" "$POSTER_SRC" <<'PY'
import sys
from pathlib import Path
from PIL import Image

out = Path(sys.argv[1])
poster_src = Path(sys.argv[2])
im = Image.open(poster_src).convert('RGB')
for w in (2560, 1280):
    r = im.resize((w, w * 9 // 16), Image.Resampling.LANCZOS)
    r.save(out / f'poster-{w}.avif', quality=58)
    r.save(out / f'poster-{w}.webp', quality=80, method=6)
    if w == 1280:
        r.save(out / f'poster-{w}.jpg', quality=84, optimize=True, progressive=True)

expected = [
    'film-1440p-120.av1.mp4',
    'film-1080p-120.av1.mp4',
    'film-1080p-120.h264.mp4',
    'film-720p-120.h264.mp4',
    'film-1440p.av1.mp4',
    'film-1080p.av1.mp4',
    'film-720p.av1.mp4',
    'film-1080p.hevc.mp4',
    'film-1080p.h264.mp4',
    'film-720p.h264.mp4',
    'teaser-1080p.av1.mp4',
    'teaser-1080p.h264.mp4',
    'poster-2560.avif',
    'poster-2560.webp',
    'poster-1280.avif',
    'poster-1280.webp',
    'poster-1280.jpg',
]

min_bytes = 10_000
max_bytes = 94_371_840  # 90 MiB GitHub push safety cap
failures = []
print('\n--- 17-Asset Web Delivery Ladder Verification ---')
for name in expected:
    p = out / name
    if not p.is_file():
        failures.append(f'missing: {p}')
        continue
    sz = p.stat().st_size
    mb = sz / (1024 * 1024)
    kb = sz / 1024
    human = f'{mb:.2f} MiB' if mb >= 1.0 else f'{kb:.1f} KiB'
    print(f'  {name:<26} {sz:>11,} bytes ({human})')
    if sz <= min_bytes:
        failures.append(f'too small (<= {min_bytes} bytes): {name} ({sz} bytes)')
    if sz >= max_bytes:
        failures.append(f'exceeds 90 MiB safety cap (>= {max_bytes} bytes): {name} ({sz} bytes)')

if failures:
    print('\nERROR: Web delivery ladder verification failed:', file=sys.stderr)
    for msg in failures:
        print(f'  - {msg}', file=sys.stderr)
    sys.exit(1)
print('All 17 web delivery assets verified (> 10,000 bytes and < 90 MiB).')
PY

"$PY_BIN" v5/audit.py "$OUT"
ls -lh "$OUT"
