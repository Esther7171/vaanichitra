"""Cinematic scenes: a painting or photo fills the frame and everything moves.

Scene types added here:

  film   One picture, full frame, with a slow camera move and living layers on top.
         image      the picture
         from, to   camera start and end, each [x, y, zoom]: x and y are the point to look at
                    (0 to 1 across the picture), zoom 1 fills the frame. Default: gentle push in.
         length     seconds the camera move takes (it keeps drifting after that). Default 5.
         subject    [x, y, rx, ry] an oval around the main figure. It grows a little faster than
                    the rest, which gives a feeling of depth.
         particles  "feathers", "embers" or "dust"
         rays       [x, y] where the light comes from (0 to 1 across the frame)
         tint       a colour washed softly over the picture
         dark       0 to 1, how much the picture is dimmed so words read well. Default 0.25.

  fall   A cut-out figure falls through a rushing sky.
         image      the sky (a picture without the figure)
         figure     the figure, a PNG with a clear background
         particles  default "feathers"

  endcard  Dark end card: a name, a thin rule that draws itself and a line under it.
         name, sub, line

Every type also takes:
         caption        words that appear one by one. Put *stars* round words for the accent colour.
         caption_at     second the first word appears (default 0.4)
         caption_span   seconds the words are spread over (default: 0.3 s a word)
         caption_y      height of the text block, 0 top to 1 bottom (default 0.74)
         caption_size   letter size (default 78)
"""
import math

from PIL import Image, ImageFilter

from .core import *  # noqa: F401,F403
from .scenes import register
from .text import draw_text, measure, wrap

_cache = {}


def _rand(i, n):
    """The same pretend-random number every time for the same i and n, so any frame can be drawn alone."""
    x = math.sin(i * 12.9898 + n * 78.233) * 43758.5453
    return x - math.floor(x)


def _to_skia(img):
    """PIL picture with see-through parts to a skia image (colours multiplied by alpha first)."""
    a = np.array(img.convert("RGBA")).astype(np.float32)
    a[..., :3] *= a[..., 3:4] / 255.0
    return skia.Image.fromarray(a.astype(np.uint8), colorType=skia.kRGBA_8888_ColorType, alphaType=skia.kPremul_AlphaType)


def _load(path, limit=2600):
    key = ("pic", path)
    if key not in _cache:
        img = Image.open(path)
        img = img.convert("RGBA" if img.mode in ("RGBA", "LA", "P") else "RGB")
        if max(img.size) > limit:
            img.thumbnail((limit, limit), Image.LANCZOS)
        _cache[key] = (img, _to_skia(img))
    return _cache[key]


def _subject(path, oval):
    """The picture with everything outside a soft oval made clear."""
    key = ("subject", path, tuple(oval))
    if key not in _cache:
        img = _load(path)[0].convert("RGB")
        yy, xx = np.mgrid[0:img.height, 0:img.width].astype(np.float32)
        cx, cy, rx, ry = oval[0] * img.width, oval[1] * img.height, oval[2] * img.width, oval[3] * img.height
        d = np.sqrt(((xx - cx) / rx) ** 2 + ((yy - cy) / ry) ** 2)
        alpha = np.clip((1.0 - d) / 0.45, 0, 1)
        alpha = alpha * alpha * (3 - 2 * alpha)
        out = img.convert("RGBA")
        out.putalpha(Image.fromarray((alpha * 255).astype(np.uint8)))
        _cache[key] = _to_skia(out)
    return _cache[key]


N32 = skia.ImageInfo.MakeN32Premul(1, 1).colorType()   # the byte order skia draws fastest on this machine


def _flat(image):
    """A skia image as a Pillow picture (colours already multiplied by alpha), for _lay."""
    key = ("flat", image.uniqueID())
    if key not in _cache:
        _cache[key] = Image.frombytes("RGBa", (image.width(), image.height()),
                                      image.tobytes()) if image.colorType() == skia.kRGBA_8888_ColorType else \
            Image.fromarray(image.toarray(colorType=skia.kRGBA_8888_ColorType), "RGBa")
    return _cache[key]


