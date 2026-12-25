"""Note to video. Part of the vaanichitra skill.

Two steps, with the script writing in between left to Claude:

  1. extract   read one topic out of a Markdown or Obsidian note: clean text,
               the sub-headings, and the pictures the note embeds.
  2. build     turn a scenes file into one MP4. Scenes render side by side,
               then are joined without re-encoding.

Usage:
  python note_video.py extract --note "Indian Law.md" --topic "Overview" --out topic.json
  python note_video.py build --scenes scenes.json --out overview.mp4
  python note_video.py build --scenes scenes.json --preview storyboard.png

scenes.json:
  {
    "voice": "hindi-female",          any name from voice.py --list
    "mode": "youtube",                youtube, short or reel
    "caption_style": "clean",         clean, box, yellow, big or soft
    "rate": "+0%",
    "fps": 30,                        30 or 60
    "scenes": [
      {"text": "spoken words", "image": "C:/path/pic.jpg"},
      {"text": "spoken words", "caption": "different words on screen", "image": "..."}
    ]
  }
Any of voice, caption_style and rate may also be set on a single scene.

Needs: ffmpeg, and pip install edge-tts pillow.
"""
import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import unicodedata
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import quick_video  # noqa: E402
import storyboard  # noqa: E402
import voice as voice_tool  # noqa: E402

PICTURE_TYPES = (".jpg", ".jpeg", ".png", ".webp", ".bmp")


# ---------- extract ----------

def find_vault(note):
    """Walk up from the note to the folder that holds .obsidian. Fall back to the note's own folder."""
    folder = os.path.dirname(os.path.abspath(note))
    here = folder
    while True:
        if os.path.isdir(os.path.join(here, ".obsidian")):
            return here
        up = os.path.dirname(here)
        if up == here:
            return folder
        here = up


def same_name(name):
    """Obsidian ignores capitals in links, and macOS may store accents differently. Compare like it does."""
    return unicodedata.normalize("NFC", name).casefold()


def find_picture(name, vault, note_folder):
    for start in (note_folder, vault):
        direct = os.path.join(start, name)
        if os.path.isfile(direct):
            return direct
    want = same_name(os.path.basename(name))
    for root, dirs, files in os.walk(vault):
        dirs[:] = sorted(d for d in dirs if not d.startswith("."))
        for file in sorted(files):
            if same_name(file) == want:
                return os.path.join(root, file)
    return None


def heading_of(line):
    m = re.match(r"^(#{1,6})\s+(.*\S)\s*$", line)
    return (len(m.group(1)), m.group(2)) if m else None


def plain(text):
    """Strip Markdown marks so the words read as plain sentences."""
    text = re.sub(r"!\[\[[^\]]*\]\]|!\[[^\]]*\]\([^)]*\)", "", text)
    text = re.sub(r"\[\[([^\]|]*\|)?([^\]]*)\]\]", lambda m: m.group(2).lstrip("#"), text)
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"[*_`~]{1,3}", "", text)
    text = re.sub(r"<[^>]+>", "", text)
    return text.replace("\\|", "|").strip()


