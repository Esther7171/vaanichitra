"""More scene types for the reel: offers, proof and text-only moments.

Every scene accepts the usual keys where they make sense:
  images    list of picture paths            kicker   small gold line under the brand
  headline  the big line, word by word       marquee  faint word gliding behind
  say       the narration (read by render.py, not used here)
Every key is optional. A missing key leaves that part out, it never stops the render.

compare    Before and after in one frame, a divider wipes across and settles in the middle.
           images   [before, after]
           labels   two short words, default ["BEFORE", "AFTER"]
           focus    "centre" (default) or "top", how the pictures are cropped
           headline, kicker, marquee

price      Product card with a price tag that drops in and swings, and a stamped badge.
           images     [product]
           price      text on the tag, for example "Rs. 1,499"
           old_price  optional, shown smaller above the price and struck through
           badge      optional short text in a round stamp, for example "-30%"
           focus      "centre" (default) or "top"
           headline, kicker, marquee

quote      A customer review. Big quote mark, the words one by one, stars filling in, the name.
           quote    the review text (falls back to headline)
           name     who said it
           role     optional second line under the name, for example "Verified buyer"
           stars    0 to 5, halves allowed, default 5. Use 0 to hide the stars
           images   optional [face], shown as a small round picture above the name
           kicker, marquee

countdown  Big numbers inside a ring that drains. Dark background.
           count    counts count, ..., 2, 1 (default 3), one number per beat
           beat     seconds per number, default 1.0
           after    optional word shown when the count is over, for example "GO"
           value    use instead of count for "ends in N days": the number that stays on screen
           of       with value: the full amount, the ring drains from full to value / of
           unit     small label under the number, for example "DAYS LEFT"
           headline, kicker
           (the scene lasts 3.6 s unless the narration is longer, so keep count * beat near that)

zoom       One picture, a slow push in on a point, with labels that draw a thin line to details.
           images    [product]
           point     [x, y] from 0 to 1 inside the picture, where to push in, default [0.5, 0.5]
           zoom      how far to push in, default 1.6
           callouts  list of {"at": [x, y], "text": "Hand stitched", "to": [x, y]}
                     at is the detail, to (optional) is where the label sits, both 0 to 1
                     inside the picture as it is first shown
           focus     "centre" (default) or "top"
           headline, kicker, marquee

punch      Text only. One short line slammed in large, word by word, then an accent underline.
           headline   the line (keep it short, two to six words works best)
           highlight  optional word or words from the line to colour with the accent
           kicker, marquee

steps      Numbered steps appearing one by one (how to order). Up to 4.
           steps    list of strings, or of {"title": "...", "text": "..."}
           headline, kicker, marquee

stat       A big number counting up, with a caption.
           value     the number, or text such as "12,500+" or "4.9" (digits are found in it)
           prefix    optional text before the number, suffix optional text after it
           decimals  digits after the point, default taken from value
           start     where the count begins, default 0
           grouping  "western" 1,234,567 (default), "indian" 12,34,567 or "none"
           caption   the line under the number (falls back to headline)
           kicker, marquee
"""
import re

from .scenes import *  # noqa: F401,F403
from .scenes import CTOP, MARQUEE, PU, PX, PY, TOP, TW, TX, TY, U, WIDE, drift, ink, paper, ps, px, register, title

MID = H / 2


# ---------------------------------------------------------------- small drawing helpers

def fill(hex_colour, alpha=1.0):
    return skia.Paint(AntiAlias=True, Color=colour(hex_colour, alpha))


def stroke(hex_colour, width, alpha=1.0):
    paint = skia.Paint(AntiAlias=True, Color=colour(hex_colour, alpha), Style=skia.Paint.kStroke_Style, StrokeWidth=width)
    paint.setStrokeCap(skia.Paint.kRound_Cap)
    return paint


def lerp(a, b, k):
    return a + (b - a) * k


def images_of(scene):
    return scene.get("images") or []


def pair(value, default):
    """Read an [x, y] pair from the spec, falling back when it is missing or malformed."""
    try:
        return float(value[0]), float(value[1])
    except (TypeError, ValueError, IndexError, KeyError):
        return default


def number(value, default):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


_boxes = {}


def box(canvas, cx, cy, w, h, radius, hex_colour="#FFFFFF", alpha=1.0, scale=1.0, rot=0.0):
    """A rounded box with a soft shadow. The blur is slow, so each size is drawn once and kept."""
    if alpha <= 0.01 or scale <= 0.01:
        return
    w, h, radius = round(w), round(h), round(radius)
    key = (w, h, radius, hex_colour)
    if key not in _boxes:
        m = round(70 * U) + 2
        surface = skia.Surface(w + m * 2, h + m * 2)
        cv = surface.getCanvas()
        cv.clear(skia.ColorTRANSPARENT)
        soft = skia.Paint(AntiAlias=True, Color=skia.Color(20, 24, 40, 64),
                          MaskFilter=skia.MaskFilter.MakeBlur(skia.kNormal_BlurStyle, 18 * U))
        cv.drawRRect(skia.RRect.MakeRectXY(skia.Rect.MakeXYWH(m, m + 14 * U, w, h), radius, radius), soft)
        cv.drawRRect(skia.RRect.MakeRectXY(skia.Rect.MakeXYWH(m, m, w, h), radius, radius), fill(hex_colour))
        _boxes[key] = (surface.makeImageSnapshot(), m)
    img, m = _boxes[key]
    paint = skia.Paint(AntiAlias=True)
    paint.setAlphaf(clamp(alpha))
    canvas.save()
    canvas.translate(cx, cy)
    canvas.rotate(rot)
    canvas.scale(scale, scale)
    canvas.drawImage(img, -w / 2 - m, -h / 2 - m, SAMPLING, paint)
    canvas.restore()


