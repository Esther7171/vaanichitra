"""Moving video clips on cards: hands out single frames of a clip as skia images.

frame_at(path, t, w, h) gives the clip's picture at t seconds, cropped the same way as cards.picture().
Behind it one ffmpeg runs quietly and decodes forwards, so asking for t, t + 1/30, t + 2/30 ... is cheap.
Every worker process keeps its own ffmpeg, so several workers can each draw a different part of a reel.
"""
import atexit
import json
import multiprocessing.util
import os
import subprocess
from collections import OrderedDict
from fractions import Fraction

import numpy as np
import skia

import quick_video

VIDEO_TYPES = (".mp4", ".mov", ".m4v", ".mkv", ".webm", ".avi", ".mpg", ".mpeg", ".mts", ".m2ts", ".ts", ".3gp")
CACHE_BYTES = 96 * 1024 * 1024     # finished frames kept per process
PER_CLIP = 2                       # two decoders per clip, so a swap between two scenes using it stays fast
MAX_DECODERS = 6                   # ffmpeg processes per worker, all clips together
SKIP_SECONDS = 3                   # jumps forward up to this long are read through, longer ones restart


def is_video(path):
    return os.path.splitext(str(path))[1].lower() in VIDEO_TYPES


# ---------- facts about a clip ----------

_facts = {}


def _rate(text):
    try:
        return Fraction(text)
    except (ValueError, ZeroDivisionError, TypeError):
        return Fraction(0)


def _look(path):
    """Read size, frame rate and the exact number of frames once per clip."""
    path = os.path.abspath(path)
    if path in _facts:
        return _facts[path]
    run = subprocess.run(
        [quick_video.find_tool("ffprobe"), "-v", "error", "-select_streams", "v:0", "-show_streams", "-show_format",
         "-show_entries", "packet=pts_time", "-of", "json", path],
        capture_output=True, text=True, encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL)
    data = json.loads(run.stdout or "{}") if run.returncode == 0 else {}
    if not data.get("streams"):
        raise ValueError(f"cannot read a video picture from {path}: {run.stderr.strip()[:200]}")
    s = data["streams"][0]

    # Phones store sideways pictures plus a "turn me" note. ffmpeg turns them, so the sizes swap too.
    # Some old formats also have pixels that are not square: count the width as it is shown.
    width, height = int(s["width"]), int(s["height"])
    shape = _rate((s.get("sample_aspect_ratio") or "1:1").replace(":", "/"))
    if shape > 0:
        width = max(1, round(width * shape))
    turn = next((x["rotation"] for x in s.get("side_data_list", []) if "rotation" in x), 0)
    if round(abs(float(turn))) % 180 == 90:
        width, height = height, width

    base, average = _rate(s.get("r_frame_rate")), _rate(s.get("avg_frame_rate"))
    fps = base if 0 < base <= 240 else average if 0 < average <= 240 else Fraction(30)
    uneven = average > 0 and abs(average / fps - 1) > Fraction(1, 1000)

    # How many seconds before the wanted frame to start decoding. Clips with uneven timing need the frame that
    # is still being shown, and camera formats without an index (MTS, TS, MPG) can seek to a late spot.
    form = data.get("format", {})
    early = 4 if str(form.get("format_name", "")).startswith("mpeg") else 2 if uneven else 0

    # The time of the last frame gives a frame count every worker agrees on, even if the sound runs longer.
    times = [float(x["pts_time"]) for x in data.get("packets", []) if x.get("pts_time") not in (None, "N/A")]
    if times:
        begin = form.get("start_time")
        begin = float(begin) if begin not in (None, "N/A") else min(times)
        count = round((max(times) - begin) * float(fps)) + 1
    else:
        count = round(float(s.get("duration") or form.get("duration") or 0) * float(fps))
    _facts[path] = {"width": width, "height": height, "fps": fps, "count": max(1, count),
                    "early": early,
                    "untagged": s.get("color_space", "unknown") in ("unknown", "unspecified", "reserved")
                    and str(s.get("pix_fmt", "")).startswith("yuv")}
    return _facts[path]


def probe(path):
    """(width, height, frames per second, seconds) of a clip, as it is shown on screen."""
    f = _look(path)
    return f["width"], f["height"], float(f["fps"]), float(f["count"] / f["fps"])


# ---------- decoding ----------

