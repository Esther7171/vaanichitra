"""The scene types. Every scene is draw(canvas, scene, t, spec).

t is seconds since the scene started and keeps running a little past the scene's end
while the next one slides over it. Add a scene type with register().
"""
from .cards import *  # noqa: F401,F403
from .core import *  # noqa: F401,F403
from .text import *  # noqa: F401,F403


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


def register(name, draw, min_length=2.6, dark=False):
    """Add a scene type. dark=True means it has a dark background (changes which transition is used)."""
    SCENES[name] = draw
    MIN_LENGTH[name] = min_length
    if dark:
        DARK.add(name)


# Extra scene files add themselves here if they are present.
for _extra in ("scenes_extra", "scenes_study"):
    try:
        __import__(f"{__package__}.{_extra}")
    except ModuleNotFoundError as err:
        if err.name != f"{__package__}.{_extra}":
            raise