def label_width(text, size, tracking=0):
    if tracking and not is_indic(text):
        return sum(measure(ch, "label", size) for ch in text) + tracking * (len(text) - 1)
    return measure(text, "label", size)


def chip(canvas, text, cx, cy, size, back, front, alpha=1.0, scale=1.0, tracking=0):
    """A small pill with a label in it. Returns its (width, height)."""
    w, h = label_width(text, size, tracking) + size * 1.5, size * 2.1
    if alpha > 0.01 and scale > 0.01 and text:
        canvas.save()
        canvas.translate(cx, cy)
        canvas.scale(scale, scale)
        canvas.drawRRect(skia.RRect.MakeRectXY(skia.Rect.MakeXYWH(-w / 2, -h / 2, w, h), h / 2, h / 2), fill(back, alpha))
        draw_text(canvas, text, 0, size * 0.36, "label", size, front, alpha, "centre", tracking)
        canvas.restore()
    return w, h


def word_gap(role, size):
    return measure("n n", role, size) - 2 * measure("n", role, size)


def fit_lines(text, role, size, width, max_lines, smallest):
    """Shrink the text until it fits in max_lines of this width. Returns (size, lines of words)."""
    width = round(width)
    while True:
        lines = wrap(text, role, size, width)
        widest = max((measure(w, role, size) for line in lines for w in line), default=0)
        if size <= smallest or (len(lines) <= max_lines and widest <= width):
            return size, lines
        size = max(smallest, int(size * 0.93))


def words_in(canvas, lines, t, x, y, role, size, hex_colour, start=0.3, each=0.06, step=1.25, alpha=1.0):
    """Lines centred on x, first baseline at y, each word rising in after the one before."""
    gap, n = word_gap(role, size), 0
    for row, words in enumerate(lines):
        total = sum(measure(w, role, size) for w in words) + gap * (len(words) - 1)
        at = x - total / 2
        for word in words:
            k = out_cubic((t - start - n * each) / 0.45)
            draw_text(canvas, word, at, y + row * size * step + (1 - k) * 40 * U, role, size, hex_colour, k * alpha)
            at += measure(word, role, size) + gap
            n += 1
    return n


def inner_of(w, h, border=14, radius=30):
    """The picture area inside a card of this size (the same inset cards.card uses)."""
    rect = skia.Rect.MakeXYWH(-w / 2 + border, -h / 2 + border, w - border * 2, h - border * 2)
    return rect, skia.RRect.MakeRectXY(rect, radius - border / 2, radius - border / 2)


def top_labels(canvas, scene, t, spec):
    """Kicker (in the accent colour) for the dark scenes, which have no paper() behind them."""
    kick = out_cubic((t - 0.15) / 0.5)
    y = (TOP + 64 * U) if WIDE else MID - 600 * U
    draw_text(canvas, scene.get("kicker", ""), TX, y + (1 - kick) * 20 * U, "label", px(34),
              spec["colors"]["accent"], kick, "centre", 6 * U)


# ---------------------------------------------------------------- compare

def scene_compare(canvas, scene, t, spec):
    paper(canvas, scene, t, spec)
    c = spec["colors"]
    pics = images_of(scene)
    if pics:
        before, after = pics[0], pics[-1]
        focus = scene.get("focus", "centre")
        w, h = ps(900), ps(860)
        k = out_back((t - 0.08) / 0.7)
        dy, grow = drift(t)
        cx, cy = PX, PY - 10 * PU + dy + (1 - clamp(k, 0, 1.1)) * 160 * U
        size, show = (0.88 + 0.12 * k) * grow, clamp(t / 0.25)
        card(canvas, before, cx, cy, w, h, scale=size, alpha=show, focus=focus)
        # Where the divider is, 0 = left edge, 1 = right edge. It starts at the right (all "before"),
        # wipes left to show the "after" picture, comes back to the middle, then sways a little.
        d = 1 - 0.88 * in_out((t - 0.75) / 0.75) + 0.38 * in_out((t - 1.55) / 0.6)
        d += 0.035 * math.sin((t - 2.15) * 1.5) * clamp((t - 2.15) / 0.6)
        rect, rounded = inner_of(w, h)
        split = rect.left() + rect.width() * d
        canvas.save()
        canvas.translate(cx, cy)
        canvas.scale(size, size)
        canvas.save()
        canvas.clipRRect(rounded, True)
        canvas.save()
        canvas.clipRect(skia.Rect.MakeLTRB(split, rect.top(), rect.right(), rect.bottom()), True)
        img = picture(after, int(rect.width()), int(rect.height()), focus)
        paint = skia.Paint(AntiAlias=True)
        paint.setAlphaf(show)
        canvas.drawImageRect(img, skia.Rect.MakeWH(img.width(), img.height()), rect, SAMPLING, paint)
        canvas.restore()
        labels = scene.get("labels") or ["BEFORE", "AFTER"]
        labels = [str(x) for x in labels] + ["", ""]
        pop, lsize = out_cubic((t - 0.55) / 0.4), max(1, round(28 * PU))
        lw = chip(canvas, labels[0], 0, 0, lsize, "#FFFFFF", c["ink"], 0)[0]
        chip(canvas, labels[0], rect.left() + 26 * PU + lw / 2, rect.top() + 56 * PU, lsize, "#FFFFFF", c["ink"],
             pop * clamp((d - 0.22) / 0.14) * 0.95, tracking=4 * PU)
        rw = chip(canvas, labels[1], 0, 0, lsize, c["accent"], c["ink"], 0)[0]
        chip(canvas, labels[1], rect.right() - 26 * PU - rw / 2, rect.top() + 56 * PU, lsize, c["accent"], c["ink"],
             pop * clamp((0.78 - d) / 0.14), tracking=4 * PU)
        canvas.drawRect(skia.Rect.MakeXYWH(split - 3 * PU, rect.top(), 6 * PU, rect.height()), fill("#FFFFFF", show))
        canvas.restore()
        # The round handle on the divider, with two small arrows.
        grip = out_back((t - 0.5) / 0.4)
        if grip > 0 and rect.left() < split < rect.right():
            canvas.save()
            canvas.translate(split, 0)
            canvas.scale(grip, grip)
            r = 34 * PU
            canvas.drawCircle(0, 3 * PU, r + 2 * PU, fill("#141828", 0.16))
            canvas.drawCircle(0, 0, r, fill("#FFFFFF"))
            canvas.drawCircle(0, 0, r - 5 * PU, stroke(c["accent"], 2.5 * PU))
            for side in (-1, 1):
                arrow = skia.Path()
                arrow.moveTo(side * 8 * PU, -8 * PU)
                arrow.lineTo(side * 17 * PU, 0)
                arrow.lineTo(side * 8 * PU, 8 * PU)
                canvas.drawPath(arrow, stroke(c["ink"], 3.5 * PU))
            canvas.restore()
        canvas.restore()
    title(canvas, scene.get("headline"), t, spec)


