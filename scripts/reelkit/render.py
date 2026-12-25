"""Timeline, transitions between scenes, and the final encode."""
import argparse
import asyncio
import json
import subprocess
import sys
import tempfile

from PIL import Image

import quick_video
import storyboard
import voice as voice_tool

from .core import *  # noqa: F401,F403
from .scenes import DARK, MIN_LENGTH, SCENES
from .sound import add, decode, pop, thump, whoosh


def frame(canvas, spec, starts, T):
    """Draw the whole picture for time T, including the swap from the scene before."""
    scenes = spec["scenes"]
    i = max(n for n in range(len(scenes)) if starts[n] <= T + 1e-9)
    t = T - starts[i]
    now = scenes[i]
    if i == 0 or t >= SWAP:
        if i == 0 and t < 0.35:                        # open on a quick bar sweep
            SCENES[now["type"]](canvas, now, t, spec)
            k = in_out(t / 0.35)
            canvas.drawRect(skia.Rect.MakeXYWH(0, 0, W, H * (1 - k)), skia.Paint(Color=colour(spec["colors"]["accent"])))
            return
        SCENES[now["type"]](canvas, now, t, spec)
        return
    before = scenes[i - 1]
    t_before = T - starts[i - 1]
    p = in_out(t / SWAP)
    if now["type"] in DARK or before["type"] in DARK or i % 2 == 0:
        # A bar sweeps up over the old scene, then off the top to show the new one.
        bar = spec["colors"]["accent"]
        if p < 0.5:
            SCENES[before["type"]](canvas, before, t_before, spec)
            canvas.drawRect(skia.Rect.MakeXYWH(0, H * (1 - p * 2), W, H), skia.Paint(Color=colour(bar)))
        else:
            SCENES[now["type"]](canvas, now, t, spec)
            canvas.drawRect(skia.Rect.MakeXYWH(0, 0, W, H * (1 - (p - 0.5) * 2)), skia.Paint(Color=colour(bar)))
    else:
        # The new scene pushes the old one out to the left.
        canvas.save()
        canvas.translate(-W * p, 0)
        SCENES[before["type"]](canvas, before, t_before, spec)
        canvas.restore()
        canvas.save()
        canvas.translate(W * (1 - p), 0)
        SCENES[now["type"]](canvas, now, t, spec)
        canvas.restore()


