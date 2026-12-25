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
"""
import argparse
import asyncio
import json
import math
import os
import re
import subprocess
import sys
import tempfile

import numpy as np
import skia
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import quick_video  # noqa: E402
import storyboard  # noqa: E402
import voice as voice_tool  # noqa: E402

W, H = 1080, 1920
RATE = 48000
SWAP = 0.5            # seconds a transition takes
VOICE_IN = 0.35       # the voice waits this long after a scene starts
FONTS = os.path.join(os.path.dirname(HERE), "assets", "fonts")
WIN = os.path.join(os.environ.get("WINDIR", "C:/Windows"), "Fonts")
SAMPLING = skia.SamplingOptions(skia.FilterMode.kLinear, skia.MipmapMode.kNone)


# ---------- small helpers ----------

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


# ---------- text ----------

def is_indic(text):
    return bool(re.search(r"[\u0900-\u0D7F]", text))


_fonts, _text = {}, {}


def font_for(role, size, text):
    """role is 'display' (headlines) or 'label' (small capitals, buttons)."""
    key = (role, size, is_indic(text))
    if key not in _fonts:
        if is_indic(text):
            font = ImageFont.truetype(os.path.join(WIN, "Nirmala.ttc"), size, index=1)
        elif role == "display":
            path = os.path.join(FONTS, "PlayfairDisplay.ttf")
            if os.path.isfile(path):
                font = ImageFont.truetype(path, size)
                font.set_variation_by_name("Bold")
            else:
                font = ImageFont.truetype(os.path.join(WIN, "georgiab.ttf"), size)
        else:
            font = ImageFont.truetype(os.path.join(WIN, "seguisb.ttf"), size)
        _fonts[key] = font
    return _fonts[key]


def text_image(text, role, size, hex_colour):
    """Return (skia image, advance width, ascent). The image has `pad` clear pixels all round."""
    key = (text, role, size, hex_colour)
    if key not in _text:
        font = font_for(role, size, text)
        ascent, descent = font.getmetrics()
        advance = font.getlength(text)
        pad = size // 3
        img = Image.new("RGBA", (int(advance) + pad * 2, ascent + descent + pad * 2), (0, 0, 0, 0))
        ImageDraw.Draw(img).text((pad, pad), text, font=font, fill=rgb(hex_colour) + (255,))
        _text[key] = (skia.Image.fromarray(np.array(img), colorType=skia.kRGBA_8888_ColorType), advance, ascent, pad)
    return _text[key]


def draw_text(canvas, text, x, baseline, role, size, hex_colour, alpha=1.0, anchor="left", tracking=0):
    """Draw one line. With tracking, each character is spaced out (capitals in labels)."""
    if alpha <= 0.003 or not text:
        return 0
    paint = skia.Paint(AntiAlias=True)
    paint.setAlphaf(clamp(alpha))
    if tracking and not is_indic(text):
        parts = [text_image(ch, role, size, hex_colour) for ch in text]
        total = sum(p[1] for p in parts) + tracking * (len(parts) - 1)
        at = x - (total / 2 if anchor == "centre" else 0)
        for img, advance, ascent, pad in parts:
            canvas.drawImage(img, at - pad, baseline - ascent - pad, SAMPLING, paint)
            at += advance + tracking
        return total
    img, advance, ascent, pad = text_image(text, role, size, hex_colour)
    left = x - (advance / 2 if anchor == "centre" else 0)
    canvas.drawImage(img, left - pad, baseline - ascent - pad, SAMPLING, paint)
    return advance


def measure(text, role, size):
    return text_image(text, role, size, "#000000")[1]


_wraps = {}


def wrap(text, role, size, width):
    key = (text, role, size, width)
    if key not in _wraps:
        _wraps[key] = wrap_now(text, role, size, width)
    return _wraps[key]


def wrap_now(text, role, size, width):
    lines, line = [], []
    for word in text.split():
        if line and measure(" ".join(line + [word]), role, size) > width:
            lines.append(line)
            line = []
        line.append(word)
    if line:
        lines.append(line)
    return lines


def headline(canvas, text, t, top_baseline, hex_colour, accent, size=82, start=0.3, width=940):
    """Words rise in one after another, then a short accent bar grows under the last line."""
    if not text:
        return
    while size > 48 and len(wrap(text, "display", size, width)) > 3:
        size -= 6
    lines = wrap(text, "display", size, width)
    space, step, n = measure("n n", "display", size) - 2 * measure("n", "display", size), size * 1.18, 0
    for row, words in enumerate(lines):
        total = sum(measure(w, "display", size) for w in words) + space * (len(words) - 1)
        x = W / 2 - total / 2
        for word in words:
            k = out_cubic((t - start - n * 0.07) / 0.45)
            draw_text(canvas, word, x, top_baseline + row * step + (1 - k) * 46, "display", size, hex_colour, k)
            x += measure(word, "display", size) + space
            n += 1
    k = out_cubic((t - start - n * 0.07 - 0.1) / 0.5)
    if k > 0:
        y = top_baseline + (len(lines) - 1) * step + size * 0.42
        canvas.drawRect(skia.Rect.MakeXYWH(W / 2 - 90 * k, y, 180 * k, 7), skia.Paint(Color=colour(accent), AntiAlias=True))


# ---------- pictures ----------

_pictures = {}


def picture(path, w, h, focus="centre"):
    """Load a picture cropped to the card's shape. focus='top' keeps the top (faces, collars)."""
    key = (path, w, h, focus)
    if key not in _pictures:
        img = Image.open(path).convert("RGB")
        scale = max(w / img.width, h / img.height)
        img = img.resize((max(w, round(img.width * scale)), max(h, round(img.height * scale))), Image.LANCZOS)
        left = (img.width - w) // 2
        top = 0 if focus == "top" else (img.height - h) // 2
        img = img.crop((left, top, left + w, top + h)).convert("RGBA")
        _pictures[key] = skia.Image.fromarray(np.array(img), colorType=skia.kRGBA_8888_ColorType)
    return _pictures[key]


