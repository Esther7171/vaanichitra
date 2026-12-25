"""The scene types. Every scene is draw(canvas, scene, t, spec).

t is seconds since the scene started and keeps running a little past the scene's end
while the next one slides over it. Add a scene type with register().

Every scene works at any frame size. Positions are measured from the middle of the frame
in design pixels (U), so a tall frame looks the same at any resolution. A wide frame
(W > H) puts the pictures on the left and the words on the right instead of stretching.
"""
from .cards import *  # noqa: F401,F403
from .core import *  # noqa: F401,F403
from .text import *  # noqa: F401,F403

# ---- Layout shared by every scene (scenes_extra uses these too) ----
WIDE = W > H
# One design pixel. The layouts were first drawn on a 9:16 sheet whose short side is 1080 units,
# so U is 1.0 at full HD, tall or wide, and everything shrinks or grows together at other sizes.
U = min(min(W, H), max(W, H) * 9 / 16) / 1080
if WIDE:
    PU = U * 0.88                           # pictures are a little smaller to leave a text column
    PX, PY = W * 0.29, H / 2 + 6 * U        # middle of the picture area
    TX, TW = W * 0.755, 740 * U             # middle and width of the text column
    TOP, TY = H / 2 - 236 * U, H / 2 - 16 * U   # baseline of the brand label, and of the headline
    MARQUEE = H - 64 * U
    CTOP = H / 2 - 410 * U                  # brand label when a scene is centred, not split in two
else:
    PU = U
    PX, PY = W / 2, H / 2 - 160 * U
    TX, TW = W / 2, 940 * U
    TOP, TY = H / 2 - 708 * U, H / 2 + 385 * U
    MARQUEE = H - 120 * U
    CTOP = TOP


def px(v):
    """A text size or small length in whole pixels."""
    return max(1, round(v * U))


def ps(v):
    """A picture size in whole pixels (whole numbers keep the picture cache small)."""
    return max(2, round(v * PU))


def title(canvas, text, t, spec, ink_colour=None, size=82, start=0.3, x=None, y=None, width=None):
    """The word-by-word headline, placed in the text column (or at x, y when given)."""
    if not text:
        return
    c = spec["colors"]
    canvas.save()
    canvas.translate((TX if x is None else x) - W / 2, 0)      # headline() centres on the frame
    headline(canvas, text, t, TY if y is None else y, ink_colour or c["ink"], c["accent"],
             size=px(size), start=start, width=round(TW if width is None else width))
    canvas.restore()


def paper(canvas, scene, t, spec, x=None, top=None):
    """The light background shared by the product scenes: brand, kicker, moving line.

    x and top move the brand and kicker labels (text-only scenes centre them on a wide frame)."""
    c = spec["colors"]
    x, top = TX if x is None else x, TOP if top is None else top
    canvas.drawRect(skia.Rect.MakeWH(W, H), skia.Paint(Color=colour(c["paper"])))
    words = scene.get("marquee")
    if words:
        faint = mix(c["paper"], c["ink"], 0.07)
        line = (words + "  ·  ")
        width = max(1, measure(line, "display", px(190)))
        at = -((t * 150 * U) % width)
        while at < W:
            draw_text(canvas, line, at, MARQUEE, "display", px(190), faint)
            at += width
    k = out_cubic(t / 0.5)
    draw_text(canvas, spec.get("brand", ""), x, top, "label", px(30), c["ink"], k, "centre", 12 * U)
    kick = out_cubic((t - 0.15) / 0.5)
    draw_text(canvas, scene.get("kicker", ""), x, top + (64 + (1 - kick) * 20) * U, "label", px(34), c["accent"],
              kick, "centre", 6 * U)


def drift(t, i=0):
    """A slow float so nothing ever sits completely still: (pixels up or down, slow growth)."""
    return math.sin(t * 1.3 + i * 1.7) * 7 * U, 1 + 0.018 * min(t, 6) / 3


def scene_hook(canvas, scene, t, spec):
    paper(canvas, scene, t, spec)
    pics, beat = scene.get("images") or [], 0.17
    flashes = max(0, len(pics) - 1)
    i = min(int(t / beat), flashes)
    local = t - i * beat
    dy, grow = drift(t)
    y = PY + 15 * PU
    if pics and i < flashes:                          # quick cuts, each one a small punch
        card(canvas, pics[i], PX, y, ps(760), ps(860), rot=(-2.5 if i % 2 else 2.5), scale=1.07 - 0.07 * out_cubic(local / beat))
    elif pics:                                        # land on the last picture and hold
        card(canvas, pics[-1], PX, y + dy, ps(780), ps(880), rot=-1.5 * (1 - out_cubic(local / 0.5)),
             scale=(0.86 + 0.14 * out_back(local / 0.55)) * grow)
    title(canvas, scene.get("headline"), t, spec, start=flashes * beat * 0.5)