# ---------------------------------------------------------------- price

def scene_price(canvas, scene, t, spec):
    paper(canvas, scene, t, spec)
    c = spec["colors"]
    pics = images_of(scene)
    w, h = ps(780), ps(780)
    k = out_back((t - 0.08) / 0.7)
    dy, grow = drift(t)
    cx, cy = PX - 30 * PU, PY - 50 * PU + dy + (1 - clamp(k, 0, 1.1)) * 1300 * U
    tilt = -2 + 7 * (1 - k)
    if pics:
        card(canvas, pics[0], cx, cy, w, h, rot=tilt, scale=grow, focus=scene.get("focus", "centre"))

    # The round badge, stamped onto the top left corner.
    badge = str(scene.get("badge") or "")
    hit = t - 1.2
    if badge and hit > 0:
        land = out_cubic(hit / 0.2)
        r = 92 * PU
        bx, by = cx - w / 2 + 50 * PU, cy - h / 2 + 50 * PU
        ripple = clamp((hit - 0.16) / 0.5)
        if 0 < ripple < 1:                              # a ring spreads out where the stamp landed
            canvas.drawCircle(bx, by, r * (1 + 0.5 * out_cubic(ripple)), stroke(c["accent"], 4 * PU, 0.6 * (1 - ripple)))
        canvas.save()
        canvas.translate(bx, by)
        canvas.rotate(-12 + 1.5 * math.sin(t * 1.7))
        size = 1 + 1.3 * (1 - land) - 0.06 * math.sin(math.pi * clamp((hit - 0.2) / 0.25))
        canvas.scale(size, size)
        canvas.drawCircle(0, 5 * PU, r, fill("#141828", 0.18 * land))
        canvas.drawCircle(0, 0, r, fill(c["accent"], clamp(hit / 0.1)))
        canvas.drawCircle(0, 0, r - 10 * PU, stroke(c["ink"], 2 * PU, 0.55 * clamp(hit / 0.1)))
        bsize = max(1, round(54 * PU))
        while bsize > 18 and measure(badge, "display", bsize) > r * 1.5:
            bsize -= 2
        draw_text(canvas, badge, 0, bsize * 0.35, "display", bsize, c["ink"], clamp(hit / 0.1), "centre")
        canvas.restore()

    # The price tag: hangs from a pin near the bottom right corner and swings until it settles.
    price, old = str(scene.get("price") or ""), str(scene.get("old_price") or "")
    since = t - 0.8
    if price and since > 0:
        psize, osize = max(1, round(92 * PU)), max(1, round(40 * PU))
        tw = max(measure(price, "display", psize), measure(old, "label", osize) if old else 0) + 96 * PU
        th = (176 + (54 if old else 0)) * PU
        cord = 40 * PU
        pin_x = min(cx + w / 2 - 110 * PU, cx + w / 2 + 80 * PU - tw / 2)
        pin_y = cy + h / 2 - 190 * PU
        swing = 30 * math.exp(-2.3 * since) * math.cos(6.6 * since) + 1.8 * math.sin(t * 1.15)
        grow_in = out_back(since / 0.4)
        canvas.save()
        canvas.translate(pin_x, pin_y)
        canvas.rotate(swing)
        canvas.scale(grow_in, grow_in)
        canvas.drawLine(0, 0, 0, cord + 30 * PU, stroke(c["ink"], 3 * PU, 0.85))
        box(canvas, 0, cord + th / 2, tw, th, 24 * PU, c["ink"])
        canvas.drawCircle(0, cord + 30 * PU, 11 * PU, fill(c["paper"]))
        canvas.drawCircle(0, cord + 30 * PU, 11 * PU, stroke(c["accent"], 3 * PU))
        base = cord + th - 44 * PU
        if old:
            oy = cord + 92 * PU
            ow = measure(old, "label", osize)
            draw_text(canvas, old, 0, oy, "label", osize, mix(c["ink"], "#FFFFFF", 0.62), 1.0, "centre")
            cut = out_cubic((since - 0.55) / 0.35)
            if cut > 0:                                 # the strike through the old price draws itself
                x0, x1 = -ow / 2 - 8 * PU, ow / 2 + 8 * PU
                canvas.drawLine(x0, oy - osize * 0.22, lerp(x0, x1, cut), oy - osize * (0.22 + 0.2 * cut),
                                stroke(c["accent"], 4 * PU))
        draw_text(canvas, price, 0, base, "display", psize, "#FFFFFF", 1.0, "centre")
        canvas.restore()
        canvas.drawCircle(pin_x, pin_y, 9 * PU * clamp(grow_in), fill(c["accent"]))
    title(canvas, scene.get("headline"), t, spec)


