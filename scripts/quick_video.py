"""Text in, narrated MP4 out. Part of the vaanichitra skill.

Speaks the text in the chosen voice, shows one picture with a slow zoom
(or a plain colour if no picture is given) and burns in captions timed
to the voice.

Usage:
  python quick_video.py --text "भारत का संविधान ..." --voice hindi-female --image page.jpg --out sample.mp4
  python quick_video.py --file script.txt --voice british-male --out clip.mp4
  python quick_video.py --text "Hello" --mode reel --caption-style yellow --out reel.mp4
  python quick_video.py --text "Hello" --mode all --out law.mp4     (law-youtube, law-short, law-reel)
  python quick_video.py --text "नमस्ते" --voice hindi-male --caption "Hello" --out sub.mp4
  python quick_video.py --file script.txt --image page.jpg --preview storyboard.png

Needs: ffmpeg, and pip install edge-tts pillow.
"""
import argparse
import asyncio
import glob
import os
import re
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import storyboard  # noqa: E402
import voice as voice_tool  # noqa: E402

# Where the video will be posted. "limit" is the longest length in seconds the platform takes,
# "best" the length that tends to do well. "lift" raises captions above the app's own buttons.
MODES = {
    "reel": {"name": "Instagram Reel", "vertical": True, "limit": 180, "best": 90, "lift": 64},
    "short": {"name": "YouTube Short", "vertical": True, "limit": 180, "best": 60, "lift": 64},
    "youtube": {"name": "YouTube video", "vertical": False, "limit": None, "best": None, "lift": None},
}

# Caption looks. Colours are written &HAABBGGRR (alpha, blue, green, red), the subtitle format's order.
# "scale" multiplies the normal caption size.
STYLES = {
    "clean": {"scale": 1.0, "look": "PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,BorderStyle=1,Outline=2,Shadow=1"},
    "box": {"scale": 0.95, "look": "PrimaryColour=&H00FFFFFF,OutlineColour=&H70000000,BorderStyle=3,Outline=3,Shadow=0"},
    "yellow": {"scale": 1.1, "look": "PrimaryColour=&H0000E6FF,OutlineColour=&H00000000,BorderStyle=1,Outline=3,Shadow=1"},
    "big": {"scale": 1.4, "look": "PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,BorderStyle=1,Outline=3,Shadow=2"},
    "gold": {"scale": 1.1, "look": "PrimaryColour=&H0078C2E0,OutlineColour=&H00000000,BorderStyle=1,Outline=2,Shadow=1"},
    "soft": {"scale": 0.9, "look": "PrimaryColour=&H00F2F2F2,OutlineColour=&H00303030,BorderStyle=1,Outline=1,Shadow=0"},
}

SENTENCE_END = re.compile(r"(?<=[\u0964.!?])\s+")


def find_tool(name):
    """Find ffmpeg or ffprobe on PATH, or in the winget install folder."""
    found = shutil.which(name)
    if found:
        return found
    base = os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\WinGet\Packages")
    hits = glob.glob(os.path.join(base, "Gyan.FFmpeg*", "*", "bin", name + ".exe"))
    if hits:
        return hits[0]
    sys.exit(f"{name} was not found. Install ffmpeg first.")