def scene_fan(canvas, scene, t, spec):
    paper(canvas, scene, t, spec)
    pics = (scene.get("images") or [])[:3]
    spots = [(-250, 26, -10), (250, 26, 10), (0, -14, 0)]      # side cards first, middle on top
    order = [0, 2, 1] if len(pics) == 3 else list(range(len(pics)))
    for n, idx in enumerate(order):
        dx, dy0, rot = spots[n] if len(pics) == 3 else (0, 0, 0)
        k = out_back((t - 0.1 - n * 0.09) / 0.65)
        dy, grow = drift(t, n)
        card(canvas, pics[idx], PX + dx * k * PU, PY + dy0 * k * PU + dy, ps(560), ps(730), rot=rot * k,
             scale=(0.7 + 0.3 * clamp(k, 0, 1.2)) * grow, alpha=clamp((t - n * 0.09) / 0.2))
    title(canvas, scene.get("headline"), t, spec)


def scene_strips(canvas, scene, t, spec):
    paper(canvas, scene, t, spec)
    pics = (scene.get("images") or [])[:3]
    w, gap = ps(318), 22 * PU
    left = PX - ((len(pics) - 1) * (w + gap)) / 2
    for n, path in enumerate(pics):
        k = out_cubic((t - 0.08 - n * 0.12) / 0.7)
        side = -1 if n % 2 else 1
        dy, grow = drift(t, n)
        card(canvas, path, left + n * (w + gap), PY + side * (1 - k) * 1500 * U + dy * 0.6, w, ps(860),
             scale=grow, focus="top", border=10, radius=24)
    title(canvas, scene.get("headline"), t, spec)


def scene_card(canvas, scene, t, spec):
    paper(canvas, scene, t, spec)
    pics = scene.get("images") or []
    k = out_back((t - 0.08) / 0.7)
    dy, grow = drift(t)
    side = -1 if WIDE else 1                          # wide: come in from the left, not across the words
    if pics:
        card(canvas, pics[0], PX + side * (1 - clamp(k, 0, 1.1)) * 1100 * U, PY - 10 * PU + dy, ps(900), ps(860),
             rot=side * (7 * (1 - k) - 2), scale=grow, focus=scene.get("focus", "centre"))
    title(canvas, scene.get("headline"), t, spec)


def scene_grid(canvas, scene, t, spec):
    paper(canvas, scene, t, spec)
    spots = [(-226, -218, -2), (226, -218, 2), (-226, 218, 2), (226, 218, -2)]
    for n, path in enumerate((scene.get("images") or [])[:4]):
        dx, dy0, rot = spots[n]
        k = out_back((t - 0.1 - n * 0.1) / 0.5)
        dy, grow = drift(t, n)
        card(canvas, path, PX + dx * PU, PY + (dy0 - 5) * PU + dy * 0.5, ps(430), ps(410), rot=rot,
             scale=max(0, k) * grow, border=12, radius=26)
    title(canvas, scene.get("headline"), t, spec)


_glow = {}


def ink(canvas, spec, t):
    """The dark background of the brand and contact scenes, with a slow glow."""
    c = spec["colors"]
    canvas.drawRect(skia.Rect.MakeWH(W, H), skia.Paint(Color=colour(c["ink"])))
    if c["ink"] not in _glow:
        m = 100 * U                                   # spare width so the glow can sway sideways
        surface = skia.Surface(round(W + m * 2), H)
        cv = surface.getCanvas()
        cv.clear(skia.ColorTRANSPARENT)
        cv.drawRect(skia.Rect.MakeWH(W + m * 2, H), skia.Paint(AntiAlias=True, Shader=skia.GradientShader.MakeRadial(
            skia.Point(W / 2 + m, H / 2 - 60 * U), (1150 if WIDE else 900) * U,
            [colour(mix(c["ink"], "#5b7bd6", 0.35), 0.55), colour(c["ink"], 0.0)])))
        _glow[c["ink"]] = surface.makeImageSnapshot()
    canvas.drawImage(_glow[c["ink"]], (-100 + math.sin(t * 0.6) * 60) * U, 0)