def _lay(canvas, image, alpha=1.0, plus=False, coarse=1):
    """Draw a picture at the canvas's current turn, size and place.

    skia turns pictures very slowly on the processor, so Pillow does the turning and skia only
    lays the result on the frame. coarse=4 works at a quarter of the size, for soft things like light.
    """
    place = canvas.getTotalMatrix()
    paint = skia.Paint(Alphaf=clamp(alpha))
    if plus:
        paint.setBlendMode(skia.BlendMode.kPlus)
    if place.isScaleTranslate():
        canvas.drawImage(image, 0, 0, SAMPLING, paint)
        return
    box = place.mapRect(skia.Rect.MakeWH(image.width(), image.height())).roundOut()
    back = skia.Matrix()
    if not box.intersect(canvas.getDeviceClipBounds()) or not place.invert(back):
        return
    x, y, c = box.left(), box.top(), coarse
    a, b, tx, d, e, ty = (back.get(n) for n in range(6))
    size = (max(1, box.width() // c), max(1, box.height() // c))
    turned = _flat(image).transform(size, Image.AFFINE,
                                    (a * c, b * c, a * x + b * y + tx, d * c, e * c, d * x + e * y + ty), Image.BILINEAR)
    made = skia.Image.fromarray(np.asarray(turned), colorType=skia.kRGBA_8888_ColorType, alphaType=skia.kPremul_AlphaType)
    canvas.save()
    canvas.resetMatrix()
    canvas.drawImageRect(made, skia.Rect.MakeWH(*size), skia.Rect.MakeXYWH(x, y, size[0] * c, size[1] * c), SAMPLING, paint)
    canvas.restore()


def _view(img, cx, cy, zoom):
    """The part of the picture the camera sees, as a rectangle in picture pixels."""
    fill = max(W / img.width, H / img.height) * zoom
    vw, vh = W / fill, H / fill
    x = clamp(cx * img.width - vw / 2, 0, img.width - vw)
    y = clamp(cy * img.height - vh / 2, 0, img.height - vh)
    return skia.Rect.MakeXYWH(x, y, vw, vh), fill


# ---------------------------------------------------------------- layers on top of the picture

def _vignette(canvas, strength=0.75, bars=True):
    """Dark corners and thin cinema bars, painted once and reused."""
    key = ("vignette", W, H, strength, bars)
    if key not in _cache:
        surface = skia.Surface(W, H)
        c = surface.getCanvas()
        c.clear(skia.ColorTRANSPARENT)
        shader = skia.GradientShader.MakeRadial(
            skia.Point(W / 2, H * 0.47), math.hypot(W, H) * 0.62,
            [skia.Color(0, 0, 0, 0), skia.Color(0, 0, 0, 0), skia.Color(0, 0, 0, 255)], [0.0, 0.45, 1.0])
        c.drawRect(skia.Rect.MakeWH(W, H), skia.Paint(Shader=shader, Alphaf=strength))
        if bars:
            tall = H * 0.045
            c.drawRect(skia.Rect.MakeXYWH(0, 0, W, tall), skia.Paint(Color=skia.ColorBLACK))
            c.drawRect(skia.Rect.MakeXYWH(0, H - tall, W, tall), skia.Paint(Color=skia.ColorBLACK))
        _cache[key] = surface.makeImageSnapshot()
    canvas.drawImage(_cache[key], 0, 0)


def _grain(canvas, t, amount=0.06):
    """Film grain: four small noise tiles, swapped 24 times a second."""
    key = ("grain",)
    if key not in _cache:
        rng = np.random.default_rng(7)
        tiles = []
        for _ in range(4):
            n = rng.normal(128, 60, (360, 360)).clip(0, 255).astype(np.uint8)
            rgba = np.dstack([n, n, n, np.full_like(n, 255)])
            tiles.append(skia.Image.fromarray(rgba, colorType=skia.kRGBA_8888_ColorType))
        _cache[key] = tiles
    tile = _cache[key][int(t * 24) % 4]
    shader = tile.makeShader(skia.TileMode.kRepeat, skia.TileMode.kRepeat,
                             skia.SamplingOptions(skia.FilterMode.kNearest), skia.Matrix.Scale(2, 2))
    canvas.drawRect(skia.Rect.MakeWH(W, H), skia.Paint(Shader=shader, Alphaf=amount))


def _ray_sprite(hex_colour):
    """Soft beams fanning out from a point, painted once. Drawn turning slowly, as added light."""
    key = ("rays", hex_colour)
    if key not in _cache:
        size = 640
        yy, xx = np.mgrid[0:size, 0:size].astype(np.float32) - size / 2
        angle, far = np.arctan2(yy, xx), np.sqrt(xx * xx + yy * yy) / (size / 2)
        beams = np.zeros_like(angle)
        for i in range(9):                               # a few beams of different width and strength
            at, wide = _rand(i, 1) * math.tau - math.pi, 0.05 + 0.11 * _rand(i, 2)
            diff = np.angle(np.exp(1j * (angle - at)))
            beams += (0.4 + 0.6 * _rand(i, 3)) * np.exp(-(diff / wide) ** 2)
        fade = np.clip(1 - far, 0, 1) ** 1.3
        a = np.clip(beams, 0, 1) * fade * np.clip(far / 0.06, 0, 1)
        r, g, b = rgb(hex_colour)
        out = np.dstack([a * r, a * g, a * b, a * 255]).astype(np.uint8)
        _cache[key] = skia.Image.fromarray(out, colorType=skia.kRGBA_8888_ColorType, alphaType=skia.kPremul_AlphaType)
    return _cache[key]


def _rays(canvas, t, where, hex_colour="#FFD9A0", power=1.0):
    """A warm glow with slow turning beams, added as light."""
    x, y = where[0] * W, where[1] * H
    reach = max(W, H) * 1.25
    r, g, b = rgb(hex_colour)
    pulse = 0.85 + 0.15 * math.sin(t * 1.3)
    glow = skia.GradientShader.MakeRadial(
        skia.Point(x, y), reach * 0.6,
        [skia.Color(r, g, b, 190), skia.Color(r, g, b, 60), skia.Color(r, g, b, 0)], [0.0, 0.3, 1.0])
    canvas.drawRect(skia.Rect.MakeWH(W, H),
                    skia.Paint(Shader=glow, Alphaf=clamp(0.5 * pulse * power), BlendMode=skia.BlendMode.kPlus))
    sprite = _ray_sprite(hex_colour)
    for turn, strength in ((t * 2.2, 0.34), (-t * 1.4 + 70, 0.22)):      # two layers turning opposite ways shimmer
        canvas.save()
        canvas.translate(x, y)
        canvas.rotate(turn)
        canvas.scale(reach / 320, reach / 320)
        canvas.translate(-320, -320)
        _lay(canvas, sprite, strength * pulse * power, plus=True, coarse=4)
        canvas.restore()


def _feather_sprites():
    """Three drawn feathers: sharp, soft and very soft, so near and far ones look different."""
    key = ("feathers",)
    if key not in _cache:
        size = 260
        surface = skia.Surface(size, size)
        c = surface.getCanvas()
        c.clear(skia.ColorTRANSPARENT)
        c.translate(size / 2, size / 2)
        vane = skia.Path()
        vane.moveTo(0, -112)
        vane.cubicTo(34, -70, 40, 20, 10, 84)
        vane.lineTo(0, 70)
        vane.lineTo(-9, 86)
        vane.cubicTo(-36, 24, -30, -66, 0, -112)
        vane.close()
        c.drawPath(vane, skia.Paint(AntiAlias=True, Shader=skia.GradientShader.MakeLinear(
            [skia.Point(-34, 0), skia.Point(36, 0)],
            [skia.Color(214, 202, 186, 255), skia.Color(255, 250, 240, 255), skia.Color(226, 214, 198, 255)])))
        notch = skia.Path()
        notch.moveTo(40, -18); notch.lineTo(4, 6); notch.lineTo(40, -4); notch.close()
        notch.moveTo(-40, 30); notch.lineTo(-4, 44); notch.lineTo(-40, 42); notch.close()
        c.drawPath(notch, skia.Paint(AntiAlias=True, BlendMode=skia.BlendMode.kClear))
        line = skia.Paint(AntiAlias=True, Color=skia.Color(150, 132, 112, 170), Style=skia.Paint.kStroke_Style, StrokeWidth=2)
        for k in range(9):                               # the barbs
            y = -84 + k * 18
            c.drawLine(0, y + 10, 22 - abs(k - 4) * 1.5, y - 8, line)
            c.drawLine(0, y + 10, -20 + abs(k - 4) * 1.5, y - 8, line)
        line.setStrokeWidth(4)
        line.setColor(skia.Color(240, 232, 218, 255))
        c.drawLine(0, -108, 0, 118, line)                # the quill
        sharp = Image.fromarray(surface.toarray(colorType=skia.kRGBA_8888_ColorType), "RGBA")
        # toarray gives colours already multiplied by alpha; blur as they are and hand back the same way.
        made = []
        for blur in (0, 3, 8):
            img = sharp.filter(ImageFilter.GaussianBlur(blur)) if blur else sharp
            made.append(skia.Image.fromarray(np.array(img), colorType=skia.kRGBA_8888_ColorType,
                                             alphaType=skia.kPremul_AlphaType))
        _cache[key] = made
    return _cache[key]


def _feathers(canvas, t, count=16, direction="down", speed=1.0, fade_in=0.0):
    """Feathers that drift down slowly, or streak upward past a falling figure."""
    sprites = _feather_sprites()
    paint = skia.Paint()
    span = H + 500
    for i in range(count):
        depth = _rand(i, 1)                              # 0 far away, 1 close to the camera
        size = (0.22 + 0.75 * depth ** 1.6) * (W / 1080) ** 0.5
        sprite = sprites[2 if depth > 0.86 else 1 if depth < 0.35 else 0]
        if direction == "up":
            v = (700 + 1500 * depth) * speed
            y = H + 250 - ((_rand(i, 2) * span + v * t) % span)
            x = _rand(i, 3) * W + math.sin(t * (1.5 + _rand(i, 4) * 2) + i) * 26
            turn = t * (200 + 260 * _rand(i, 5)) * (1 if i % 2 else -1) + i * 40
        else:
            v = (46 + 120 * depth) * speed
            y = -250 + ((_rand(i, 2) * span + v * t) % span)
            sway = math.sin(t * (0.55 + _rand(i, 4) * 0.7) + i * 1.7)
            x = _rand(i, 3) * W + sway * (60 + 90 * depth)
            turn = sway * 38 + _rand(i, 5) * 360 + t * 9 * (1 if i % 2 else -1)
        alpha = (0.35 + 0.6 * depth) * (1.0 if fade_in <= 0 else clamp((t - _rand(i, 6) * fade_in) / 0.6))
        if alpha <= 0:
            continue
        canvas.save()
        canvas.translate(x, y)
        canvas.rotate(turn)
        canvas.scale(size, size * (0.55 + 0.45 * abs(math.cos(t * (0.8 + _rand(i, 7)) + i))))   # slow tumble
        canvas.translate(-130, -130)
        _lay(canvas, sprite, alpha)
        canvas.restore()


def _motes(canvas, t, kind="dust", count=46):
    """Small glowing dots: embers rise and flicker, dust just hangs and drifts."""
    paint = skia.Paint(AntiAlias=True, BlendMode=skia.BlendMode.kPlus)
    for i in range(count):
        depth = _rand(i, 11)
        if kind == "embers":
            v = 70 + 170 * depth
            y = H + 40 - ((_rand(i, 12) * (H + 80) + v * t) % (H + 80))
            x = _rand(i, 13) * W + math.sin(t * (0.8 + _rand(i, 14)) + i) * 40
            r = (1.6 + 4.2 * depth) * W / 1080
            a = (0.35 + 0.65 * depth) * (0.55 + 0.45 * math.sin(t * (3 + 5 * _rand(i, 15)) + i))
            paint.setColor(skia.Color(255, 176 + int(50 * _rand(i, 16)), 96, 255))
        else:
            x = (_rand(i, 13) * W + t * (8 + 22 * depth)) % W
            y = (_rand(i, 12) * H + math.sin(t * 0.4 + i) * 30 - t * (4 + 10 * depth)) % H
            r = (1.2 + 3.4 * depth) * W / 1080
            a = (0.12 + 0.3 * depth) * (0.6 + 0.4 * math.sin(t * (0.6 + _rand(i, 15)) + i))
            paint.setColor(skia.Color(255, 240, 214, 255))
        paint.setAlphaf(clamp(a))
        canvas.drawCircle(x, y, r, paint)


def _streaks(canvas, t, count=18):
    """Pale streaks of cloud rushing up past the camera."""
    key = ("streak",)
    if key not in _cache:
        img = Image.new("L", (160, 900), 0)
        px = np.zeros((900, 160), np.float32)
        yy, xx = np.mgrid[0:900, 0:160]
        px = np.exp(-((xx - 80) / 26.0) ** 2) * np.sin(np.pi * yy / 900.0) ** 1.5
        a = (px * 255).astype(np.uint8)
        _cache[key] = skia.Image.fromarray(np.dstack([a, a, a, a]), colorType=skia.kRGBA_8888_ColorType,
                                           alphaType=skia.kPremul_AlphaType)
    sprite = _cache[key]
    paint = skia.Paint()
    span = H + 2400
    for i in range(count):
        depth = _rand(i, 21)
        v = 1500 + 2600 * depth
        y = H + 600 - ((_rand(i, 22) * span + v * t) % span)
        x = _rand(i, 23) * W
        wide, tall = (0.7 + 2.2 * depth) * W / 1080, (0.8 + 1.4 * depth) * H / 1920
        paint.setAlphaf(0.07 + 0.2 * depth)
        canvas.drawImageRect(sprite, skia.Rect.MakeWH(160, 900),
                             skia.Rect.MakeXYWH(x - 80 * wide, y - 450 * tall, 160 * wide, 900 * tall), SAMPLING, paint)


def _scrim(canvas, top, bottom, strength):
    """A soft dark band behind the words so they read on any picture."""
    shader = skia.GradientShader.MakeLinear(
        [skia.Point(0, top), skia.Point(0, bottom)],
        [skia.Color(0, 0, 0, 0), skia.Color(0, 0, 0, 90), skia.Color(0, 0, 0, 255), skia.Color(0, 0, 0, 90), skia.Color(0, 0, 0, 0)],
        [0.0, 0.25, 0.5, 0.75, 1.0])
    canvas.drawRect(skia.Rect.MakeLTRB(0, top, W, bottom), skia.Paint(Shader=shader, Alphaf=clamp(strength)))


def _caption(canvas, scene, t, spec):
    """Words arrive one by one, timed across the spoken line. *Starred* words take the accent colour."""
    text = scene.get("caption")
    if not text:
        return
    size = scene.get("caption_size", 78) * min(W, H) / 1080
    lines = wrap(text.replace("*", ""), "display", size, W * 0.84)
    marked = [w for w in text.split()]
    flat = [w for row in lines for w in row]
    gold = [m.startswith("*") or m.endswith("*") or m.rstrip(".,;:!?").endswith("*") for m in marked]
    inside, state = [], False
    for m in marked:                                     # a star opens, the next star closes
        opens = m.count("*")
        inside.append(state or opens > 0)
        if opens % 2:
            state = not state
    start = scene.get("caption_at", 0.4)
    spread = scene.get("caption_span", 0.3 * len(flat))
    weights = [len(w) + 2 for w in flat]
    step = size * 1.24
    top = H * scene.get("caption_y", 0.74) - step * (len(lines) - 1) / 2
    shown = clamp((t - start) / 0.5)
    if shown > 0:
        _scrim(canvas, top - size * 4.2, top + step * (len(lines) - 1) + size * 3.6, 0.6 * shown)
    space = measure("n n", "display", size) - 2 * measure("n", "display", size)
    done, n = 0.0, 0
    for row, words in enumerate(lines):
        total = sum(measure(w, "display", size) for w in words) + space * (len(words) - 1)
        x = W / 2 - total / 2
        for word in words:
            at = start + spread * done / sum(weights)
            k = out_cubic((t - at) / 0.55)
            if k > 0:
                y = top + row * step + (1 - k) * size * 0.45
                tone = spec["colors"]["accent"] if n < len(inside) and inside[n] else "#F7F1E3"
                draw_text(canvas, word, x + 3, y + 4, "display", size, "#000000", 0.55 * k)
                draw_text(canvas, word, x, y, "display", size, tone, k)
            x += measure(word, "display", size) + space
            done += weights[n]
            n += 1


def _finish(canvas, scene, t, spec, grain=0.06):
    _caption(canvas, scene, t, spec)
    _vignette(canvas, 0.8)
    _grain(canvas, t, grain)


# ---------------------------------------------------------------- the scenes

def scene_film(canvas, scene, t, spec):
    img, picture = _load(scene["images"][0])
    a = scene.get("from", [0.5, 0.5, 1.06])
    b = scene.get("to", [0.5, 0.46, 1.22])
    k = t / float(scene.get("length", 5.0))
    k = k if k < 1 else 1 + (k - 1) * 0.5                # keeps drifting, more slowly, after the move
    cx, cy, zoom = (a[i] + (b[i] - a[i]) * k for i in range(3))
    sway = math.sin(t * 0.7) * 0.004                     # a breath of hand-held movement
    src, fill = _view(img, cx + sway, cy + math.cos(t * 0.53) * 0.003, zoom)
    canvas.drawColor(skia.ColorBLACK)
    full = skia.Rect.MakeWH(W, H)
    canvas.drawImageRect(picture, src, full, SAMPLING, skia.Paint())
    if scene.get("subject"):
        sx, sy = scene["subject"][0] * img.width, scene["subject"][1] * img.height
        px, py = (sx - src.left()) * fill, (sy - src.top()) * fill
        grow = 1 + scene.get("depth", 0.07) * k
        canvas.save()
        canvas.translate(px, py)
        canvas.scale(grow, grow)
        canvas.translate(-px, -py)
        canvas.drawImageRect(_subject(scene["images"][0], scene["subject"]), src, full, SAMPLING, skia.Paint())
        canvas.restore()
    dim = scene.get("dark", 0.25)
    if dim:
        canvas.drawRect(full, skia.Paint(Color=skia.Color(6, 8, 14, int(255 * dim))))
    if scene.get("tint"):
        canvas.drawRect(full, skia.Paint(Color=colour(scene["tint"], 0.35), BlendMode=skia.BlendMode.kSoftLight))
    if scene.get("rays"):
        _rays(canvas, t, scene["rays"], power=scene.get("ray_power", 1.0) * clamp(0.35 + t / 2.0))
    kind = scene.get("particles")
    if kind == "feathers":
        _feathers(canvas, t, count=scene.get("count", 14))
    elif kind in ("embers", "dust"):
        _motes(canvas, t, kind, scene.get("count", 46))
    _finish(canvas, scene, t, spec)


def scene_fall(canvas, scene, t, spec):
    img, sky = _load(scene["images"][0])
    full = skia.Rect.MakeWH(W, H)
    # The sky slides upward behind him: the camera is falling too.
    src, _ = _view(img, 0.5, 0.2 + 0.085 * t, 1.5)
    canvas.drawColor(skia.ColorBLACK)
    canvas.drawImageRect(sky, src, full, SAMPLING, skia.Paint())
    canvas.drawRect(full, skia.Paint(Color=skia.Color(8, 10, 18, 70)))
    _rays(canvas, t, scene.get("rays", [0.5, -0.06]), power=0.75)
    _streaks(canvas, t)
    _feathers(canvas, t + 3, count=7, direction="up", speed=0.8)          # far feathers, behind him

    fig_img, figure = _load(scene.get("figure") or scene["images"][1])
    size = min(W * 0.98, H * 0.6) / max(fig_img.width, fig_img.height * 0.9)
    drop = out_cubic(t / 1.5)
    cx = W * 0.5 + math.sin(t * 0.9) * W * 0.022
    cy = -H * 0.32 + (H * 0.72) * drop + t * H * 0.012 + math.sin(t * 2.3) * H * 0.006
    turn = -13 + 4.2 * t + math.sin(t * 1.4) * 2.2
    grow = (1.12 - 0.035 * t) * size
    canvas.save()
    canvas.translate(cx, cy)
    canvas.rotate(turn)
    canvas.scale(grow, grow)
    canvas.translate(-fig_img.width / 2, -fig_img.height / 2)
    canvas.save()
    canvas.translate(0, -60)                             # one faint ghost above him: the blur of speed
    _lay(canvas, figure, 0.14)
    canvas.restore()
    _lay(canvas, figure)
    canvas.restore()

    _feathers(canvas, t, count=12, direction="up", speed=1.0)            # near feathers, torn loose
    _finish(canvas, scene, t, spec)
    if t < 0.5:                                          # open from black
        canvas.drawRect(full, skia.Paint(Color=skia.Color(0, 0, 0, int(255 * (1 - t / 0.5)))))


def scene_endcard(canvas, scene, t, spec):
    full = skia.Rect.MakeWH(W, H)
    canvas.drawColor(skia.Color(7, 8, 12, 255))
    glow = skia.GradientShader.MakeRadial(skia.Point(W / 2, H * 0.46), max(W, H) * 0.6,
                                          [colour(spec["colors"]["accent"], 0.22), colour(spec["colors"]["accent"], 0.0)], [0, 1])
    canvas.drawRect(full, skia.Paint(Shader=glow, Alphaf=0.6 + 0.2 * math.sin(t * 0.9)))
    _feathers(canvas, t + 6, count=7, fade_in=1.2)
    unit = min(W, H) / 1080
    name = scene.get("name", "")
    size = 104 * unit
    while size > 40 and measure(name, "display", size) + (len(name) - 1) * size * 0.16 > W * 0.86:
        size -= 4
    gap = size * 0.16
    total = sum(measure(ch, "display", size) for ch in name) + gap * (len(name) - 1)
    x, mid = W / 2 - total / 2, H * 0.47
    for i, ch in enumerate(name):                        # letters rise in one after another
        k = out_cubic((t - 0.25 - i * 0.045) / 0.6)
        draw_text(canvas, ch, x, mid + (1 - k) * 40 * unit, "display", size, "#F7F1E3", k)
        x += measure(ch, "display", size) + gap
    k = in_out((t - 0.9) / 0.8)
    if k > 0:
        half = W * 0.2 * k
        canvas.drawRect(skia.Rect.MakeXYWH(W / 2 - half, mid + 44 * unit, half * 2, 3 * unit),
                        skia.Paint(Color=colour(spec["colors"]["accent"]), AntiAlias=True))
    k = out_cubic((t - 1.2) / 0.7)
    if scene.get("sub"):
        draw_text(canvas, scene["sub"], W / 2, mid + 112 * unit, "ui", 30 * unit, spec["colors"]["accent"], k,
                  anchor="centre", tracking=7 * unit)
    k = out_cubic((t - 1.6) / 0.7)
    if scene.get("line"):
        draw_text(canvas, scene["line"], W / 2, mid + 176 * unit, "ui", 32 * unit, "#D9D3C6", k, anchor="centre")
    _vignette(canvas, 0.7, bars=False)
    _grain(canvas, t, 0.06)


register("film", scene_film, min_length=3.0, dark=True)
register("fall", scene_fall, min_length=3.0, dark=True)
register("endcard", scene_endcard, min_length=3.2, dark=True)
