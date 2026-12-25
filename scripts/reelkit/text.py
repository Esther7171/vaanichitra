"""Fonts, measuring, drawing lines of text, and the word-by-word headline."""
import re

from PIL import Image, ImageDraw, ImageFont

from .core import *  # noqa: F401,F403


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
