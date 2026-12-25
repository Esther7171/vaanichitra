"""Timeline, transitions between scenes, and the final encode."""
import argparse
import asyncio
import json
import multiprocessing
import re
import subprocess
import sys
import tempfile

from PIL import Image

import quick_video
import storyboard
import voice as voice_tool

from . import clips, music
from .core import *  # noqa: F401,F403
from .scenes import DARK, MIN_LENGTH, SCENES
from .sound import add, decode, ding, pop, thump, tick, whoosh, wind

FILM = {"film", "fall", "endcard"}                     # scenes that dissolve into each other, with no bar or push


def draw(canvas, scene, t, spec):
    clips.set_time(t)                                  # video cards show their clip at this scene's own time
    SCENES[scene["type"]](canvas, scene, t, spec)


def swap_style(scene, spec):
    """How a scene arrives: "fade" (dissolve) or "auto" (bar sweep or push)."""
    return scene.get("transition", spec.get("transition", "fade" if scene["type"] in FILM else "auto"))


def frame(canvas, spec, starts, T):
    """Draw the whole picture for time T, including the swap from the scene before."""
    scenes = spec["scenes"]
    i = max(n for n in range(len(scenes)) if starts[n] <= T + 1e-9)
    t = T - starts[i]
    now = scenes[i]
    style = swap_style(now, spec)
    if i == 0 or t >= SWAP:
        draw(canvas, now, t, spec)
        if i == 0 and t < 0.35:
            k = in_out(t / 0.35)
            if style == "fade":                        # open from black
                canvas.drawRect(skia.Rect.MakeWH(W, H), skia.Paint(Color=skia.Color(0, 0, 0, int(255 * (1 - k)))))
            else:                                      # open on a quick bar sweep
                canvas.drawRect(skia.Rect.MakeXYWH(0, 0, W, H * (1 - k)), skia.Paint(Color=colour(spec["colors"]["accent"])))
        return
    before = scenes[i - 1]
    t_before = T - starts[i - 1]
    p = in_out(t / SWAP)
    if style == "fade":
        # The old scene keeps moving while the new one, already moving too, comes up through it.
        draw(canvas, before, t_before, spec)
        canvas.saveLayerAlpha(None, int(255 * p))
        draw(canvas, now, t, spec)
        canvas.restore()
    elif now["type"] in DARK or before["type"] in DARK or i % 2 == 0:
        # A bar sweeps up over the old scene, then off the top to show the new one.
        bar = spec["colors"]["accent"]
        if p < 0.5:
            draw(canvas, before, t_before, spec)
            canvas.drawRect(skia.Rect.MakeXYWH(0, H * (1 - p * 2), W, H), skia.Paint(Color=colour(bar)))
        else:
            draw(canvas, now, t, spec)
            canvas.drawRect(skia.Rect.MakeXYWH(0, 0, W, H * (1 - (p - 0.5) * 2)), skia.Paint(Color=colour(bar)))
    else:
        # The new scene pushes the old one out to the left.
        canvas.save()
        canvas.translate(-W * p, 0)
        draw(canvas, before, t_before, spec)
        canvas.restore()
        canvas.save()
        canvas.translate(W * (1 - p), 0)
        draw(canvas, now, t, spec)
        canvas.restore()


def pauses(clip, least=0.25):
    """Quiet gaps in a voice clip, as (start, end) seconds. Good places to cut to the next scene."""
    width = int(RATE * 0.03)
    level = np.convolve(np.abs(clip), np.ones(width) / width, "same")
    quiet = level < 0.06 * (level.max() or 1)
    found, start = [], None
    for n in np.flatnonzero(np.diff(np.concatenate([[0], quiet.astype(np.int8), [0]]))):
        if start is None:
            start = n
        else:
            if (n - start) / RATE >= least and start > 0 and n < len(clip):
                found.append((round(start / RATE, 2), round(n / RATE, 2)))
            start = None
    return found