def scene_brand(canvas, scene, t, spec):
    c = spec["colors"]
    ink(canvas, spec, t)
    mid = H / 2
    name, size, track = scene.get("name", ""), px(124), 22 * U
    if is_indic(name):
        draw_text(canvas, name, W / 2, mid - 30 * U, "display", size, "#FFFFFF", out_cubic((t - 0.2) / 0.6), "centre")
    else:
        widths = [measure(ch, "display", size) for ch in name]
        total = sum(widths) + track * (len(widths) - 1)
        x = W / 2 - total / 2
        for n, ch in enumerate(name):
            k = out_cubic((t - 0.2 - n * 0.055) / 0.5)
            draw_text(canvas, ch, x, mid + (-30 + (1 - k) * 60) * U, "display", size, "#FFFFFF", k)
            x += widths[n] + track
    k = in_out((t - 0.6) / 0.6)
    paint = skia.Paint(Color=colour(c["accent"]), AntiAlias=True)
    canvas.drawRect(skia.Rect.MakeXYWH(W / 2 - 270 * U * k, mid + 30 * U, 540 * U * k, 4 * U), paint)
    canvas.save()
    canvas.translate(W / 2, mid + 32 * U)
    canvas.rotate(45 + 180 * (1 - k))
    canvas.scale(U, U)
    canvas.drawRect(skia.Rect.MakeXYWH(-11 * k, -11 * k, 22 * k, 22 * k), paint)
    canvas.restore()
    draw_text(canvas, scene.get("sub", ""), W / 2, mid + 116 * U, "label", px(40), c["accent"],
              out_cubic((t - 0.95) / 0.5), "centre", 16 * U)
    k = out_cubic((t - 1.3) / 0.6)
    draw_text(canvas, scene.get("line", ""), W / 2, mid + (240 + (1 - k) * 24) * U, "label", px(44), "#FFFFFF", k * 0.92, "centre")


def scene_cta(canvas, scene, t, spec):
    c = spec["colors"]
    ink(canvas, spec, t)
    pics = scene.get("images") or []
    mid, fade = H / 2, out_cubic(t / 0.6)
    if pics and WIDE:                                  # wide: a column of products gliding up the left side
        w, h, gap = ps(430), ps(480), 40 * PU
        copies = pics * (2 + int(H * 2 / (len(pics) * (h + gap))))
        span = len(pics) * (h + gap)
        shift = (t * 95 * U) % span
        for n, path in enumerate(copies):
            y = n * (h + gap) - shift - span + 200 * U
            if -h < y < H + h:
                card(canvas, path, PX - 40 * U - (1 - fade) * 80 * U, y, w, h, rot=(-3 if n % 2 else 3), alpha=fade, border=10, radius=24)
        tx, top, pill_y, note_y = TX, mid - 150 * U, mid + 150 * U, mid + 283 * U
    else:
        if pics:                                       # tall: a row of products gliding past
            w, gap = ps(330), 34 * U
            copies = pics * (2 + int(W * 2 / (len(pics) * (w + gap))))
            span = len(pics) * (w + gap)
            shift = (t * 95 * U) % span
            for n, path in enumerate(copies):
                x = n * (w + gap) - shift - span + W / 2 - 340 * U
                if -w < x < W + w:
                    card(canvas, path, x, mid + (-350 + (1 - fade) * 80) * U, w, ps(420), rot=(-3 if n % 2 else 3),
                         alpha=fade, border=10, radius=24)
        tx, top, pill_y, note_y = W / 2, mid + 50 * U, mid + 375 * U, mid + 508 * U
    title(canvas, scene.get("headline"), t, spec, "#FFFFFF", size=78, start=0.25, x=tx, y=top)
    pill = scene.get("pill", "")
    k = out_back((t - 0.95) / 0.55)
    if pill and k > 0:
        beat = 1 + 0.03 * math.sin(max(0, t - 1.5) * 5.5)
        w, h = measure(pill, "label", px(52)) + 110 * U, 132 * U
        canvas.save()
        canvas.translate(tx, pill_y)
        canvas.scale(k * beat, k * beat)
        canvas.drawRRect(skia.RRect.MakeRectXY(skia.Rect.MakeXYWH(-w / 2, -h / 2, w, h), h / 2, h / 2),
                         skia.Paint(Color=colour(c["accent"]), AntiAlias=True))
        draw_text(canvas, pill, 0, 19 * U, "label", px(52), c["ink"], 1.0, "centre")
        canvas.restore()
    draw_text(canvas, scene.get("note", ""), tx, note_y, "label", px(36), "#FFFFFF", out_cubic((t - 1.4) / 0.6) * 0.8, "centre")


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
for _extra in ("scenes_extra", "scenes_study", "scenes_film", "scenes_paper", "scenes_toon"):
    try:
        __import__(f"{__package__}.{_extra}")
    except ModuleNotFoundError as err:
        if err.name != f"{__package__}.{_extra}":
            raise
