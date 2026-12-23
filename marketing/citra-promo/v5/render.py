"""Render native 120 fps shots in parallel, then join without re-encoding."""

import argparse
import subprocess
from concurrent.futures import ProcessPoolExecutor
from time import monotonic

from art import OUT, sk
from film import DURATION, FPS, SCENES, frame
from PIL import Image


def canvas(width):
    surface = sk.Surface.MakeRaster(
        sk.ImageInfo.Make(width, width * 9 // 16, sk.kRGBA_8888_ColorType, sk.kPremul_AlphaType)
    )
    c = surface.getCanvas()
    c.scale(width / 1920, width / 1920)
    return surface, c


def stills():
    surface, c = canvas(2560)
    frame(c, 0, True)
    surface.makeImageSnapshot().save(str(OUT / "poster.png"), sk.kPNG)
    surface, c = canvas(1280)
    times = [
        0.08,
        2,
        5.4,
        6.9,
        8.67,
        11.5,
        14.6,
        19,
        22.9,
        25.8,
        28.9,
        31.7,
        34.7,
        36.75,
        39.2,
        42.8,
        45.5,
        47.8,
        50.6,
        53.9,
        57.6,
        59.5,
        62.6,
        65.3,
        69.9,
        72.8,
        74.7,
        77.3,
        78.8,
        81.5,
        87,
    ]
    contact = Image.new("RGB", (3 * 528, (len(times) + 2) // 3 * 297))
    for i, t in enumerate(times):
        frame(c, t)
        im = Image.fromarray(c.toarray(colorType=sk.kRGBA_8888_ColorType)).convert("RGB")
        im.save(OUT / f"frame-{t}.jpg", quality=94)
        contact.paste(im.resize((528, 297), Image.Resampling.LANCZOS), (i % 3 * 528, i // 3 * 297))
    contact.save(OUT / "frames.jpg", quality=93)


def shot(job):
    start, end, loop = job
    w, fps = (1920, 30) if loop else (2560, FPS)
    h = w * 9 // 16
    f = OUT / ("teaser.mp4" if loop else f"part-{start:02}.mp4")
    surface, c = canvas(w)
    t0 = monotonic()
    args = [
        "ffmpeg",
        "-loglevel",
        "error",
        "-y",
        "-f",
        "rawvideo",
        "-pixel_format",
        "rgba",
        "-video_size",
        f"{w}x{h}",
        "-framerate",
        str(fps),
        "-i",
        "-",
        "-vf",
        "scale=out_color_matrix=bt709,format=yuv420p",
        "-colorspace",
        "bt709",
        "-color_trc",
        "bt709",
        "-color_primaries",
        "bt709",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "13",
        "-g",
        str(fps * 2),
        "-threads",
        "3",
        str(f),
    ]
    with subprocess.Popen(args, stdin=subprocess.PIPE) as proc:
        for n in range(start * fps, end * fps):
            frame(c, n / fps, loop)
            proc.stdin.write(memoryview(surface.makeImageSnapshot()).cast("B"))
    if proc.returncode:
        raise RuntimeError(f"Encode failed for {f}")
    print(f"{f.name} finished in {monotonic() - t0:.1f}s", flush=True)
    return f


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["stills", "render", "teaser", "join"])
    parser.add_argument("--only", nargs="+", type=int)
    parser.add_argument("--jobs", default=3, type=int)
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    if args.mode == "stills":
        return stills()
    if args.mode == "teaser":
        return shot((0, 4, True))
    edits = [start for start, _ in SCENES] + [DURATION]
    jobs = [(start, end, False) for start, end in zip(edits[:-1], edits[1:], strict=True)]
    if args.mode == "render":
        with ProcessPoolExecutor(max_workers=args.jobs) as executor:
            list(executor.map(shot, [j for j in jobs if not args.only or j[0] in args.only]))
        return
    (OUT / "parts.txt").write_text("".join(f"file 'part-{s:02}.mp4'\n" for s, _, _ in jobs))
    media = OUT.parents[3] / "web/public/media/citra-film-v2"
    subprocess.run(
        [
            "ffmpeg",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "concat",
            "-i",
            "parts.txt",
            "-i",
            "score.wav",
            "-i",
            str(media / "subtitles-vi.vtt"),
            "-i",
            str(media / "subtitles-en.vtt"),
            "-map",
            "0:v",
            "-map",
            "1:a",
            "-map",
            "2:s",
            "-map",
            "3:s",
            "-c:s",
            "mov_text",
            "-metadata:s:s:0",
            "language=vie",
            "-metadata:s:s:1",
            "language=eng",
            "-disposition:s:0",
            "default",
            "-disposition:s:1",
            "0",
            "-c:v",
            "copy",
            "-c:a",
            "aac",
            "-b:a",
            "256k",
            "-movflags",
            "+faststart",
            "master.tmp.mp4",
        ],
        cwd=OUT,
        check=True,
    )
    (OUT / "master.tmp.mp4").replace(OUT / "CITRA_90s_1440p120.mp4")


if __name__ == "__main__":
    main()