# ---------------------------------------------------------------- quote

def star_path(r):
    path = skia.Path()
    for n in range(10):
        a = math.radians(-90 + n * 36)
        rr = r if n % 2 == 0 else r * 0.42
        (path.moveTo if n == 0 else path.lineTo)(math.cos(a) * rr, math.sin(a) * rr)
    path.close()
    return path


def scene_quote(canvas, scene, t, spec):
    paper(canvas, scene, t, spec, x=W / 2, top=CTOP)
    c = spec["colors"]
    text = str(scene.get("quote") or scene.get("headline") or "")
    name, role = str(scene.get("name") or ""), str(scene.get("role") or "")
    stars = clamp(number(scene.get("stars", 5), 5), 0, 5)
    face = images_of(scene)[:1]
    q = U * (1.1 if WIDE else 1.18)
    size, lines = fit_lines(text, "display", px(76 if WIDE else 80), (1400 if WIDE else 920) * U, 4 if WIDE else 7, px(38))
    step = size * 1.3
    # Stack the parts and centre the whole stack in the space under the kicker.
    mark_h, text_h = 125 * q, len(lines) * step
    stars_h = 120 * q if stars > 0 else 0
    face_h = 150 * q if face else 0
    name_h = (60 * q if name else 0) + (48 * q if role else 0)
    total = mark_h + text_h + stars_h + face_h + name_h
    y = MID + (60 if WIDE else 20) * U - total / 2

    k = out_back((t - 0.1) / 0.55)
    if k > 0:                                           # the big opening quote mark
        msize = max(1, round(300 * q))
        canvas.save()
        canvas.translate(W / 2, y + mark_h * 0.5 + drift(t)[0] * 0.6)
        canvas.scale(k, k)
        draw_text(canvas, "\u201c", 0, msize * 0.62, "display", msize, c["accent"], clamp(t / 0.3), "centre")
        canvas.restore()
    y += mark_h
    count = words_in(canvas, lines, t, W / 2, y + size * 0.95, "display", size, c["ink"], start=0.35, each=0.055, step=1.3)
    y += text_h
    after = min(0.35 + count * 0.055 + 0.15, 2.0)        # the stars never wait longer than this
    if stars > 0:
        r, gap = 26 * q, 66 * q
        shape = star_path(r)
        for n in range(5):
            sx, sy = W / 2 + (n - 2) * gap, y + 66 * q
            canvas.save()
            canvas.translate(sx, sy)
            canvas.drawPath(shape, fill(mix(c["paper"], c["ink"], 0.13), out_cubic((t - 0.5) / 0.5)))
            part = clamp(stars - n)
            pop = out_back((t - after - n * 0.11) / 0.4)
            if part > 0 and pop > 0:
                twinkle = 1 + 0.05 * math.sin(t * 2.2 + n * 1.3) * clamp(t - after - 1)
                canvas.scale(pop * twinkle, pop * twinkle)
                canvas.clipRect(skia.Rect.MakeLTRB(-r, -r, -r + 2 * r * part, r), True)
                canvas.drawPath(shape, fill(c["accent"]))
            canvas.restore()
        y += stars_h
    shown = out_cubic((t - after - 0.45) / 0.5)
    if face:
        side = max(2, round(124 * q))
        card(canvas, face[0], W / 2, y + 66 * q, side, side, scale=max(0, out_back((t - after - 0.35) / 0.45)),
             border=max(2, px(7)), radius=side // 2, focus="top")
        y += face_h
    if name:
        draw_text(canvas, name, W / 2, y + (40 + (1 - shown) * 18) * q, "label", max(1, round(36 * q)), c["ink"], shown, "centre", 5 * q)
        y += 60 * q
    if role:
        late = out_cubic((t - after - 0.6) / 0.5)
        draw_text(canvas, role, W / 2, y + 28 * q, "label", max(1, round(29 * q)), mix(c["ink"], c["paper"], 0.4), late, "centre", 2 * q)


# ---------------------------------------------------------------- countdown

def scene_countdown(canvas, scene, t, spec):
    c = spec["colors"]
    ink(canvas, spec, t)
    split = WIDE and bool(scene.get("headline") or scene.get("kicker"))
    radius = (300 if split else 310) * U
    cx = PX if split else W / 2
    cy = MID if WIDE else MID - 150 * U
    unit = str(scene.get("unit") or "")

    if scene.get("value") is not None:                  # "ends in N days": drain to value / of and stay
        value = number(scene.get("value"), 1)
        whole = max(number(scene.get("of"), value * 4 / 3 or 1), value, 1e-6)
        k = in_out((t - 0.45) / 1.5)
        left = lerp(1.0, value / whole, k)
        shown = str(int(round(lerp(whole, value, k))))
        widest = str(int(round(whole)))
        local, last, word = t, None, None
    else:                                               # 3, 2, 1
        count = max(1, int(number(scene.get("count"), 3)))
        beat = max(0.2, number(scene.get("beat"), 1.0))
        i = min(int(t / beat), count - 1)
        local = t - i * beat
        shown, widest = str(count - i), str(count)
        last = str(count - i + 1) if i > 0 else None
        left = 1 - clamp(t / (count * beat))
        word = str(scene.get("after") or "")
        if word and t >= count * beat:
            last, shown, widest, local = "1", word, word, t - count * beat

    appear = out_back(t / 0.6)
    canvas.save()
    canvas.translate(cx, cy + drift(t)[0] * 0.5)
    canvas.scale(0.8 + 0.2 * appear, 0.8 + 0.2 * appear)
    # Twelve small marks turning slowly round the ring, then the ring itself.
    canvas.save()
    canvas.rotate(t * 6)
    for n in range(12):
        canvas.rotate(30)
        canvas.drawLine(0, -radius - 34 * U, 0, -radius - (58 if n % 3 == 2 else 46) * U,
                        stroke("#FFFFFF", 3 * U, 0.22 * clamp(t / 0.5)))
    canvas.restore()
    canvas.drawCircle(0, 0, radius, stroke("#FFFFFF", 10 * U, 0.10 * clamp(t / 0.4)))
    if left > 0.002:
        arc = skia.Rect.MakeLTRB(-radius, -radius, radius, radius)
        sweep = 360 * left
        canvas.drawArc(arc, -90 + (360 - sweep), sweep, False, stroke(c["accent"], 14 * U, clamp(t / 0.3)))
        head = math.radians(-90 + (360 - sweep))
        canvas.drawCircle(math.cos(head) * radius, math.sin(head) * radius, 13 * U, fill("#FFFFFF", clamp(t / 0.3)))
    if last is not None and local < 0.5:                # a soft ring pulses out on every beat
        canvas.drawCircle(0, 0, radius * (1 + 0.14 * out_cubic(local / 0.5)), stroke(c["accent"], 3 * U, 0.5 * (1 - local / 0.5)))

    size = px(360)
    while size > 40 and measure(widest, "display", size) > radius * 1.45:
        size = int(size * 0.92)
    lift = -34 * U if unit else 0
    base = size * 0.35 + lift
    if last is not None and local < 0.22:               # the number before grows and fades away
        f = local / 0.22
        canvas.save()
        canvas.scale(1 + 0.5 * f, 1 + 0.5 * f)
        draw_text(canvas, last, 0, base, "display", size if len(last) <= len(widest) else px(360), "#FFFFFF", (1 - f) * 0.7, "centre")
        canvas.restore()
    if last is None:
        grow, see = 1.0, clamp(t / 0.3)
    else:
        grow, see = 0.55 + 0.45 * out_back(local / 0.32), clamp(local / 0.12)
    canvas.save()
    canvas.scale(grow, grow)
    draw_text(canvas, shown, 0, base, "display", size, "#FFFFFF", see, "centre")
    canvas.restore()
    if unit:
        usize = px(32)
        while usize > 14 and label_width(unit, usize, 7 * U) > radius * 1.5:
            usize -= 2
        draw_text(canvas, unit, 0, radius * 0.62, "label", usize, c["accent"], out_cubic((t - 0.4) / 0.5), "centre", 7 * U)
    canvas.restore()

    top_labels(canvas, scene, t, spec)
    if split:
        title(canvas, scene.get("headline"), t, spec, "#FFFFFF", size=74, start=0.4)
    else:
        title(canvas, scene.get("headline"), t, spec, "#FFFFFF", size=74, start=0.4, x=W / 2, y=MID + 330 * U)


# ---------------------------------------------------------------- zoom

def scene_zoom(canvas, scene, t, spec):
    paper(canvas, scene, t, spec)
    c = spec["colors"]
    pics = images_of(scene)
    if pics:
        focus = scene.get("focus", "centre")
        w, h = ps(900), ps(860)
        k = out_back((t - 0.08) / 0.7)
        dy, grow = drift(t)
        cx, cy = PX, PY - 10 * PU + dy * 0.6 + (1 - clamp(k, 0, 1.1)) * 160 * U
        size, show = 0.88 + 0.12 * k, clamp(t / 0.25)
        card(canvas, pics[0], cx, cy, w, h, scale=size, alpha=show, focus=focus)
        rect, rounded = inner_of(w, h)
        iw, ih = rect.width(), rect.height()
        far = max(1.0, number(scene.get("zoom"), 1.6))
        fx, fy = pair(scene.get("point"), (0.5, 0.5))
        fx, fy = rect.left() + clamp(fx) * iw, rect.top() + clamp(fy) * ih
        # The push in: most of it early, then it never quite stops.
        z_end = far
        z = 1 + (far - 1) * in_out((t - 0.35) / 1.7) + 0.012 * max(0.0, t - 2.05)

        def place(ax, ay, zoom):
            """Where a point of the picture (0 to 1) is on the card at this zoom."""
            return (fx + (rect.left() + ax * iw - fx) * zoom, fy + (rect.top() + ay * ih - fy) * zoom)

        canvas.save()
        canvas.translate(cx, cy)
        canvas.scale(size, size)
        canvas.save()
        canvas.clipRRect(rounded, True)
        sharp = min(far, 2.0)                           # a bigger copy so the close view stays crisp
        img = picture(pics[0], int(iw * sharp), int(ih * sharp), focus)
        x0, y0 = place(0, 0, z)
        paint = skia.Paint(AntiAlias=True)
        paint.setAlphaf(show)
        canvas.drawImageRect(img, skia.Rect.MakeWH(img.width(), img.height()), skia.Rect.MakeXYWH(x0, y0, iw * z, ih * z),
                             SAMPLING, paint)
        canvas.restore()

        # First decide where every label sits (from where its detail ends up, so labels never move
        # with the zoom). Each label tries a few spots round its detail and takes the first one
        # that covers no other label and no detail.
        lsize, edge, placed = max(1, round(34 * PU)), 22 * PU, []
        calls = [call for call in (scene.get("callouts") or [])[:4] if isinstance(call, dict)]
        ends = [place(*pair(call.get("at"), (0.5, 0.5)), z_end) for call in calls]
        for n, call in enumerate(calls):
            words = str(call.get("text") or "")
            ax, ay = pair(call.get("at"), (0.5, 0.5))
            ex, ey = ends[n]
            lw, lh = label_width(words, lsize) + lsize * 1.5, lsize * 2.1
            lo, hi = rect.top() + lh / 2 + edge, rect.bottom() - lh / 2 - edge
            side = 1 if ex < 0 else -1                  # lean towards the middle of the picture
            tries = [(side * 110, -150), (side * 110, 150), (-side * 110, -150), (-side * 110, 150),
                     (side * 300, 0), (-side * 300, 0), (side * 260, -260), (side * 260, 260)]
            if call.get("to") is not None:
                tx_, ty_ = pair(call.get("to"), (0.5, 0.5))
                tries = [((rect.left() + tx_ * iw - ex) / PU, (rect.top() + ty_ * ih - ey) / PU)]
            spot = None
            for dx, dy_ in tries:
                lx = clamp(ex + dx * PU, rect.left() + lw / 2 + edge, rect.right() - lw / 2 - edge)
                ly = clamp(ey + dy_ * PU, lo, hi)
                on_label = any(abs(o[1] - lx) < (o[3] + lw) / 2 + 12 * PU and abs(o[2] - ly) < lh + 10 * PU for o in placed)
                on_detail = any(abs(qx - lx) < lw / 2 + 26 * PU and abs(qy - ly) < lh / 2 + 26 * PU for qx, qy in ends)
                if spot is None:
                    spot = (lx, ly)
                if not on_label and not on_detail:
                    spot = (lx, ly)
                    break
            placed.append((n, spot[0], spot[1], lw, lh, words, ax, ay))

        for n, lx, ly, lw, lh, words, ax, ay in placed:
            px_, py_ = place(ax, ay, z)
            if not (rect.left() < px_ < rect.right() and rect.top() < py_ < rect.bottom()):
                continue
            begin = 1.15 + n * 0.42
            line = out_cubic((t - begin) / 0.4)
            if line <= 0:
                continue
            ly += math.sin(t * 1.5 + n * 2.1) * 4 * PU   # the label floats a little
            end_y = ly + (lh / 2 if ly < py_ else -lh / 2)
            beat = ((t - begin) % 1.8) / 1.8             # a ring keeps pulsing on the detail
            canvas.drawCircle(px_, py_, (12 + 26 * beat) * PU, stroke("#FFFFFF", 2.5 * PU, 0.7 * (1 - beat)))
            if words:
                canvas.drawLine(px_, py_, lerp(px_, lx, line), lerp(py_, end_y, line), stroke("#FFFFFF", 3 * PU, 0.95))
            dot = out_back((t - begin) / 0.3)
            canvas.drawCircle(px_, py_, 13 * PU * dot, fill("#FFFFFF"))
            canvas.drawCircle(px_, py_, 7 * PU * dot, fill(c["accent"]))
            if words:
                grow_in = out_back((t - begin - 0.28) / 0.35)
                if grow_in > 0:
                    canvas.save()
                    canvas.translate(lx, ly)
                    canvas.scale(grow_in, grow_in)
                    canvas.drawRRect(skia.RRect.MakeRectXY(skia.Rect.MakeXYWH(-lw / 2, -lh / 2 + 4 * PU, lw, lh), lh / 2, lh / 2),
                                     fill("#141828", 0.2))
                    canvas.restore()
                    chip(canvas, words, lx, ly, lsize, "#FFFFFF", c["ink"], clamp((t - begin - 0.28) / 0.15), grow_in)
        canvas.restore()
    title(canvas, scene.get("headline"), t, spec)


# ---------------------------------------------------------------- punch

def plain(word):
    return re.sub(r"[^\w]", "", word, flags=re.UNICODE).lower()


def scene_punch(canvas, scene, t, spec):
    paper(canvas, scene, t, spec, x=W / 2, top=CTOP)
    c = spec["colors"]
    text = str(scene.get("headline") or "")
    if not text:
        return
    marked = {plain(w) for w in str(scene.get("highlight") or "").split()}
    width, tall = (1560 if WIDE else 940) * U, (560 if WIDE else 860) * U
    size = px(250)
    while True:                                         # the biggest size whose lines fit the space
        lines = wrap(text, "display", size, round(width))
        widest = max(measure(w, "display", size) for line in lines for w in line)
        if size <= px(60) or (widest <= width and len(lines) * size * 1.1 <= tall):
            break
        size = int(size * 0.94)
    step, gap = size * 1.1, word_gap("display", size)
    count = sum(len(line) for line in lines)
    each = 0.26 if count <= 5 else 0.17
    mid = MID + (50 if WIDE else 30) * U
    first = mid - (len(lines) - 1) * step / 2 + size * 0.35
    # Every landing gives the whole block a short shake.
    shake_x = shake_y = 0.0
    for n in range(count):
        since = t - (0.25 + n * each) - 0.13
        if since > 0:
            jolt = 9 * U * math.exp(-since * 11) * math.cos(since * 60)
            shake_y += jolt
            shake_x += jolt * (0.5 if n % 2 else -0.5)
    swell = 1 + 0.012 * min(t, 6)
    canvas.save()
    canvas.translate(W / 2 + shake_x, mid + shake_y)
    canvas.scale(swell, swell)
    canvas.translate(-W / 2, -mid)
    n = 0
    for row, words in enumerate(lines):
        total = sum(measure(w, "display", size) for w in words) + gap * (len(words) - 1)
        x = W / 2 - total / 2
        for word in words:
            wide = measure(word, "display", size)
            since = t - (0.25 + n * each)
            if since > 0:
                slam = 1 + 1.6 * (1 - out_cubic(since / 0.15)) - 0.05 * math.sin(math.pi * clamp((since - 0.13) / 0.22))
                canvas.save()
                canvas.translate(x + wide / 2, first + row * step - size * 0.35)
                canvas.scale(slam, slam)
                draw_text(canvas, word, -wide / 2, size * 0.35, "display", size,
                          c["accent"] if plain(word) in marked else c["ink"], clamp(since / 0.07))
                canvas.restore()
            x += wide + gap
            n += 1
    # The underline runs under the last line, left to right, once the last word has landed.
    done = out_cubic((t - (0.25 + count * each) - 0.05) / 0.4)
    if done > 0:
        last = lines[-1]
        total = sum(measure(w, "display", size) for w in last) + gap * (len(last) - 1)
        y = first + (len(lines) - 1) * step + size * 0.3
        canvas.drawRRect(skia.RRect.MakeRectXY(skia.Rect.MakeXYWH(W / 2 - total / 2, y, total * done, max(6 * U, size * 0.075)),
                                               4 * U, 4 * U), fill(c["accent"]))
    canvas.restore()


# ---------------------------------------------------------------- steps

def step_parts(item):
    if isinstance(item, dict):
        return str(item.get("title") or ""), str(item.get("text") or "")
    return str(item), ""


def scene_steps(canvas, scene, t, spec):
    paper(canvas, scene, t, spec, x=W / 2, top=CTOP)
    c = spec["colors"]
    items = [step_parts(x) for x in (scene.get("steps") or [])[:4]]
    count = len(items)
    muted = mix(c["ink"], c["paper"], 0.38)
    if WIDE:
        title(canvas, scene.get("headline"), t, spec, size=68, start=0.25, x=W / 2, y=MID - 215 * U, width=W - 300 * U)
    else:
        title(canvas, scene.get("headline"), t, spec, size=76, start=0.25, x=W / 2, y=MID - 500 * U)
    if not count:
        return
    r = (56 if WIDE else 64) * U
    if WIDE:
        space = 44 * U
        bw = min(560 * U, (W - 180 * U - (count - 1) * space) / count)
        bh = 400 * U
        spots = [(W / 2 + (n - (count - 1) / 2) * (bw + space), MID + 185 * U) for n in range(count)]
    else:
        bw, bh = min(960 * U, W - 100 * U), (250 if count <= 3 else 200) * U
        space = (56 if count <= 3 else 40) * U
        spots = [(W / 2, MID + 130 * U + (n - (count - 1) / 2) * (bh + space)) for n in range(count)]

    def centre(n):
        """The middle of the numbered circle of step n, with its float."""
        x, y = spots[n]
        y += drift(t, n)[0] * 0.5
        return (x, y - bh / 2) if WIDE else (x - bw / 2 + 118 * U, y)

    # Thin lines join one number to the next, drawn as the next step arrives.
    for n in range(1, count):
        k = out_cubic((t - (0.55 + n * 0.55)) / 0.4)
        if k > 0:
            (x0, y0), (x1, y1) = centre(n - 1), centre(n)
            if WIDE:
                x0, x1 = x0 + r + 14 * U, x1 - r - 14 * U
            else:
                y0, y1 = y0 + r + 10 * U, y1 - r - 10 * U
            canvas.drawLine(x0, y0, lerp(x0, x1, k), lerp(y0, y1, k), stroke(c["accent"], 3 * U, 0.75))
    for n, (head, body) in enumerate(items):
        begin = 0.55 + n * 0.55
        k = out_back((t - begin) / 0.6)
        see = clamp((t - begin) / 0.22)
        if see <= 0:
            continue
        x, y = spots[n]
        y += drift(t, n)[0] * 0.5
        slide = (1 - clamp(k, 0, 1.1))
        bx, by = (x, y + slide * 220 * U) if WIDE else (x + slide * 420 * U, y)
        box(canvas, bx, by, bw, bh, 34 * U, "#FFFFFF", see)
        canvas.save()
        canvas.translate(bx - x, by - y)
        if WIDE:                                        # words centred under the number
            room = bw - 70 * U
            hsize, hlines = fit_lines(head, "display", px(54), room, 2 if body else 3, px(30))
            bsize, blines = fit_lines(body, "label", px(32), room, 2, px(22)) if body else (px(32), [])
            block = len(hlines) * hsize * 1.2 + (len(blines) * bsize * 1.4 + 14 * U if blines else 0)
            top = y + 30 * U - block / 2
            for row, words in enumerate(hlines):
                draw_text(canvas, " ".join(words), x, top + hsize * 0.9 + row * hsize * 1.2, "display", hsize, c["ink"], see, "centre")
            for row, words in enumerate(blines):
                draw_text(canvas, " ".join(words), x, top + len(hlines) * hsize * 1.2 + 14 * U + bsize * 0.95 + row * bsize * 1.4,
                          "label", bsize, muted, see, "centre")
        else:                                           # words to the right of the number
            left = x - bw / 2 + 218 * U
            room = bw - 218 * U - 44 * U
            hsize, hlines = fit_lines(head, "display", px(60), room, 1 if body else 2, px(46))
            if len(hlines) > 1 or measure(head, "display", hsize) > room:     # too long for one line: use two
                hsize, hlines = fit_lines(head, "display", px(46), room, 2, px(30))
            bsize, blines = fit_lines(body, "label", px(36 if len(hlines) == 1 else 30), room, 2, px(22)) if body else (px(36), [])
            block = len(hlines) * hsize * 1.2 + (len(blines) * bsize * 1.4 + 6 * U if blines else 0)
            top = y - block / 2
            for row, words in enumerate(hlines):
                draw_text(canvas, " ".join(words), left, top + hsize * 0.92 + row * hsize * 1.2, "display", hsize, c["ink"], see)
            for row, words in enumerate(blines):
                draw_text(canvas, " ".join(words), left, top + len(hlines) * hsize * 1.2 + 6 * U + bsize * 0.95 + row * bsize * 1.4,
                          "label", bsize, muted, see)
        canvas.restore()
        # The number, popping in just after its box.
        nx, ny = centre(n)
        pop = out_back((t - begin - 0.14) / 0.42)
        if pop > 0:
            canvas.save()
            canvas.translate(nx + bx - x, ny + by - y)
            canvas.scale(pop, pop)
            canvas.drawCircle(0, 4 * U, r, fill("#141828", 0.16))
            canvas.drawCircle(0, 0, r, fill(c["ink"]))
            canvas.drawCircle(0, 0, r - 7 * U, stroke(c["accent"], 2 * U, 0.9))
            draw_text(canvas, str(n + 1), 0, r * 0.36, "display", max(1, round(r)), "#FFFFFF", 1.0, "centre")
            canvas.restore()


# ---------------------------------------------------------------- stat

def group_digits(whole, grouping):
    if grouping == "none" or len(whole) <= 3:
        return whole
    if grouping == "indian":                            # last three, then twos: 12,34,567
        head, parts = whole[:-3], [whole[-3:]]
        while head:
            parts.insert(0, head[-2:])
            head = head[:-2]
        return ",".join(parts)
    return f"{int(whole):,}"


def number_text(value, decimals, grouping):
    whole, _, part = f"{abs(value):.{decimals}f}".partition(".")
    return ("-" if value < 0 else "") + group_digits(whole, grouping) + ("." + part if part else "")


def scene_stat(canvas, scene, t, spec):
    paper(canvas, scene, t, spec, x=W / 2, top=CTOP)
    c = spec["colors"]
    prefix, suffix = str(scene.get("prefix") or ""), str(scene.get("suffix") or "")
    raw = scene.get("value", 0)
    grouping = scene.get("grouping", "western")
    decimals = scene.get("decimals")
    if isinstance(raw, str):                            # "12,500+" or "Rs. 4.9 lakh": find the digits
        found = re.search(r"\d[\d,]*(?:\.\d+)?", raw)
        if found:
            prefix, suffix = prefix + raw[:found.start()], raw[found.end():] + suffix
            digits = found.group().replace(",", "")
            if decimals is None:
                decimals = len(digits.partition(".")[2])
            value = float(digits)
        else:
            prefix, value = prefix + raw, None
    else:
        value = number(raw, 0)
        if decimals is None:
            decimals = 0 if float(value).is_integer() else 1
    decimals = int(clamp(number(decimals, 0), 0, 4))
    begin = number(scene.get("start"), 0)
    k = out_cubic((t - 0.35) / 1.5)
    final = number_text(value, decimals, grouping) if value is not None else ""
    now = number_text(lerp(begin, value, k), decimals, grouping) if value is not None else ""
    now = now[-len(final):].rjust(len(final)) if final else ""

    # One size for the whole count. Digits sit in equal slots so the number does not wobble as it runs.
    room = (1500 if WIDE else 940) * U
    size = px(300)
    while True:
        slot = max(measure(d, "display", size) for d in "0123456789")
        widths = [slot if ch.isdigit() else measure(ch, "display", size) for ch in final]
        small = max(1, round(size * 0.62))              # prefix and suffix are smaller, in the accent
        pw = measure(prefix.strip(), "display", small) + size * 0.08 if prefix.strip() else 0
        sw = measure(suffix.strip(), "display", small) + size * 0.06 if suffix.strip() else 0
        total = pw + sum(widths) + sw
        if total <= room or size <= px(70):
            break
        size = int(size * 0.94)
    caption = str(scene.get("caption") or scene.get("headline") or "")
    base = MID + ((70 if caption else 110) if WIDE else 20) * U
    rise = out_cubic((t - 0.2) / 0.5)
    land = 1 + 0.05 * math.sin(math.pi * clamp((t - 1.8) / 0.32)) + 0.006 * math.sin(t * 1.4)
    canvas.save()
    canvas.translate(W / 2, base - size * 0.35 + (1 - rise) * 70 * U + drift(t)[0] * 0.4)
    canvas.scale(land, land)
    settle = in_out((t - 1.5) / 0.45)                   # the slots close up to normal spacing at the end
    widths = [lerp(wide, measure(ch, "display", size), settle) for ch, wide in zip(final, widths)]
    total = pw + sum(widths) + sw
    x = -total / 2
    if pw:
        draw_text(canvas, prefix.strip(), x, size * 0.35, "display", small, c["accent"], rise)
        x += pw
    for ch, wide, live in zip(final, widths, now):
        if live != " ":
            draw_text(canvas, live, x + wide / 2, size * 0.35, "display", size, c["ink"], rise, "centre")
        x += wide
    if sw:
        pop = out_back((t - 1.55) / 0.4)                # the suffix pops on as the count lands
        if pop > 0:
            canvas.save()
            canvas.translate(x + sw / 2 + size * 0.03, size * 0.35 - small * 0.35)
            canvas.scale(pop, pop)
            draw_text(canvas, suffix.strip(), 0, small * 0.35, "display", small, c["accent"], 1.0, "centre")
            canvas.restore()
    canvas.restore()
    bar = in_out((t - 1.5) / 0.6)
    y = base + size * 0.24
    canvas.drawRect(skia.Rect.MakeXYWH(W / 2 - 130 * U * bar, y, 260 * U * bar, 6 * U), fill(c["accent"]))
    csize, lines = fit_lines(caption, "display", px(58), (1300 if WIDE else 880) * U, 3, px(36))
    words_in(canvas, lines, t, W / 2, y + 40 * U + csize * 1.15, "display", csize, c["ink"], start=1.15, each=0.07, step=1.25)


register("compare", scene_compare, 3.6)
register("price", scene_price, 3.4)
register("quote", scene_quote, 4.0)
register("countdown", scene_countdown, 3.6, dark=True)
register("zoom", scene_zoom, 3.8)
register("punch", scene_punch, 2.6)
register("steps", scene_steps, 3.6)
register("stat", scene_stat, 3.4)