_shadows = {}


def shadow_image(w, h, radius):
    """Blurring a shadow is slow, so each card size gets one blurred picture that is reused."""
    key = (w, h, radius)
    if key not in _shadows:
        m = 90
        surface = skia.Surface(w + m * 2, h + m * 2)
        canvas = surface.getCanvas()
        canvas.clear(skia.ColorTRANSPARENT)
        paint = skia.Paint(AntiAlias=True, Color=skia.Color(20, 24, 40, 80),
                           MaskFilter=skia.MaskFilter.MakeBlur(skia.kNormal_BlurStyle, 26))
        canvas.drawRRect(skia.RRect.MakeRectXY(skia.Rect.MakeXYWH(m, m, w, h), radius, radius), paint)
        _shadows[key] = (surface.makeImageSnapshot(), m)
    return _shadows[key]


def card(canvas, path, cx, cy, w, h, rot=0.0, scale=1.0, alpha=1.0, focus="centre", border=14, radius=30):
    if scale <= 0.01 or alpha <= 0.01:
        return
    img = picture(path, w - border * 2, h - border * 2, focus)
    canvas.save()
    canvas.translate(cx, cy)
    canvas.rotate(rot)
    canvas.scale(scale, scale)
    box = skia.Rect.MakeXYWH(-w / 2, -h / 2, w, h)
    soft, m = shadow_image(w, h, radius)
    fade = skia.Paint(AntiAlias=True)
    fade.setAlphaf(clamp(alpha))
    canvas.drawImage(soft, -w / 2 - m, -h / 2 - m + 22, SAMPLING, fade)
    canvas.drawRRect(skia.RRect.MakeRectXY(box, radius, radius),
                     skia.Paint(AntiAlias=True, Color=skia.Color(255, 255, 255, int(255 * alpha))))
    inner = skia.Rect.MakeXYWH(-w / 2 + border, -h / 2 + border, w - border * 2, h - border * 2)
    canvas.save()
    canvas.clipRRect(skia.RRect.MakeRectXY(inner, radius - border / 2, radius - border / 2), True)
    paint = skia.Paint(AntiAlias=True)
    paint.setAlphaf(clamp(alpha))
    canvas.drawImageRect(img, skia.Rect.MakeWH(img.width(), img.height()), inner, SAMPLING, paint)
    canvas.restore()
    canvas.restore()


