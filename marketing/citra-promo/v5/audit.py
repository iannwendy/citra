"""Check the landing-page delivery files with ffprobe, including the AAC clock."""

import json
import subprocess
import sys
from fractions import Fraction
from pathlib import Path

media = Path(__file__).resolve().parents[3] / "web/public/media/citra-film-v2"


def inspect(file: Path, width: int, fps: int, seconds=90):
    info = json.loads(
        subprocess.check_output(
            ["ffprobe", "-v", "error", "-of", "json", "-show_streams", "-show_format", str(file)]
        )
    )
    (video,) = [s for s in info["streams"] if s["codec_type"] == "video"]
    audio = [s for s in info["streams"] if s["codec_type"] == "audio"]
    assert video["width"] == width and video["height"] == width * 9 // 16, file
    assert video["pix_fmt"] == "yuv420p", file
    assert Fraction(video["avg_frame_rate"]) == Fraction(video["r_frame_rate"]) == fps, file
    assert int(video["nb_frames"]) == fps * seconds, file
    assert float(video["duration"]) == float(info["format"]["duration"]) == seconds, file
    if seconds == 90:
        (track,) = audio
        assert track["codec_name"] == "aac" and int(track["sample_rate"]) == 48000, file
        assert track["channels"] == 2 and float(track["duration"]) == seconds, file
    else:
        assert not audio, file
    print(
        f"{file.name:27} {width:4} px   {fps:3} fps   {seconds:2} s   {video['nb_frames']:4} frames"
    )


if __name__ == "__main__":
    if sys.argv[1:] == ["--master"]:
        inspect(Path(__file__).resolve().parents[1] / "out/v5/CITRA_90s_1440p120.mp4", 2560, 120)
        sys.exit(0)
    if len(sys.argv) > 1:
        media = Path(sys.argv[1])
    for width, codecs in [
        (2560, ["av1"]),
        (1920, ["av1", "h264", "hevc"]),
        (1280, ["av1", "h264"]),
    ]:
        for codec in codecs:
            base = f"film-{width * 9 // 16}p"
            inspect(media / f"{base}.{codec}.mp4", width, 60)
            if codec != "hevc" and (width, codec) != (1280, "av1"):
                inspect(media / f"{base}-120.{codec}.mp4", width, 120)
    for codec in ("h264", "av1"):
        inspect(media / f"teaser-1080p.{codec}.mp4", 1920, 30, 4)