def speak_clip(text, voice_name, spec, ffmpeg, path_stem, effect):
    """One spoken line as a trimmed sound clip."""
    voice_id = voice_tool.resolve(voice_name)
    for word, sound in (spec.get("say_as") or {}).items():         # respell names the voice reads wrongly
        text = re.sub(rf"\b{re.escape(word)}\b", sound, text)
    path = path_stem + (".wav" if voice_id.startswith("kokoro:") else ".mp3")
    asyncio.run(voice_tool.speak(text, voice_id, spec.get("rate", "+0%"), "+0Hz", path, None))
    if effect == "deep":
        voice_tool.deepen(path)
    clip = decode(ffmpeg, path)
    loud = np.nonzero(np.abs(clip) > 0.01)[0]
    return clip[:loud[-1] + int(RATE * 0.05)] if len(loud) else clip


# How the picture is encoded. Drafts are half size, up to 30 fps and use quicker settings.
FULL = {"scale": 1.0, "x264": ["-preset", "veryfast", "-crf", "15"]}
DRAFT = {"scale": 0.5, "x264": ["-preset", "superfast", "-crf", "24"]}


def render_chunk(job):
    """Draw frames first..last-1 and encode them to one small video file. Runs in a worker process.

    Everything needed is inside job, because a worker starts empty and shares nothing with main().
    """
    spec, starts, total, fps, look, ffmpeg, first, last, path = job
    w, h = (round(n * look["scale"] / 2) * 2 for n in (W, H))      # the encoder needs even sizes
    surface = skia.Surface(w, h)
    canvas = surface.getCanvas()
    canvas.scale(w / W, h / H)                                     # scenes always draw at W x H
    pixels = skia.Pixmap()
    surface.peekPixels(pixels)                         # the surface's own memory, read with no copy or convert
    order = "bgra" if pixels.colorType() == skia.kBGRA_8888_ColorType else "rgba"
    enc = subprocess.Popen(
        [ffmpeg, "-y", "-v", "error",
         "-f", "rawvideo", "-pix_fmt", order, "-s", f"{w}x{h}", "-r", str(fps), "-i", "-",
         "-c:v", "libx264", *look["x264"], "-threads", "2", "-pix_fmt", "yuv420p", path],
        stdin=subprocess.PIPE)
    try:
        for n in range(first, last):
            T = n / fps
            canvas.clear(skia.ColorWHITE)
            frame(canvas, spec, starts, T)
            if T > total - 0.45:                       # fade to the dark colour at the very end
                canvas.drawRect(skia.Rect.MakeWH(W, H),
                                skia.Paint(Color=colour(spec["colors"]["ink"], (T - (total - 0.45)) / 0.45)))
            enc.stdin.write(memoryview(pixels))
        enc.stdin.close()
    except OSError:                                    # ffmpeg stopped early; its exit code says so below
        pass
    except BaseException:
        enc.kill()
        raise
    if enc.wait() != 0:
        raise RuntimeError("ffmpeg failed while encoding.")
    return path


def render_picture(spec, starts, total, fps, look, ffmpeg, work):
    """Draw and encode the whole picture, no sound. Returns (list file for ffmpeg's concat, frame count).

    A frame depends only on its time, so the video is cut into chunks of about two seconds and
    several processes work on them at once. Set REELKIT_WORKERS to choose how many.
    """
    count = int(total * fps)
    size = max(1, fps * 2)
    jobs = [(spec, starts, total, fps, look, ffmpeg, first, min(first + size, count),
             os.path.join(work, f"chunk{k:04d}.mp4")) for k, first in enumerate(range(0, count, size))]
    workers = int(os.environ.get("REELKIT_WORKERS", 0)) or min(8, max(1, (os.cpu_count() or 2) - 2))
    workers = min(workers, len(jobs))
    if workers < 2:
        paths = [render_chunk(job) for job in jobs]
    else:                                              # "spawn" behaves the same on Windows, macOS and Linux
        with multiprocessing.get_context("spawn").Pool(workers) as pool:
            paths = list(pool.imap(render_chunk, jobs))
    listing = os.path.join(work, "chunks.txt")
    with open(listing, "w", encoding="utf-8") as f:
        f.writelines(f"file '{os.path.basename(path)}'\n" for path in paths)
    return listing, count


