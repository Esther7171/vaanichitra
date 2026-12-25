"""Animated ad reel. Part of the vaanichitra skill.

Draws every frame itself: cards that pop, fan out and slide, headlines that come in
word by word, a moving background line, wipes and pushes between scenes, sound
effects, and a brand card with a call to action at the end. Voice comes from voice.py.

Usage:
  python reel.py --spec ad.json --out ad.mp4
  python reel.py --spec ad.json --stills storyboard.png     (one frame per scene, no video)

ad.json:
  {
    "fps": 60, "voice": "kokoro-american-female",
    "colors": {"paper": "#F4F1EA", "ink": "#14213D", "accent": "#B8935A"},
    "brand": "YOUR BRAND",
    "scenes": [
      {"type": "hook",   "images": [...], "kicker": "...", "headline": "...", "say": "...", "marquee": "..."},
      {"type": "fan",    "images": [a, b, c], ...},
      {"type": "strips", "images": [a, b, c], ...},
      {"type": "card",   "images": [a], ...},
      {"type": "grid",   "images": [a, b, c, d], ...},
      {"type": "brand",  "name": "YOUR BRAND", "sub": "TAGLINE", "line": "City, Country", "say": "..."},
      {"type": "cta",    "images": [...], "headline": "...", "pill": "WhatsApp +91 ...", "note": "...", "say": "..."}
    ]
  }
Picture paths are relative to the spec file.

Needs: ffmpeg, and pip install skia-python pillow numpy scipy (plus what voice.py needs).

The engine itself lives in the reelkit folder next to this file.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from reelkit.render import main  # noqa: E402

if __name__ == "__main__":
    main()
