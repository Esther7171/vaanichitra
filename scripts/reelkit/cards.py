"""Pictures cropped to shape, and the white-edged card with a soft shadow."""
from PIL import Image

from . import clips
from .core import *  # noqa: F401,F403


_pictures = {}


def picture(path, w, h, focus="centre"):
    """Load a picture cropped to the card's shape. focus='top' keeps the top (faces, collars)."""
    if clips.is_video(path):                           # a clip: the frame for the time now being drawn
        return clips.frame_at(path, clips.now(), w, h, focus)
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


_cards = {}
N32 = skia.ImageInfo.MakeN32Premul(1, 1).colorType()   # the byte order skia draws fastest on this machine


def bake(img, w, h, border, radius, alpha=1.0):
    """Draw a finished card (shadow, white edge, photo) flat: (skia image, Pillow image, margin).

    alpha fades each layer by itself, so a card fading in stays fairly solid over the cards behind it.
    """
    fade = skia.Paint(AntiAlias=True)
    fade.setAlphaf(clamp(alpha))
    soft, m = shadow_image(w, h, radius)
    surface = skia.Surface(w + m * 2, h + m * 2 + 22)              # the shadow sits 22 lower than the card
    canvas = surface.getCanvas()
    canvas.clear(skia.ColorTRANSPARENT)
    canvas.drawImage(soft, 0, 22, skia.SamplingOptions(), fade)
    canvas.drawRRect(skia.RRect.MakeRectXY(skia.Rect.MakeXYWH(m, m, w, h), radius, radius),
                     skia.Paint(AntiAlias=True, Color=skia.Color(255, 255, 255, int(255 * clamp(alpha)))))
    inner = skia.Rect.MakeXYWH(m + border, m + border, w - border * 2, h - border * 2)
    canvas.clipRRect(skia.RRect.MakeRectXY(inner, radius - border / 2, radius - border / 2), True)
    canvas.drawImage(img, m + border, m + border, skia.SamplingOptions(), fade)
    done = surface.makeImageSnapshot()
    return done, Image.frombytes("RGBa", (done.width(), done.height()), done.tobytes()), m


def whole_card(path, w, h, focus, border, radius):
    """The finished card for a photo, made on first use and then reused in every frame."""
    key = (path, w, h, focus, border, radius)
    if key not in _cards:
        if len(_cards) >= 60:                          # keep memory bounded in very long videos
            _cards.pop(next(iter(_cards)))
        _cards[key] = bake(picture(path, w - border * 2, h - border * 2, focus), w, h, border, radius)
    return _cards[key]


def card(canvas, path, cx, cy, w, h, rot=0.0, scale=1.0, alpha=1.0, focus="centre", border=14, radius=30):
    if scale <= 0.01 or alpha <= 0.01:
        return
    if alpha >= 1 and not clips.is_video(path):        # a clip changes every frame, so it is never kept
        done, flat, m = whole_card(path, w, h, focus, border, radius)
    else:                                              # fades are short, so these are not kept
        done, flat, m = bake(picture(path, w - border * 2, h - border * 2, focus), w, h, border, radius, alpha)
    canvas.save()
    canvas.translate(cx, cy)
    canvas.rotate(rot)
    canvas.scale(scale, scale)
    canvas.translate(-w / 2 - m, -h / 2 - m)
    place = canvas.getTotalMatrix()
    if place.isScaleTranslate() or place.hasPerspective():
        canvas.drawImage(done, 0, 0, SAMPLING, skia.Paint(AntiAlias=True))
    else:
        # skia turns pictures very slowly on the processor, so Pillow does the turning (same
        # smoothing, about eight times faster) and skia only lays the result on the frame.
        box = place.mapRect(skia.Rect.MakeWH(done.width(), done.height())).roundOut()
        back = skia.Matrix()
        if box.intersect(canvas.getDeviceClipBounds()) and place.invert(back):
            x, y = box.left(), box.top()
            a, b, c, d, e, f = (back.get(n) for n in range(6))
            turned = flat.transform((box.width(), box.height()), Image.AFFINE,
                                    (a, b, a * x + b * y + c, d, e, d * x + e * y + f), Image.BILINEAR)
            canvas.resetMatrix()
            canvas.drawImage(skia.Image.fromarray(np.asarray(turned), colorType=N32,
                                                  alphaType=skia.kPremul_AlphaType), x, y)
    canvas.restore()
