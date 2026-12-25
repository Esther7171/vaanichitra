"""Smoke tests that really draw and encode. Every one needs ffmpeg and skips without it."""
import json
import os
import subprocess
import sys

import pytest
from conftest import ROOT, SCRIPTS
from PIL import Image

pytest.importorskip("skia")

FPS = 5


def run(script, *args, size=None):
    """Run a script in its own process, because the engine reads its frame size at import."""
    env = {k: v for k, v in os.environ.items() if k != "REELKIT_SIZE"}
    env["PYTHONUTF8"] = "1"
    if size:
        env["REELKIT_SIZE"] = size
    done = subprocess.run([sys.executable, os.path.join(SCRIPTS, script), *map(str, args)],
                          capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
    assert done.returncode == 0, done.stderr[-3000:]
    return done.stdout


def probe(ffprobe, path):
    out = subprocess.run([ffprobe, "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)],
                         capture_output=True, check=True).stdout
    info = json.loads(out.decode("utf-8"))
    kinds = {s["codec_type"]: s for s in info["streams"]}
    return kinds, float(info["format"]["duration"])


@pytest.fixture
def silent_ad(tmp_path):
    """examples/ad.json with the spoken lines taken out and a low frame rate."""
    with open(os.path.join(ROOT, "examples", "ad.json"), encoding="utf-8") as f:
        spec = json.load(f)
    spec["fps"] = FPS
    for scene in spec["scenes"]:
        scene.pop("say", None)
        scene["images"] = [os.path.join(ROOT, "examples", x) for x in scene.get("images", [])]
    path = tmp_path / "ad.json"
    path.write_text(json.dumps(spec), encoding="utf-8")
    return path, spec


@pytest.mark.parametrize("size", ["1080x1920", "1920x1080"])
def test_reel(tools, silent_ad, tmp_path, size):
    from reelkit.scenes import MIN_LENGTH
    path, spec = silent_ad
    out = tmp_path / "ad.mp4"
    run("reel.py", "--spec", path, "--out", out, size=size)
    kinds, length = probe(tools[1], out)
    video = kinds["video"]
    assert f"{video['width']}x{video['height']}" == size
    assert video["r_frame_rate"] == f"{FPS}/1"
    # With no voice every scene lasts its shortest time. Loose, so small timing changes do not break it.
    expected = sum(MIN_LENGTH[s["type"]] for s in spec["scenes"]) + 0.6
    assert abs(length - expected) < 1.0
    assert "audio" in kinds
    assert os.path.isfile(tmp_path / "ad.srt")


@pytest.mark.parametrize("size", ["1080x1920", "1920x1080"])
def test_reel_stills(tools, silent_ad, tmp_path, size):
    sheet = tmp_path / "sheet.png"
    run("reel.py", "--spec", silent_ad[0], "--stills", sheet, size=size)
    pic = Image.open(sheet).convert("RGB")
    assert pic.width > 1000 and pic.height > 700
    assert len(pic.getcolors(maxcolors=pic.width * pic.height)) > 1000      # something was really drawn


def test_quick_video_stills_with_captions(tools, pictures, tmp_path):
    """Goes through the ffmpeg subtitles filter in a folder with a space and Hindi letters in its name."""
    folder = tmp_path / "my चित्र folder"
    folder.mkdir()
    shots = {}
    for name, extra in (("with", []), ("without", ["--no-captions"])):
        run("quick_video.py", "--text", "नमस्ते दुनिया। Hello world.", "--image", pictures[0], "--mode", "reel",
            "--stills", folder / name, *extra)
        files = sorted(os.listdir(folder / name))
        assert files == ["still01.png", "still02.png"]
        shots[name] = [Image.open(folder / name / f).convert("RGB") for f in files]
        assert shots[name][0].size == (1080, 1920)
    for a, b in zip(shots["with"], shots["without"]):
        assert a.tobytes() != b.tobytes()               # the caption was drawn


def test_note_video_preview(tools, pictures, tmp_path):
    spec = tmp_path / "scenes.json"
    spec.write_text(json.dumps({"mode": "short", "scenes": [
        {"text": "- Starts with a dash.", "image": os.path.basename(pictures[0])},
        {"text": "Second scene."}]}), encoding="utf-8")
    sheet = tmp_path / "board.png"
    assert "2 stills from 2 scenes" in run("note_video.py", "build", "--scenes", spec, "--preview", sheet)
    assert Image.open(sheet).height > 600


def test_demo_gif(tools, tmp_path):
    out = tmp_path / "demo.gif"
    run("make_demo.py", "--out", out, "--fps", FPS, "--seconds", 2, "--width", 180)
    gif = Image.open(out)
    assert gif.width == 180 and gif.n_frames > 3
