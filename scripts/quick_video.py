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


def tool_places():
    """Folders where ffmpeg is often installed without being on PATH. Wildcards allowed."""
    if sys.platform == "win32":
        local = os.environ.get("LOCALAPPDATA", "")
        programs = os.environ.get("ProgramFiles", "C:/Program Files")
        return [
            os.path.join(local, "Microsoft", "WinGet", "Links"),
            os.path.join(local, "Microsoft", "WinGet", "Packages", "*FFmpeg*", "*", "bin"),
            os.path.join(programs, "WinGet", "Links"),
            os.path.join(programs, "ffmpeg*", "bin"),
            os.path.join(os.environ.get("ProgramData", "C:/ProgramData"), "chocolatey", "bin"),
            os.path.join(os.path.expanduser("~"), "scoop", "shims"),
            "C:/ffmpeg/bin",
        ]
    if sys.platform == "darwin":
        # Homebrew keeps ffmpeg-full (the one that can draw captions) off PATH, so it is looked for by name.
        return ["/opt/homebrew/opt/ffmpeg-full/bin", "/usr/local/opt/ffmpeg-full/bin",
                "/opt/homebrew/bin", "/usr/local/bin", "/opt/local/bin"]
    return ["/usr/bin", "/usr/local/bin", "/snap/bin", "/home/linuxbrew/.linuxbrew/bin",
            os.path.expanduser("~/.local/bin")]


def install_hint():
    if sys.platform == "win32":
        return "winget install Gyan.FFmpeg   (then open a new terminal)"
    if sys.platform == "darwin":
        return ("brew install ffmpeg-full   (the plain ffmpeg formula cannot draw captions)\n"
                '  export PATH="$(brew --prefix ffmpeg-full)/bin:$PATH"')
    return "sudo apt install ffmpeg   (or your system's own command: dnf, pacman, zypper)"


def find_tool(name):
    """Find ffmpeg or ffprobe: on PATH first, then in the usual install folders of this system."""
    found = shutil.which(name)
    if found:
        return found
    file = name + (".exe" if sys.platform == "win32" else "")
    for place in tool_places():
        hits = [x for x in glob.glob(os.path.join(place, file)) if os.path.isfile(x)]
        if hits:
            return max(hits, key=os.path.getmtime)     # the newest one if several versions are there
    sys.exit(f"{name} was not found. Install ffmpeg first:\n  {install_hint()}")


def ffmpeg_failed(message):
    """Stop with ffmpeg's own words, and explain the one failure that is about how it was built."""
    if "subtitles" in message and ("No such filter" in message or "Filter not found" in message):
        sys.exit("This ffmpeg was built without caption support (libass). Use --no-captions, or install a full build:\n  "
                 + install_hint())
    sys.exit("ffmpeg failed:\n" + message[-1500:])


def audio_seconds(ffprobe, path):
    out = subprocess.run(
        [ffprobe, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=True,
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


# First and last letter of each script, then its font on macOS and on Linux (the Noto fonts).
SCRIPT_FONTS = (
    ("\u0900", "\u097F", "Kohinoor Devanagari", "Noto Sans Devanagari"),      # Hindi, Marathi
    ("\u0980", "\u09FF", "Kohinoor Bangla", "Noto Sans Bengali"),
    ("\u0A00", "\u0A7F", "Gurmukhi MN", "Noto Sans Gurmukhi"),
    ("\u0A80", "\u0AFF", "Kohinoor Gujarati", "Noto Sans Gujarati"),
    ("\u0B00", "\u0B7F", "Oriya MN", "Noto Sans Oriya"),
    ("\u0B80", "\u0BFF", "Tamil MN", "Noto Sans Tamil"),
    ("\u0C00", "\u0C7F", "Kohinoor Telugu", "Noto Sans Telugu"),
    ("\u0C80", "\u0CFF", "Kannada MN", "Noto Sans Kannada"),
    ("\u0D00", "\u0D7F", "Malayalam MN", "Noto Sans Malayalam"),
    ("\u0600", "\u06FF", "Geeza Pro", "Noto Sans Arabic"),                    # Urdu
)


def caption_font(text):
    """The caption font for this text on this system. If it is not installed, libass picks another by itself."""
    if sys.platform == "win32":
        # Indian scripts need Nirmala UI. Everything else, Urdu included, is in Segoe UI.
        return "Nirmala UI" if re.search(r"[\u0900-\u0D7F]", text) else "Segoe UI"
    mac = sys.platform == "darwin"
    for first, last, mac_font, linux_font in SCRIPT_FONTS:
        if any(first <= ch <= last and ch not in "\u0964\u0965" for ch in text):   # the danda is shared by all
            return mac_font if mac else linux_font
    return "Helvetica Neue" if mac else "Noto Sans"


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
    voice_tool.utf8_output()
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
        with open(a.file, encoding="utf-8-sig") as f:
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
                    cwd=work, capture_output=True, text=True, encoding="utf-8", errors="replace")
                if shot.returncode != 0:
                    ffmpeg_failed(shot.stderr)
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
        done = subprocess.run(cmd, cwd=work, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if done.returncode != 0:
            ffmpeg_failed(done.stderr)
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
