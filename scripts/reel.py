"""Animated video from one spec file. Part of the vaanichitra skill.

Draws every frame itself: ad scenes (cards, price tags, reviews, countdowns), lesson scenes
(flowcharts, tables, timelines, a cartoon teacher) and film scenes (a moving camera over
paintings and photos, with feathers, embers and light). Voice comes from voice.py, music
and sound effects are made in code.

Usage:
  python reel.py --spec video.json --stills storyboard.png     (one frame per scene, no video)
  python reel.py --spec video.json --draft --out draft.mp4     (half size, quick)
  python reel.py --spec video.json --out video.mp4
  python reel.py --spec video.json --format wide --out wide.mp4   (tall, wide, square, portrait or 1280x720)

video.json:
  {
    "format": "tall", "fps": 60, "voice": "kokoro-american-female", "music": "luxury",
    "colors": {"paper": "#F4F1EA", "ink": "#14213D", "accent": "#B8935A"},
    "scenes": [
      {"type": "hook",  "images": [...], "kicker": "...", "headline": "...", "say": "...", "marquee": "..."},
      {"type": "price", "images": [a], "price": "Rs 1,499", "old_price": "Rs 1,999", "badge": "-25%"},
      {"type": "brand", "name": "YOUR BRAND", "sub": "TAGLINE", "line": "City, Country", "say": "..."},
      {"type": "cta",   "images": [...], "headline": "...", "pill": "Message us today", "say": "..."}
    ]
  }
Picture paths are relative to the spec file. SKILL.md lists every scene type and key;
examples/ad.json and examples/icarus/icarus.json are complete specs.

Needs: ffmpeg, and pip install -r requirements.txt.

The engine itself lives in the reelkit folder next to this file.
"""
import os
import sys

import json

SHAPES = {"tall": "1080x1920", "reel": "1080x1920", "short": "1080x1920", "wide": "1920x1080",
          "youtube": "1920x1080", "square": "1080x1080", "portrait": "1080x1350"}


def choose_shape():
    """The frame size is fixed when the engine loads, so read "format" from the spec (or --format) first."""
    args, shape = sys.argv[1:], None
    for n, arg in enumerate(args):
        if arg == "--format" and n + 1 < len(args):
            shape = args[n + 1]
            del sys.argv[n + 1:n + 3]
            break
        if arg.startswith("--format="):
            shape = arg.split("=", 1)[1]
            del sys.argv[n + 1]
            break
    if shape is None:
        for n, arg in enumerate(args):
            path = args[n + 1] if arg == "--spec" and n + 1 < len(args) else arg[7:] if arg.startswith("--spec=") else None
            if path and os.path.isfile(path):
                try:
                    with open(path, encoding="utf-8-sig") as f:
                        shape = json.load(f).get("format")
                except (OSError, ValueError):
                    pass
    if shape:
        size = SHAPES.get(str(shape).lower(), str(shape).lower())
        if not all(part.isdigit() for part in size.split("x")) or size.count("x") != 1:
            sys.exit(f"Unknown format '{shape}'. Use one of: {', '.join(SHAPES)}, or a size such as 1080x1350.")
        os.environ["REELKIT_SIZE"] = size


sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
choose_shape()
from reelkit.render import main  # noqa: E402

if __name__ == "__main__":
    main()
