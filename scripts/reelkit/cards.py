"""Pictures cropped to shape, and the white-edged card with a soft shadow."""
from PIL import Image

from .core import *  # noqa: F401,F403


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