def extract(note, topic):
    with open(note, encoding="utf-8-sig") as f:
        lines = f.read().splitlines()

    start, level, title = None, 0, None
    if topic:
        want = topic.strip().lower()
        for i, line in enumerate(lines):
            head = heading_of(line)
            if head and want in re.sub(r"^\d+[.)]\s*", "", head[1]).lower():
                start, level, title = i + 1, head[0], head[1]
                break
        if start is None:
            names = [heading_of(x)[1] for x in lines if heading_of(x) and heading_of(x)[0] <= 2]
            sys.exit(f"No heading contains '{topic}'. Headings in this note:\n  " + "\n  ".join(names))
        end = len(lines)
        for i in range(start, len(lines)):
            head = heading_of(lines[i])
            if head and head[0] <= level:
                end = i
                break
        body = lines[start:end]
    else:
        body, title = lines, os.path.splitext(os.path.basename(note))[0]

    vault, note_folder = find_vault(note), os.path.dirname(os.path.abspath(note))
    sections, pictures, diagrams = [], [], 0
    current = {"heading": title, "text": []}
    in_code, in_front = False, False
    for n, line in enumerate(body):
        if n == 0 and not topic and line.strip() == "---":
            in_front = True
            continue
        if in_front:
            in_front = line.strip() != "---"
            continue
        if line.strip().startswith("```"):
            if not in_code and "mermaid" in line:
                diagrams += 1
            in_code = not in_code
            continue
        if in_code:
            continue
        head = heading_of(line)
        if head:
            sections.append(current)
            current = {"heading": plain(head[1]), "text": []}
            continue
        for name in re.findall(r"!\[\[([^\]|]+)", line) + re.findall(r"!\[[^\]]*\]\(([^)]+)\)", line):
            if name.lower().endswith(PICTURE_TYPES):
                path = find_picture(name.strip(), vault, note_folder)
                pictures.append({"file": os.path.basename(name), "path": path, "under": current["heading"]})
        if re.match(r"^\s*\|", line):
            cells = [plain(c) for c in line.strip().strip("|").split("|")]
            if all(re.fullmatch(r":?-{2,}:?", c.replace(" ", "")) for c in cells if c):
                continue
            row = " | ".join(c for c in cells if c)
            if row:
                current["text"].append(row)
            continue
        clean = plain(re.sub(r"^\s*([-*+]|\d+[.)])\s+(\[.\]\s+)?", "", line))
        clean = re.sub(r"^>\s*", "", clean)
        if clean and not re.fullmatch(r"(#\w+\s*)+", clean) and not re.fullmatch(r"-{3,}", clean):
            current["text"].append(clean)
    sections.append(current)
    sections = [{"heading": s["heading"], "text": "\n".join(s["text"])} for s in sections if s["text"]]
    words = sum(len(s["text"].split()) for s in sections)
    return {
        "note": os.path.abspath(note),
        "topic": plain(title),
        "words": words,
        "read_aloud_minutes": round(words / 150, 1),
        "diagrams_skipped": diagrams,
        "pictures": pictures,
        "sections": sections,
    }


# ---------- build ----------

def scene_args(spec, scene, out, extra):
    args = [sys.executable, os.path.join(HERE, "quick_video.py"),
            "--text=" + scene["text"],                 # joined with =, so words starting with a dash are safe
            "--voice", scene.get("voice", spec.get("voice", "indian-male")),
            "--rate=" + scene.get("rate", spec.get("rate", "+0%")),
            "--caption-style", scene.get("caption_style", spec.get("caption_style", "clean")),
            "--out", out]
    if spec.get("mode"):
        args += ["--mode", spec["mode"]]
    if spec.get("fps"):
        args += ["--fps", str(spec["fps"])]
    if scene.get("image"):
        args += ["--image", scene["image"]]
    if scene.get("caption"):
        args += ["--caption=" + scene["caption"]]
    return args + extra


def run(args):
    env = dict(os.environ, PYTHONUTF8="1")
    done = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
    if done.returncode != 0:
        raise RuntimeError((done.stderr or done.stdout)[-1200:])
    return done.stdout


def shift_srt(path, offset, first_number):
    """Read one scene's captions and move them `offset` seconds later."""
    with open(path, encoding="utf-8") as f:
        blocks = [b for b in f.read().strip().split("\n\n") if "-->" in b]

    def move(m):
        h, mi, s, ms = (int(x) for x in m.groups())
        return quick_video.stamp(h * 3600 + mi * 60 + s + ms / 1000 + offset)

    out = []
    for i, block in enumerate(blocks):
        rows = block.splitlines()
        times = re.sub(r"(\d+):(\d+):(\d+),(\d+)", move, rows[1])
        out.append(f"{first_number + i}\n{times}\n" + "\n".join(rows[2:]))
    return out


