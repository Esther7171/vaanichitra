"""Build the README demo GIF from the placeholder example. Part of the vaanichitra skill.

Renders examples/ad.json without its voice lines, so it needs no internet and no voice
model, then turns a few seconds of it into a small looping GIF.

Usage:
  python make_demo.py                                   (writes assets/demo.gif)
  python make_demo.py --out demo.gif --start 3 --seconds 6 --width 320

Needs: ffmpeg, and what reel.py needs.
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import quick_video  # noqa: E402

EXAMPLE = os.path.join(ROOT, "examples", "ad.json")


def silent_spec(folder, fps):
    """A copy of the example with no spoken lines and full picture paths, saved in `folder`."""
    with open(EXAMPLE, encoding="utf-8") as f:
        spec = json.load(f)
    spec["fps"] = fps
    base = os.path.dirname(EXAMPLE)
    for scene in spec["scenes"]:
        scene.pop("say", None)
        scene["images"] = [os.path.join(base, x) for x in scene.get("images", [])]
    path = os.path.join(folder, "demo.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(spec, f, ensure_ascii=False)
    return path


def make_gif(video, out, start, seconds, width, fps, colours):
    """One palette for the whole clip, and only the changed part of each frame is stored."""
    graph = (f"fps={fps},scale={width}:-2:flags=lanczos,split[a][b];"
             f"[a]palettegen=max_colors={colours}:stats_mode=diff[p];"
             f"[b][p]paletteuse=dither=bayer:bayer_scale=5:diff_mode=rectangle")
    done = subprocess.run(
        [quick_video.find_tool("ffmpeg"), "-y", "-v", "error", "-ss", str(start), "-t", str(seconds), "-i", video,
         "-filter_complex", graph, "-loop", "0", out],
        capture_output=True, text=True, encoding="utf-8", errors="replace")
    if done.returncode != 0:
        quick_video.ffmpeg_failed(done.stderr)


def main():
    p = argparse.ArgumentParser(description="Build the README demo GIF from examples/ad.json.")
    p.add_argument("--out", default=os.path.join(ROOT, "assets", "demo.gif"))
    p.add_argument("--start", type=float, default=0.4, help="where in the reel the GIF starts, in seconds")
    p.add_argument("--seconds", type=float, default=7.0, help="how long the GIF is")
    p.add_argument("--width", type=int, default=360)
    p.add_argument("--fps", type=int, default=15)
    p.add_argument("--colours", type=int, default=200, help="fewer colours make a smaller file, 256 at most")
    a = p.parse_args()

    out = os.path.abspath(a.out)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with tempfile.TemporaryDirectory() as work:
        video = os.path.join(work, "demo.mp4")
        env = {k: v for k, v in os.environ.items() if k != "REELKIT_SIZE"}      # the demo is always the tall version
        env["PYTHONUTF8"] = "1"
        spec = silent_spec(work, a.fps)
        if subprocess.run([sys.executable, os.path.join(HERE, "reel.py"), "--spec", spec, "--out", video],
                          env=env).returncode != 0:
            sys.exit("The demo reel could not be rendered.")
        make_gif(video, out, a.start, a.seconds, a.width, a.fps, a.colours)
    size = os.path.getsize(out) / 1e6
    print(f"saved {out} ({size:.1f} MB)")
    if size > 4:
        print("note: over 4 MB. Try fewer --seconds, a smaller --width or fewer --colours.")


if __name__ == "__main__":
    main()