def audio_seconds(ffprobe, path):
    out = subprocess.run(
        [ffprobe, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
        capture_output=True, text=True, check=True,
    ).stdout.strip()
    return float(out)


def sentences(text):
    return [x.strip() for x in SENTENCE_END.split(text.strip()) if x.strip()]


def stamp(seconds):
    ms = max(0, round(seconds * 1000))
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def write_even_srt(path, lines, start, end):
    """Captions that are not the spoken words: share the time out by how long each line is."""
    total = sum(len(x) for x in lines) or 1
    at = start
    with open(path, "w", encoding="utf-8") as f:
        for i, line in enumerate(lines):
            span = (end - start) * len(line) / total
            f.write(f"{i + 1}\n{stamp(at)} --> {stamp(at + span)}\n{line}\n\n")
            at += span


def caption_font(text):
    """Indian scripts need Nirmala UI. Everything else, Urdu included, is in Segoe UI."""
    return "Nirmala UI" if re.search(r"[\u0900-\u0D7F]", text) else "Segoe UI"


def run_all_modes():
    """--mode all: run this script once per mode, naming each file after its mode."""
    args = sys.argv[1:]
    at = args.index("--mode")
    out = args[args.index("--out") + 1] if "--out" in args else "quick_video.mp4"
    stem, ext = os.path.splitext(out)
    for mode in ("youtube", "short", "reel"):
        new = list(args)
        new[at + 1] = mode
        if "--out" in new:
            new[new.index("--out") + 1] = f"{stem}-{mode}{ext}"
        else:
            new += ["--out", f"{stem}-{mode}{ext}"]
        if "--preview" in new:
            pstem, pext = os.path.splitext(new[new.index("--preview") + 1])
            new[new.index("--preview") + 1] = f"{pstem}-{mode}{pext}"
        if subprocess.run([sys.executable, os.path.abspath(__file__), *new]).returncode != 0:
            sys.exit(f"The {mode} version failed.")


def main():
    p = argparse.ArgumentParser(description="Make a short narrated video from text.")
    p.add_argument("--text")
    p.add_argument("--file", help="UTF-8 text file to read instead of --text")
    p.add_argument("--voice", default=voice_tool.DEFAULT)
    p.add_argument("--rate", default="+0%")
    p.add_argument("--image", help="picture to show; a plain colour is used if left out")
    p.add_argument("--color", default="0x14213d", help="background colour when there is no picture")
    p.add_argument("--vertical", action="store_true", help="1080x1920 for Shorts and Reels")
    p.add_argument("--mode", choices=sorted(MODES) + ["all"],
                   help="where it will be posted: reel, short, youtube, or all for one file each")
    p.add_argument("--fps", type=int, default=30, choices=[24, 25, 30, 50, 60], help="frames per second")
    p.add_argument("--caption-style", choices=sorted(STYLES), default="clean")
    p.add_argument("--caption", help="show this text as captions instead of the spoken words, "
                                     "for example English captions under a Hindi voice")
    p.add_argument("--no-captions", action="store_true")
    p.add_argument("--out", default="quick_video.mp4")
    p.add_argument("--srt-out", help="also save the captions to this .srt file")
    p.add_argument("--preview", metavar="SHEET.png",
                   help="do not render; save one still per sentence as a storyboard image")
    p.add_argument("--stills", metavar="FOLDER",
                   help="do not render; save one still per sentence into this folder")
    a = p.parse_args()

    if a.mode == "all":
        return run_all_modes()
    mode = MODES.get(a.mode)
    if mode:
        a.vertical = mode["vertical"]

    text = a.text
    if a.file:
        with open(a.file, encoding="utf-8") as f:
            text = f.read()
    if not text or not text.strip():
        sys.exit("Give --text or --file.")
    if a.image and not os.path.isfile(a.image):
        sys.exit(f"Picture not found: {a.image}")

    ffmpeg, ffprobe = find_tool("ffmpeg"), find_tool("ffprobe")
    voice_id = voice_tool.resolve(a.voice)
    shown = a.caption.strip() if a.caption else text.strip()
    font = caption_font(shown)
    w, h = (1080, 1920) if a.vertical else (1920, 1080)
    out = os.path.abspath(a.out)
    still_only = bool(a.preview or a.stills)

    with tempfile.TemporaryDirectory() as work:
        # Short fixed names inside the work folder keep the ffmpeg filter free of Windows path escaping.
        srt = os.path.join(work, "subs.srt")
        if still_only:
            # No voice is made for a preview: each caption gets a 2 second slot so it can be photographed.
            lines = sentences(shown)
            write_even_srt(srt, lines, 0, len(lines) * 2)
            length = len(lines) * 2
        else:
            asyncio.run(voice_tool.speak(text.strip(), voice_id, a.rate, "+0Hz",
                                         os.path.join(work, "voice.mp3"), srt))
            spoken = audio_seconds(ffprobe, os.path.join(work, "voice.mp3"))
            length = spoken + 0.6
            if a.caption:
                write_even_srt(srt, sentences(shown), 0.1, spoken)

        if a.image:
            pic = "pic" + os.path.splitext(a.image)[1].lower()
            shutil.copyfile(a.image, os.path.join(work, pic))
            fw, fh = (w - 120, int(h * 0.56)) if a.vertical else (int(w * 0.47), int(h * 0.64))
            fw, fh = fw // 2 * 2, fh // 2 * 2
            top = int(h * 0.08) if a.vertical else 60
            inputs = ["-loop", "1", "-framerate", str(a.fps), "-i", pic]
            graph = (
                f"[0:v]split[a][b];"
                f"[a]scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},"
                f"gblur=sigma=30,eq=brightness=-0.35[bg];"
                f"[b]scale={fw * 2}:{fh * 2}:force_original_aspect_ratio=increase,crop={fw * 2}:{fh * 2},"
                f"zoompan=z='min(1+{0.012 / a.fps:.6f}*on,1.12)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
                f":d=1:s={fw}x{fh}:fps={a.fps}[fg];"
                f"[bg][fg]overlay=(W-w)/2:{top}"
            )
        else:
            inputs = ["-f", "lavfi", "-i", f"color=c={a.color}:s={w}x{h}:r={a.fps}"]
            graph = "[0:v]vignette=PI/5"

        if not a.no_captions:
            # Caption sizes and margins are in subtitle units (a 384x288 canvas), not pixels.
            size, margin = (11, 42) if a.vertical else (22, 40)
            if mode and mode["lift"]:
                margin = mode["lift"]
            # With no picture the words are the picture, so they sit in the middle (10), else at the bottom (2).
            align = 2 if a.image else 10
            if not a.image:
                size = 13 if a.vertical else 26
            style = STYLES[a.caption_style]
            size = round(size * style["scale"])
            graph += (
                f",subtitles=subs.srt:force_style='FontName={font},FontSize={size},Bold=1,"
                f"{style['look']},Alignment={align},MarginV={margin},MarginL=12,MarginR=12'"
            )
        graph += "[v]"

        if still_only:
            stills = []
            folder = os.path.abspath(a.stills) if a.stills else work
            os.makedirs(folder, exist_ok=True)
            for i in range(len(lines)):
                still = os.path.join(folder, f"still{i + 1:02d}.png")
                shot = subprocess.run(
                    [ffmpeg, "-y", "-v", "error", *inputs, "-filter_complex", graph, "-map", "[v]",
                     "-ss", str(i * 2 + 1), "-frames:v", "1", still],
                    cwd=work, capture_output=True, text=True)
                if shot.returncode != 0:
                    sys.exit("ffmpeg failed:\n" + shot.stderr[-1500:])
                stills.append(still)
            if a.preview:
                sheet = os.path.abspath(a.preview)
                storyboard.build(stills, sheet)
                print(f"saved storyboard {sheet} ({len(stills)} scenes). Nothing was rendered.")
            else:
                print(f"saved {len(stills)} stills in {folder}. Nothing was rendered.")
            return

        cmd = [ffmpeg, "-y", "-v", "error", *inputs, "-i", "voice.mp3",
               "-filter_complex", graph, "-map", "[v]", "-map", "1:a",
               "-af", "apad=pad_dur=0.6", "-t", f"{length:.2f}",
               "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-r", str(a.fps),
               "-c:a", "aac", "-ac", "2", "-ar", "48000", "-b:a", "128k", "-movflags", "+faststart", out]
        done = subprocess.run(cmd, cwd=work, capture_output=True, text=True)
        if done.returncode != 0:
            sys.exit("ffmpeg failed:\n" + done.stderr[-1500:])
        if a.srt_out:
            shutil.copyfile(srt, os.path.abspath(a.srt_out))

    label = f", {mode['name']}" if mode else ""
    print(f"saved {out} ({length:.1f} s, {w}x{h}{label})")
    if mode and mode["limit"] and length > mode["limit"]:
        print(f"WARNING: {mode['name']} takes at most {mode['limit']} s. This is {length:.0f} s. Shorten the script.")
    elif mode and mode["best"] and length > mode["best"]:
        print(f"note: a {mode['name']} does best under {mode['best']} s. This is {length:.0f} s.")


if __name__ == "__main__":
    main()