class _Decoder:
    """One ffmpeg that writes scaled raw frames, one after the other, starting at frame number `first`."""

    def __init__(self, path, first, w, h, focus):
        f = _look(path)
        fps = f["fps"]
        # The same sums as cards.picture(): cover the box, then cut the middle (or the top) out.
        scale = max(w / f["width"], h / f["height"])
        sw, sh = max(w, round(f["width"] * scale)), max(h, round(f["height"] * scale))
        left, top = (sw - w) // 2, 0 if focus == "top" else (sh - h) // 2
        # HD video with no colour note is nearly always bt709, but ffmpeg would guess the old TV colours.
        matrix = ":in_color_matrix=bt709" if f["untagged"] and min(f["width"], f["height"]) >= 720 else ""
        # Always start at least two frames early and throw those away: the seek then cannot land one frame off.
        early = min(first, max(2, int(fps * f["early"])))
        seek = float((first - early) / fps)
        self.size = (w, h)
        self.next = first - early
        self.last = None
        self.process = subprocess.Popen(
            [quick_video.find_tool("ffmpeg"), "-v", "quiet", "-nostdin", "-threads", "2",
             "-ss", f"{seek:.6f}", "-i", path, "-map", "0:v:0", "-an", "-sn",
             "-vf", f"fps={fps.numerator}/{fps.denominator}:start_time=0:round=near,"
                    f"scale={sw}:{sh}:flags=bicubic{matrix},format=rgba,crop={w}:{h}:{left}:{top}:exact=1",
             "-f", "rawvideo", "-pix_fmt", "rgba", "-"],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            bufsize=1024 * 1024)

    def read(self, number):
        """Read on until frame `number`. If the clip ends early, the last frame is held."""
        w, h = self.size
        while self.next <= number:
            raw = self.process.stdout.read(w * h * 4)
            if len(raw) < w * h * 4:
                break
            self.last = raw
            self.next += 1
        return self.last

    def close(self):
        if self.process.poll() is None:
            self.process.kill()
        self.process.stdout.close()
        self.process.wait()


_decoders = OrderedDict()          # (clip key, serial) -> _Decoder, oldest use first
_frames = OrderedDict()            # (clip key, frame number) -> skia.Image, oldest use first
_state = {"bytes": 0, "serial": 0, "pid": os.getpid()}


def close_all():
    """Stop every ffmpeg this process started and forget the kept frames."""
    if _state["pid"] == os.getpid():
        for d in _decoders.values():
            d.close()
    _decoders.clear()
    _frames.clear()
    _state["bytes"] = 0


atexit.register(close_all)
multiprocessing.util.Finalize(None, close_all, exitpriority=10)    # pool workers skip atexit


def _decoder_for(key, number, fps):
    """The running decoder that is closest behind the wanted frame, or a new one."""
    mine = [k for k in _decoders if k[0] == key]
    ready = [k for k in mine if 0 <= number - _decoders[k].next <= fps * SKIP_SECONDS]
    if ready:
        best = max(ready, key=lambda k: _decoders[k].next)
        _decoders.move_to_end(best)
        return _decoders[best]
    if len(mine) >= PER_CLIP:
        _decoders.pop(mine[0]).close()
    while len(_decoders) >= MAX_DECODERS:
        _decoders.popitem(last=False)[1].close()
    _state["serial"] += 1
    path, w, h, focus = key
    d = _decoders[(key, _state["serial"])] = _Decoder(path, number, w, h, focus)
    return d


def frame_at(path, t, w, h, focus="centre", loop=True):
    """The clip at time t as a skia.Image of exactly w x h. After the end it loops, or holds the last frame."""
    if _state["pid"] != os.getpid():                   # a forked worker must not share its parent's ffmpeg
        multiprocessing.util.Finalize(None, close_all, exitpriority=10)
        close_all()
        _state["pid"] = os.getpid()
    path, w, h = os.path.abspath(path), int(w), int(h)
    f = _look(path)
    number = max(0, int(t * float(f["fps"]) + 1e-4))   # the small extra absorbs rounding in t = n / fps
    number = number % f["count"] if loop else min(number, f["count"] - 1)
    key = (path, w, h, "top" if focus == "top" else "centre")
    if (key, number) in _frames:
        _frames.move_to_end((key, number))
        return _frames[(key, number)]
    raw = _decoder_for(key, number, f["fps"]).read(number)
    if raw is None:
        raise ValueError(f"ffmpeg gave no picture for {path} at {t:.2f} seconds")
    pixels = np.frombuffer(raw, np.uint8).reshape(h, w, 4)
    image = skia.Image.fromarray(pixels, colorType=skia.kRGBA_8888_ColorType)
    _frames[(key, number)] = image
    _state["bytes"] += w * h * 4
    while _state["bytes"] > CACHE_BYTES and len(_frames) > 1:
        (old, _), _ = _frames.popitem(last=False)
        _state["bytes"] -= old[1] * old[2] * 4
    return image


# ---------- the clock ----------

_clock = [0.0]


def set_time(t):
    """The renderer calls this before drawing a scene, so cards need no extra time argument."""
    _clock[0] = float(t)


def now():
    return _clock[0]