# ---------- scenes ----------
# Every scene is draw(canvas, scene, t, spec). t is seconds since the scene started and keeps
# running a little past the scene's end while the next one slides over it.

def paper(canvas, scene, t, spec):
    """The light background shared by the product scenes: brand, kicker, moving line."""
    c = spec["colors"]
    canvas.drawRect(skia.Rect.MakeWH(W, H), skia.Paint(Color=colour(c["paper"])))
    words = scene.get("marquee")
    if words:
        faint = mix(c["paper"], c["ink"], 0.07)
        line = (words + "  ·  ")
        width = text_image(line, "display", 190, faint)[1]
        x = -((t * 150) % width)
        while x < W:
            draw_text(canvas, line, x, 1800, "display", 190, faint)
            x += width
    k = out_cubic(t / 0.5)
    draw_text(canvas, spec.get("brand", ""), W / 2, 252, "label", 30, c["ink"], k, "centre", 12)
    kick = out_cubic((t - 0.15) / 0.5)
    draw_text(canvas, scene.get("kicker", ""), W / 2, 316 + (1 - kick) * 20, "label", 34, c["accent"], kick, "centre", 6)


def drift(t, i=0):
    """A slow float so nothing ever sits completely still."""
    return math.sin(t * 1.3 + i * 1.7) * 7, 1 + 0.018 * min(t, 6) / 3


def scene_hook(canvas, scene, t, spec):
    paper(canvas, scene, t, spec)
    pics, beat = scene["images"], 0.17
    flashes = max(0, len(pics) - 1)
    i = min(int(t / beat), flashes)
    local = t - i * beat
    dy, grow = drift(t)
    if i < flashes:                                   # quick cuts, each one a small punch
        card(canvas, pics[i], 540, 815, 760, 860, rot=(-2.5 if i % 2 else 2.5), scale=1.07 - 0.07 * out_cubic(local / beat))
    else:                                             # land on the last picture and hold
        card(canvas, pics[-1], 540, 815 + dy, 780, 880, rot=-1.5 * (1 - out_cubic(local / 0.5)),
             scale=(0.86 + 0.14 * out_back(local / 0.55)) * grow)
    headline(canvas, scene.get("headline"), t, 1345, spec["colors"]["ink"], spec["colors"]["accent"], start=flashes * beat * 0.5)


def scene_fan(canvas, scene, t, spec):
    paper(canvas, scene, t, spec)
    pics = scene["images"][:3]
    spots = [(-250, 26, -10), (250, 26, 10), (0, -14, 0)]      # side cards first, middle on top
    order = [0, 2, 1] if len(pics) == 3 else list(range(len(pics)))
    for n, idx in enumerate(order):
        dx, dy0, rot = spots[n] if len(pics) == 3 else (0, 0, 0)
        k = out_back((t - 0.1 - n * 0.09) / 0.65)
        dy, grow = drift(t, n)
        card(canvas, pics[idx], 540 + dx * k, 800 + dy0 * k + dy, 560, 730, rot=rot * k,
             scale=(0.7 + 0.3 * clamp(k, 0, 1.2)) * grow, alpha=clamp((t - n * 0.09) / 0.2))
    headline(canvas, scene.get("headline"), t, 1345, spec["colors"]["ink"], spec["colors"]["accent"])