def build(spec_path, out, preview, workers):
    with open(spec_path, encoding="utf-8-sig") as f:
        spec = json.load(f)
    scenes = spec.get("scenes") or []
    if not scenes:
        sys.exit("The scenes file has no scenes.")
    base = os.path.dirname(os.path.abspath(spec_path))
    for i, scene in enumerate(scenes):
        if not scene.get("text", "").strip():
            sys.exit(f"Scene {i + 1} has no text.")
        if scene.get("image"):
            scene["image"] = os.path.normpath(os.path.join(base, scene["image"]))
            if not os.path.isfile(scene["image"]):
                sys.exit(f"Scene {i + 1}: picture not found: {scene['image']}")

    ffmpeg, ffprobe = quick_video.find_tool("ffmpeg"), quick_video.find_tool("ffprobe")
    with tempfile.TemporaryDirectory() as work:
        if preview:
            jobs = [scene_args(spec, s, os.path.join(work, "x.mp4"), ["--stills", os.path.join(work, f"s{i:03d}")])
                    for i, s in enumerate(scenes)]
        else:
            jobs = [scene_args(spec, s, os.path.join(work, f"s{i:03d}.mp4"),
                               ["--srt-out", os.path.join(work, f"s{i:03d}.srt")])
                    for i, s in enumerate(scenes)]
        with ThreadPoolExecutor(max_workers=workers) as pool:
            try:
                list(pool.map(run, jobs))
            except RuntimeError as err:
                sys.exit(f"A scene failed:\n{err}")

        if preview:
            stills = []
            for i in range(len(scenes)):
                folder = os.path.join(work, f"s{i:03d}")
                stills += [os.path.join(folder, x) for x in sorted(os.listdir(folder))]
            storyboard.build(stills, os.path.abspath(preview))
            print(f"saved storyboard {os.path.abspath(preview)} ({len(stills)} stills from {len(scenes)} scenes). "
                  "Nothing was rendered.")
            return

        captions, at = [], 0.0
        with open(os.path.join(work, "list.txt"), "w", encoding="utf-8") as f:
            for i in range(len(scenes)):
                f.write(f"file 's{i:03d}.mp4'\n")
                srt = os.path.join(work, f"s{i:03d}.srt")
                if os.path.isfile(srt):
                    captions += shift_srt(srt, at, len(captions) + 1)
                at += quick_video.audio_seconds(ffprobe, os.path.join(work, f"s{i:03d}.mp4"))
        out = os.path.abspath(out)
        done = subprocess.run(
            [ffmpeg, "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", "list.txt",
             "-c", "copy", "-movflags", "+faststart", out],
            cwd=work, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if done.returncode != 0:
            sys.exit("Joining the scenes failed:\n" + done.stderr[-1200:])
        srt_out = os.path.splitext(out)[0] + ".srt"
        with open(srt_out, "w", encoding="utf-8") as f:
            f.write("\n\n".join(captions) + "\n")
    print(f"saved {out} ({at:.1f} s, {len(scenes)} scenes) and {srt_out}")
    mode = quick_video.MODES.get(spec.get("mode"))
    if mode and mode["limit"] and at > mode["limit"]:
        print(f"WARNING: {mode['name']} takes at most {mode['limit']} s. This is {at:.0f} s.")


def main():
    voice_tool.utf8_output()
    p = argparse.ArgumentParser(description="Note to video: extract a topic, then build scenes into an MP4.")
    sub = p.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("extract", help="read one topic out of a note")
    e.add_argument("--note", required=True)
    e.add_argument("--topic", help="words from the heading; leave out for the whole note")
    e.add_argument("--out", help="save the result here instead of printing it")
    b = sub.add_parser("build", help="turn a scenes file into a video")
    b.add_argument("--scenes", required=True)
    b.add_argument("--out", default="note_video.mp4")
    b.add_argument("--preview", metavar="SHEET.png", help="storyboard only, nothing is rendered")
    b.add_argument("--workers", type=int, default=4, help="scenes rendered at the same time")
    a = p.parse_args()

    if a.cmd == "extract":
        data = extract(a.note, a.topic)
        text = json.dumps(data, ensure_ascii=False, indent=2)
        if a.out:
            with open(a.out, "w", encoding="utf-8") as f:
                f.write(text)
            print(f"saved {a.out}: '{data['topic']}', {data['words']} words "
                  f"(about {data['read_aloud_minutes']} min read aloud), {len(data['sections'])} sections, "
                  f"{len(data['pictures'])} pictures, {data['diagrams_skipped']} diagrams skipped")
        else:
            print(text)
    else:
        build(a.scenes, a.out, a.preview, a.workers)


if __name__ == "__main__":
    main()
