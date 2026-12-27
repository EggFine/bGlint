"""Check an existing silent MP4 before sharing. No encoding or uploading."""
import argparse
from fractions import Fraction
import json
from pathlib import Path
import shutil
import subprocess

from playwright.sync_api import sync_playwright


def fast_start(path):
    with path.open("rb") as src:
        length = path.stat().st_size
        while src.tell() + 8 <= length:
            size = int.from_bytes(src.read(4), "big")
            tag = src.read(4)
            if size == 1:
                size = int.from_bytes(src.read(8), "big")
                header = 16
            else:
                header = 8
            if size < header or src.tell() + size - header > length:
                return False
            if tag in (b"moov", b"mdat"):
                return tag == b"moov"
            src.seek(size - header, 1)
    return False


def playback(path, chromium, duration):
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=chromium)
        page = browser.new_page(offline=True)
        page.set_content('<input type="file"><video muted playsinline></video>')
        page.locator("input").set_input_files(path.resolve())
        page.evaluate("""() => {
            const v = document.querySelector('video');
            v.src = URL.createObjectURL(document.querySelector('input').files[0]);
            window.rejected = '';
            v.play().catch(e => window.rejected = e.message);
        }""")
        page.wait_for_function("""() => {
            const v = document.querySelector('video');
            return window.rejected || v.ended || v.error;
        }""", timeout=round(20000 + 1500*duration))
        result = page.locator("video").evaluate("""v => ({
            played: v.currentTime, frames: v.getVideoPlaybackQuality().totalVideoFrames,
            ended: v.ended, error: window.rejected || v.error?.message
        })""")
        print("Chromium", browser.version, result)
        browser.close()
    if (result.get("error") or not result["ended"] or result["frames"] < 1 or
            abs(result["played"] - duration) > .15):
        raise RuntimeError("Playback did not reach the expected end")


def check(args):
    movie = args.file
    metadata = json.loads(subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_format", "-show_streams", "-of", "json", movie]))
    track, = metadata["streams"]
    duration = float(metadata["format"]["duration"])
    if not 0 < duration < float("inf") or track["codec_type"] != "video":
        raise ValueError("Expected a silent video with positive duration")
    checks = {
        "MP4/AVC": (movie.suffix.lower() == ".mp4" and track["codec_name"] == "h264"
                    and track["codec_tag_string"] == "avc1"),
        "8-bit 4:2:0": track["pix_fmt"] == "yuv420p",
        "Baseline L3.1": track["profile"] in ("Baseline", "Constrained Baseline")
        and 0 < track["level"] <= 31,
        "720p": track["width"] <= 1280 and track["height"] <= 720,
        "frame rate": 0 < Fraction(track["avg_frame_rate"]) <= 30,
        "average bitrate": 0 < int(metadata["format"]["bit_rate"]) <= 5_000_000,
        "fast start": fast_start(movie),
    }
    print(checks, flush=True)
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i", movie,
                    "-map", "0:v:0", "-f", "null", "-"], check=True)
    playback(movie, args.chromium, duration)
    if not all(checks.values()):
        raise SystemExit("Outside the portable export settings. Use the PNGs for delivery.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument("--chromium", default=shutil.which("chromium"))
    check(parser.parse_args())