def main():
    p = argparse.ArgumentParser(description="Make an animated ad reel from a spec file.")
    p.add_argument("--spec", required=True)
    p.add_argument("--out", default="reel.mp4")
    p.add_argument("--stills", metavar="SHEET.png", help="save one frame per scene as a storyboard, no video")
    p.add_argument("--draft", action="store_true", help="quick preview: half size, up to 30 fps")
    a = p.parse_args()

    with open(a.spec, encoding="utf-8") as f:
        spec = json.load(f)
    base = os.path.dirname(os.path.abspath(a.spec))
    spec.setdefault("colors", {})
    for name, default in (("paper", "#F4F1EA"), ("ink", "#14213D"), ("accent", "#B8935A")):
        spec["colors"].setdefault(name, default)
    look = DRAFT if a.draft else FULL
    fps = min(30, int(spec.get("fps", 60))) if a.draft else int(spec.get("fps", 60))
    scenes = spec["scenes"]
    out = os.path.abspath(a.out)
    if not a.stills and not os.path.isdir(os.path.dirname(out)):
        sys.exit(f"The folder for the video does not exist: {os.path.dirname(out)}")
    if spec.get("music", "none") not in music.STYLES:
        sys.exit(f"Unknown music '{spec['music']}'. Use one of: {', '.join(music.STYLES)}")
    for n, scene in enumerate(scenes):
        if scene.get("type") not in SCENES:
            sys.exit(f"Scene {n + 1}: unknown type '{scene.get('type')}'. Use one of: {', '.join(SCENES)}")
        scene["images"] = [os.path.normpath(os.path.join(base, x)) for x in scene.get("images", [])]
        for path in scene["images"]:
            if not os.path.isfile(path):
                sys.exit(f"Scene {n + 1}: picture not found: {path}")
        if scene.get("figure"):
            scene["figure"] = os.path.normpath(os.path.join(base, scene["figure"]))

    ffmpeg = quick_video.find_tool("ffmpeg")
    with tempfile.TemporaryDirectory() as work:
        # 1. Voice first: how long each line takes decides how long each scene lasts.
        effect = spec.get("voice_fx")
        voices = []
        for n, scene in enumerate(scenes):
            say = (scene.get("say") or "").strip()
            if not say or a.stills:
                voices.append(np.zeros(0, dtype=np.float32))
                continue
            voices.append(speak_clip(say, scene.get("voice", spec.get("voice", voice_tool.DEFAULT)), spec, ffmpeg,
                                     os.path.join(work, f"v{n:02d}"), scene.get("voice_fx", effect)))

        # A narration is one voice running across the scenes. It does not change how long they last,
        # so its length and pauses are printed: set each scene's "length" to cut on a pause.
        told = np.zeros(0, dtype=np.float32)
        told_at = float(spec.get("narration_at", VOICE_IN))
        if (spec.get("narration") or "").strip():
            told = speak_clip(spec["narration"].strip(), spec.get("voice", voice_tool.DEFAULT), spec, ffmpeg,
                              os.path.join(work, "narration"), effect)
            gaps = ", ".join(f"{told_at + s:.2f} to {told_at + e:.2f}" for s, e in pauses(told)) or "none"
            print(f"narration: starts {told_at:.2f} s, ends {told_at + len(told) / RATE:.2f} s, pauses at {gaps}")

        starts, at = [], 0.0
        for n, scene in enumerate(scenes):
            starts.append(at)
            need = VOICE_IN + len(voices[n]) / RATE + 0.4 if len(voices[n]) else 0.0
            long = max(float(scene["length"]), need) if scene.get("length") else max(MIN_LENGTH[scene["type"]], need)
            scene["length"] = long                     # scenes may pace themselves across their real length
            if len(voices[n]):
                scene.setdefault("talk", [[VOICE_IN, VOICE_IN + len(voices[n]) / RATE]])
            at += long
        total = at + (0.0 if scenes[-1]["type"] in FILM else 0.6)
        if len(told) and told_at + len(told) / RATE > total:
            print(f"warning: the narration runs {told_at + len(told) / RATE - total:.1f} s past the end of the video.")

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

        # 2. Sound: voice, effects on the action, and music turned down under the voice.
        track = np.zeros(int(total * RATE) + RATE, dtype=np.float32)
        spoken = np.zeros_like(track)                  # the voice alone, so music ducks for words, not for effects
        peak = max((float(np.abs(v).max()) for v in voices + [told] if len(v)), default=1.0) or 1.0
        captions = []
        if len(told):
            add(spoken, told * (0.85 / peak), told_at)
            captions.append((told_at, min(total, told_at + len(told) / RATE), spec["narration"].strip()))
        for n, scene in enumerate(scenes):
            if len(voices[n]):
                add(spoken, voices[n] * (0.85 / peak), starts[n] + VOICE_IN)
                captions.append((starts[n] + VOICE_IN, starts[n] + VOICE_IN + len(voices[n]) / RATE, scene["say"]))
            if n and swap_style(scene, spec) != "fade":
                add(track, whoosh(), starts[n] - 0.05)
            kind = scene["type"]
            pictures = scene.get("images", [])
            if kind == "hook":
                for k in range(max(0, len(pictures) - 1)):
                    add(track, pop(520 + k * 45) * 0.7, starts[n] + k * 0.17)
                add(track, thump() * 0.7, starts[n] + max(0, len(pictures) - 1) * 0.17)
            elif kind in ("fan", "grid", "strips"):
                for k in range(min(4, len(pictures))):
                    add(track, pop(560 + k * 70), starts[n] + 0.25 + k * 0.1)
            elif kind == "card":
                add(track, pop(600), starts[n] + 0.4)
            elif kind == "brand":
                add(track, thump(), starts[n] + SWAP * 0.5)
            elif kind == "cta":
                add(track, pop(760), starts[n] + 1.2)
            elif kind == "price":
                add(track, pop(640), starts[n] + 0.8)
                add(track, ding(), starts[n] + 1.2)
            elif kind == "countdown":
                for k in range(int(scene.get("count", 3))):
                    add(track, tick(high=k == int(scene.get("count", 3)) - 1), starts[n] + 0.3 + k * float(scene.get("beat", 1.0)))
            elif kind == "steps":
                for k in range(min(4, len(scene.get("steps", [])))):
                    add(track, pop(560 + k * 60), starts[n] + 0.55 + k * 0.55)
            elif kind == "punch":
                for k in range(min(6, len((scene.get("headline") or "").split()))):
                    add(track, thump() * 0.6, starts[n] + 0.25 + k * 0.26)
            elif kind in ("stat", "quote", "compare", "zoom"):
                add(track, pop(600), starts[n] + 0.5)
            elif kind == "fall":
                add(track, wind(scene["length"] + 1.0), max(0.0, starts[n] - 0.1))
        size = int(total * RATE)
        track, spoken = track[:size] + spoken[:size], spoken[:size]
        if spec.get("music_file"):                     # a real song: its strongest part, or from "music_start"
            import song
            where = spec["music_file"]
            if not song.is_link(where):
                where = os.path.normpath(os.path.join(base, where))
            bed, begin = song.cut(song.load(where), size / RATE, spec.get("music_start"))
            print(f"song: using {size / RATE:.1f} s starting at {begin:.1f} s")
        else:
            bed = music.bed(size / RATE, spec.get("music", "none"), seed=int(spec.get("music_seed", 0)), bpm=spec.get("music_bpm"))
        mix = music.mixdown(track, music.duck(bed, spoken), float(spec.get("music_level", 0.3)))
        fade = int(RATE * 0.8)
        mix[-fade:] *= np.linspace(1, 0, fade, dtype=np.float32)[:, None]      # the music leaves with the picture
        sound = os.path.join(work, "sound.raw")
        (np.clip(mix, -1, 1) * 32767).astype(np.int16).tofile(sound)

        # 3. Picture: draw and encode it in chunks, then join the chunks and add the sound.
        listing, count = render_picture(spec, starts, total, fps, look, ffmpeg, work)
        joined = subprocess.run(
            [ffmpeg, "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", listing,
             "-f", "s16le", "-ar", str(RATE), "-ac", "2", "-i", sound,
             "-map", "0:v", "-map", "1:a", "-c:v", "copy",
             "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart", out])
        if joined.returncode != 0:
            sys.exit("ffmpeg failed while joining the picture and the sound.")
        with open(os.path.splitext(out)[0] + ".srt", "w", encoding="utf-8") as f:
            for n, (start, end, line) in enumerate(captions):
                f.write(f"{n + 1}\n{quick_video.stamp(start)} --> {quick_video.stamp(end)}\n{line}\n\n")
    print(f"saved {out} ({total:.1f} s, {count} frames at {fps} fps, {len(scenes)} scenes)")