def scene_strips(canvas, scene, t, spec):
    paper(canvas, scene, t, spec)
    pics = scene["images"][:3]
    w, gap = 318, 22
    left = 540 - ((len(pics) - 1) * (w + gap)) / 2
    for n, path in enumerate(pics):
        k = out_cubic((t - 0.08 - n * 0.12) / 0.7)
        side = -1 if n % 2 else 1
        dy, grow = drift(t, n)
        card(canvas, path, left + n * (w + gap), 800 + side * (1 - k) * 1500 + dy * 0.6, w, 860,
             scale=grow, focus="top", border=10, radius=24)
    headline(canvas, scene.get("headline"), t, 1345, spec["colors"]["ink"], spec["colors"]["accent"])


def scene_card(canvas, scene, t, spec):
    paper(canvas, scene, t, spec)
    k = out_back((t - 0.08) / 0.7)
    dy, grow = drift(t)
    card(canvas, scene["images"][0], 540 + (1 - clamp(k, 0, 1.1)) * 1100, 790 + dy, 900, 860,
         rot=7 * (1 - k) - 2, scale=grow, focus=scene.get("focus", "centre"))
    headline(canvas, scene.get("headline"), t, 1345, spec["colors"]["ink"], spec["colors"]["accent"])


def scene_grid(canvas, scene, t, spec):
    paper(canvas, scene, t, spec)
    spots = [(-226, -218, -2), (226, -218, 2), (-226, 218, 2), (226, 218, -2)]
    for n, path in enumerate(scene["images"][:4]):
        dx, dy0, rot = spots[n]
        k = out_back((t - 0.1 - n * 0.1) / 0.5)
        dy, grow = drift(t, n)
        card(canvas, path, 540 + dx, 795 + dy0 + dy * 0.5, 430, 410, rot=rot, scale=max(0, k) * grow, border=12, radius=26)
    headline(canvas, scene.get("headline"), t, 1345, spec["colors"]["ink"], spec["colors"]["accent"])


_glow = {}


def ink(canvas, spec, t):
    """The dark background of the brand and contact scenes, with a slow glow."""
    c = spec["colors"]
    canvas.drawRect(skia.Rect.MakeWH(W, H), skia.Paint(Color=colour(c["ink"])))
    if c["ink"] not in _glow:
        surface = skia.Surface(W + 200, H)
        cv = surface.getCanvas()
        cv.clear(skia.ColorTRANSPARENT)
        cv.drawRect(skia.Rect.MakeWH(W + 200, H), skia.Paint(AntiAlias=True, Shader=skia.GradientShader.MakeRadial(
            skia.Point(640, 900), 900, [colour(mix(c["ink"], "#5b7bd6", 0.35), 0.55), colour(c["ink"], 0.0)])))
        _glow[c["ink"]] = surface.makeImageSnapshot()
    canvas.drawImage(_glow[c["ink"]], -100 + math.sin(t * 0.6) * 60, 0)


def scene_brand(canvas, scene, t, spec):
    c = spec["colors"]
    ink(canvas, spec, t)
    name, size, track = scene.get("name", ""), 124, 22
    if is_indic(name):
        draw_text(canvas, name, W / 2, 930, "display", size, "#FFFFFF", out_cubic((t - 0.2) / 0.6), "centre")
    else:
        parts = [text_image(ch, "display", size, "#FFFFFF") for ch in name]
        total = sum(p[1] for p in parts) + track * (len(parts) - 1)
        x = W / 2 - total / 2
        for n, ch in enumerate(name):
            k = out_cubic((t - 0.2 - n * 0.055) / 0.5)
            draw_text(canvas, ch, x, 930 + (1 - k) * 60, "display", size, "#FFFFFF", k)
            x += parts[n][1] + track
    k = in_out((t - 0.6) / 0.6)
    paint = skia.Paint(Color=colour(c["accent"]), AntiAlias=True)
    canvas.drawRect(skia.Rect.MakeXYWH(W / 2 - 270 * k, 990, 540 * k, 4), paint)
    canvas.save()
    canvas.translate(W / 2, 992)
    canvas.rotate(45 + 180 * (1 - k))
    canvas.drawRect(skia.Rect.MakeXYWH(-11 * k, -11 * k, 22 * k, 22 * k), paint)
    canvas.restore()
    draw_text(canvas, scene.get("sub", ""), W / 2, 1076, "label", 40, c["accent"], out_cubic((t - 0.95) / 0.5), "centre", 16)
    k = out_cubic((t - 1.3) / 0.6)
    draw_text(canvas, scene.get("line", ""), W / 2, 1200 + (1 - k) * 24, "label", 44, "#FFFFFF", k * 0.92, "centre")


