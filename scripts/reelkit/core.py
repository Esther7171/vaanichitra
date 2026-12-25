"""Sizes, timing, colours and easing shared by every part of the reel engine."""
import math
import os

import numpy as np
import skia

# Frame size. Set REELKIT_SIZE=1920x1080 before import for a wide video.
W, H = (int(n) for n in os.environ.get("REELKIT_SIZE", "1080x1920").lower().split("x"))
RATE = 48000          # sound samples per second
SWAP = 0.5            # seconds a transition takes
VOICE_IN = 0.35       # the voice waits this long after a scene starts
SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FONTS = os.path.join(os.path.dirname(SCRIPTS), "assets", "fonts")
WIN = os.path.join(os.environ.get("WINDIR", "C:/Windows"), "Fonts")
SAMPLING = skia.SamplingOptions(skia.FilterMode.kLinear, skia.MipmapMode.kNone)


def clamp(x, lo=0.0, hi=1.0):
    return lo if x < lo else hi if x > hi else x


def out_cubic(x):
    x = clamp(x)
    return 1 - (1 - x) ** 3


def in_out(x):
    x = clamp(x)
    return 4 * x ** 3 if x < 0.5 else 1 - (-2 * x + 2) ** 3 / 2


def out_back(x):
    x = clamp(x)
    return 1 + 2.70158 * (x - 1) ** 3 + 1.70158 * (x - 1) ** 2


def rgb(hex_colour):
    h = hex_colour.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def colour(hex_colour, alpha=1.0):
    r, g, b = rgb(hex_colour)
    return skia.Color(r, g, b, int(255 * clamp(alpha)))


def mix(a, b, t):
    ra, rb = rgb(a), rgb(b)
    return "#%02x%02x%02x" % tuple(round(ra[i] + (rb[i] - ra[i]) * t) for i in range(3))