def main():
    p = argparse.ArgumentParser(description="Make an animated ad reel from a spec file.")
    p.add_argument("--spec", required=True)
    p.add_argument("--out", default="reel.mp4")
    p.add_argument("--stills", metavar="SHEET.png", help="save one frame per scene as a storyboard, no video")
    a = p.parse_args()

    with open(a.spec, encoding="utf-8") as f:
        spec = json.load(f)
    base = os.path.dirname(os.path.abspath(a.spec))
    spec.setdefault("colors", {})
    for name, default in (("paper", "#F4F1EA"), ("ink", "#14213D"), ("accent", "#B8935A")):
        spec["colors"].setdefault(name, default)
    fps = int(spec.get("fps", 60))
    scenes = spec["scenes"]
    for n, scene in enumerate(scenes):
        if scene.get("type") not in SCENES:
            sys.exit(f"Scene {n + 1}: unknown type '{scene.get('type')}'. Use one of: {', '.join(SCENES)}")
        scene["images"] = [os.path.normpath(os.path.join(base, x)) for x in scene.get("images", [])]
        for path in scene["images"]:
            if not os.path.isfile(path):
                sys.exit(f"Scene {n + 1}: picture not found: {path}")

    ffmpeg = quick_video.find_tool("ffmpeg")
    with tempfile.TemporaryDirectory() as work:
        # 1. Voice first: how long each line takes decides how long each scene lasts.
        voices = []
        for n, scene in enumerate(scenes):
            say = (scene.get("say") or "").strip()
            if not say or a.stills:
                voices.append(np.zeros(0, dtype=np.float32))
                continue
            voice_id = voice_tool.resolve(scene.get("voice", spec.get("voice", voice_tool.DEFAULT)))
            path = os.path.join(work, f"v{n:02d}" + (".wav" if voice_id.startswith("kokoro:") else ".mp3"))
            asyncio.run(voice_tool.speak(say, voice_id, spec.get("rate", "+0%"), "+0Hz", path, None))
            clip = decode(ffmpeg, path)
            loud = np.nonzero(np.abs(clip) > 0.01)[0]
            voices.append(clip[:loud[-1] + int(RATE * 0.05)] if len(loud) else clip)

        starts, at = [], 0.0
        for n, scene in enumerate(scenes):
            starts.append(at)
            at += max(MIN_LENGTH[scene["type"]], VOICE_IN + len(voices[n]) / RATE + 0.4)
        total = at + 0.6

        if a.stills:
            shots = []
            for n, scene in enumerate(scenes):
                surface = skia.Surface(W, H)
                frame(surface.getCanvas(), spec, starts, starts[n] + min(2.2, (starts + [total])[n + 1] - starts[n] - 0.1))
                shot = os.path.join(work, f"s{n:02d}.png")
                Image.fromarray(surface.toarray(colorType=skia.kRGBA_8888_ColorType)).convert("RGB").save(shot)
                shots.append(shot)
            storyboard.build(shots, os.path.abspath(a.stills))
            print(f"saved storyboard {os.path.abspath(a.stills)} ({len(shots)} scenes). Nothing was rendered.")
            return

        # 2. Sound: voice, a whoosh on every swap, small pops where cards land, a thump on the brand card.
        track = np.zeros(int(total * RATE) + RATE, dtype=np.float32)
        peak = max((float(np.abs(v).max()) for v in voices if len(v)), default=1.0) or 1.0
        captions = []
        for n, scene in enumerate(scenes):
            if len(voices[n]):
                add(track, voices[n] * (0.85 / peak), starts[n] + VOICE_IN)
                captions.append((starts[n] + VOICE_IN, starts[n] + VOICE_IN + len(voices[n]) / RATE, scene["say"]))
            if n:
                add(track, whoosh(), starts[n] - 0.05)
            kind = scene["type"]
            if kind == "hook":
                for k in range(max(0, len(scene["images"]) - 1)):
                    add(track, pop(520 + k * 45) * 0.7, starts[n] + k * 0.17)
                add(track, thump() * 0.7, starts[n] + max(0, len(scene["images"]) - 1) * 0.17)
            elif kind in ("fan", "grid", "strips"):
                for k in range(min(4, len(scene["images"]))):
                    add(track, pop(560 + k * 70), starts[n] + 0.25 + k * 0.1)
            elif kind == "card":
                add(track, pop(600), starts[n] + 0.4)
            elif kind == "brand":
                add(track, thump(), starts[n] + SWAP * 0.5)
            elif kind == "cta":
                add(track, pop(760), starts[n] + 1.2)
        track = np.clip(track[:int(total * RATE)], -1, 1)
        stereo = np.repeat((track * 32767).astype(np.int16)[:, None], 2, axis=1)
        sound = os.path.join(work, "sound.raw")
        stereo.tofile(sound)

        # 3. Picture: draw each frame and hand it straight to ffmpeg.
        out = os.path.abspath(a.out)
        enc = subprocess.Popen(
            [ffmpeg, "-y", "-v", "error",
             "-f", "rawvideo", "-pix_fmt", "bgra", "-s", f"{W}x{H}", "-r", str(fps), "-i", "-",
             "-f", "s16le", "-ar", str(RATE), "-ac", "2", "-i", sound,
             "-c:v", "libx264", "-preset", "medium", "-crf", "17", "-pix_fmt", "yuv420p",
             "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart", out],
            stdin=subprocess.PIPE)
        surface = skia.Surface(W, H)
        canvas = surface.getCanvas()
        pixels = skia.Pixmap()
        surface.peekPixels(pixels)                     # the surface's own memory, read with no copy or convert
        count = int(total * fps)
        for n in range(count):
            T = n / fps
            canvas.clear(skia.ColorWHITE)
            frame(canvas, spec, starts, T)
            if T > total - 0.45:                       # fade to the dark colour at the very end
                canvas.drawRect(skia.Rect.MakeWH(W, H),
                                skia.Paint(Color=colour(spec["colors"]["ink"], (T - (total - 0.45)) / 0.45)))
            enc.stdin.write(memoryview(pixels))
        enc.stdin.close()
        if enc.wait() != 0:
            sys.exit("ffmpeg failed while encoding.")
        with open(os.path.splitext(out)[0] + ".srt", "w", encoding="utf-8") as f:
            for n, (start, end, line) in enumerate(captions):
                f.write(f"{n + 1}\n{quick_video.stamp(start)} --> {quick_video.stamp(end)}\n{line}\n\n")
    print(f"saved {out} ({total:.1f} s, {count} frames at {fps} fps, {len(scenes)} scenes)")