def scene_cta(canvas, scene, t, spec):
    c = spec["colors"]
    ink(canvas, spec, t)
    pics = scene.get("images") or []
    if pics:                                           # a row of products gliding past
        w, gap = 330, 34
        span = len(pics) * (w + gap)
        shift = (t * 95) % span
        fade = out_cubic(t / 0.6)
        for n, path in enumerate(pics * 3):
            x = n * (w + gap) - shift - span + 200
            if -w < x < W + w:
                card(canvas, path, x, 610 + (1 - fade) * 80, w, 420, rot=(-3 if n % 2 else 3), alpha=fade, border=10, radius=24)
    headline(canvas, scene.get("headline"), t, 1010, "#FFFFFF", c["accent"], size=78, start=0.25)
    pill = scene.get("pill", "")
    k = out_back((t - 0.95) / 0.55)
    if pill and k > 0:
        beat = 1 + 0.03 * math.sin(max(0, t - 1.5) * 5.5)
        advance = text_image(pill, "label", 52, c["ink"])[1]
        w, h = advance + 110, 132
        canvas.save()
        canvas.translate(W / 2, 1335)
        canvas.scale(k * beat, k * beat)
        canvas.drawRRect(skia.RRect.MakeRectXY(skia.Rect.MakeXYWH(-w / 2, -h / 2, w, h), h / 2, h / 2),
                         skia.Paint(Color=colour(c["accent"]), AntiAlias=True))
        draw_text(canvas, pill, 0, 19, "label", 52, c["ink"], 1.0, "centre")
        canvas.restore()
    draw_text(canvas, scene.get("note", ""), W / 2, 1468, "label", 36, "#FFFFFF", out_cubic((t - 1.4) / 0.6) * 0.8, "centre")


SCENES = {"hook": scene_hook, "fan": scene_fan, "strips": scene_strips, "card": scene_card,
          "grid": scene_grid, "brand": scene_brand, "cta": scene_cta}
DARK = {"brand", "cta"}
MIN_LENGTH = {"hook": 3.0, "fan": 2.6, "strips": 2.6, "card": 2.4, "grid": 2.6, "brand": 3.2, "cta": 4.2}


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


# ---------- sound ----------

def decode(ffmpeg, path):
    raw = subprocess.run([ffmpeg, "-v", "error", "-i", path, "-f", "f32le", "-ac", "1", "-ar", str(RATE), "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, dtype=np.float32).copy()


def whoosh(length=0.5):
    from scipy.signal import butter, lfilter
    n = int(RATE * length)
    noise = np.random.default_rng(7).standard_normal(n).astype(np.float32)
    b, a = butter(2, [500 / (RATE / 2), 5000 / (RATE / 2)], btype="band")
    shape = np.sin(np.linspace(0, math.pi, n)) ** 2
    return (lfilter(b, a, noise) * shape * 0.16).astype(np.float32)


def pop(pitch=620.0):
    n = int(RATE * 0.11)
    x = np.arange(n) / RATE
    return (np.sin(2 * math.pi * pitch * x * (1 - x * 2.2)) * np.exp(-x * 42) * 0.14).astype(np.float32)


def thump():
    n = int(RATE * 0.5)
    x = np.arange(n) / RATE
    return (np.sin(2 * math.pi * (95 - 55 * x) * x) * np.exp(-x * 7) * 0.32).astype(np.float32)


def add(track, sound, at):
    start = int(at * RATE)
    if start < 0 or start >= len(track):
        return
    end = min(len(track), start + len(sound))
    track[start:end] += sound[:end - start]


# ---------- build ----------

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


if __name__ == "__main__":
    main()
