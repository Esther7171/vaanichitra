"""Drawn animation in an old engraving look: Icarus flies, burns and falls.

Nothing here uses a photo or a painting. The sky, the clouds, the sun, the sea, the fire and the
figure are all drawn as shapes with ink outlines and hatch lines, and the figure is a small rig:
joints whose angles are functions of time, with feathers, hair and cloth that lag behind.

Scene types:

  toon_fly    He flies up through storm clouds toward the sun. Wings flap with follow-through.
  toon_burn   Close to the sun. Wax drips, feather tips glow, the wings catch fire and shed feathers.
              burn_at    second the fire starts (default 0.5)
  toon_fall   Burnt wing frames, he falls on his back laughing, feathers and clouds rush up.
  toon_sea    Sunset sea. A small figure drops in, a splash, feathers drift down.
              splash_at  second he hits the water (default 1.3)
              end_line   small line at the bottom, for example "Made with Vaanichitra"
              end_at     second the end line appears (default 2.4)

Every type takes:
  skin, hair, tunic, wing, strap, ink   colours of the figure (hex)
  sky                                   three colours, top to bottom, to replace the scene's own sky
  tint                                  colour washed over the picture, with tint_level 0 to 1
  caption, caption_at, caption_span, caption_y, caption_size    as in the film scenes
  captions    a list, for more than one line in a scene: {"text", "at", "span", "out", "y"}.
              "out" is the second the line fades away. *Stars* mark words in the accent colour.

Put "transition": "fade" on each scene so they dissolve into each other.
"""
import math

from .core import *  # noqa: F401,F403
from .scenes import register
from .scenes_film import _rand, _vignette
from .text import draw_text, measure, wrap

_cache = {}
INK = "#1B1820"
U = min(W, H) / 1080.0                                 # one design pixel


# ---------------------------------------------------------------- small helpers

N32 = skia.ImageInfo.MakeN32Premul(1, 1).colorType()   # the byte order skia draws fastest on this machine


def _image(px):
    """Numpy pixels (red, green, blue, alpha, colours already multiplied by alpha) to a skia image that draws fast."""
    px = np.ascontiguousarray(px[..., [2, 1, 0, 3]] if N32 == skia.kBGRA_8888_ColorType else px, dtype=np.uint8)
    return skia.Image.fromarray(px, colorType=N32, alphaType=skia.kPremul_AlphaType)


def _noise(x, seed=0.0):
    """Smooth wobble between -1 and 1."""
    return (math.sin(x + seed * 12.3) + 0.6 * math.sin(x * 2.3 + seed * 7.1) + 0.3 * math.sin(x * 4.7 + seed * 3.3)) / 1.9


def _lerp(a, b, k):
    return a + (b - a) * k


def _smooth(x):
    x = clamp(x)
    return x * x * (3 - 2 * x)


def _fill(hex_colour, alpha=1.0):
    return skia.Paint(AntiAlias=True, Color=colour(hex_colour, alpha))


def _line(hex_colour, width, alpha=1.0):
    return skia.Paint(AntiAlias=True, Color=colour(hex_colour, alpha), Style=skia.Paint.kStroke_Style,
                      StrokeWidth=width, StrokeCap=skia.Paint.kRound_Cap, StrokeJoin=skia.Paint.kRound_Join)


def _poly(points):
    """A closed shape through the points, always wound the same way so shapes can be joined."""
    area = sum(points[i][0] * points[(i + 1) % len(points)][1] - points[(i + 1) % len(points)][0] * points[i][1]
               for i in range(len(points)))
    if area < 0:
        points = points[::-1]
    path = skia.Path()
    path.moveTo(*points[0])
    for p in points[1:]:
        path.lineTo(*p)
    path.close()
    return path


def _round(points):
    """A closed soft shape: the points are corners and the curve runs through the middles between them."""
    area = sum(points[i][0] * points[(i + 1) % len(points)][1] - points[(i + 1) % len(points)][0] * points[i][1]
               for i in range(len(points)))
    if area < 0:
        points = points[::-1]
    n = len(points)
    mids = [((points[i][0] + points[(i + 1) % n][0]) / 2, (points[i][1] + points[(i + 1) % n][1]) / 2) for i in range(n)]
    path = skia.Path()
    path.moveTo(*mids[-1])
    for i in range(n):
        path.quadTo(points[i][0], points[i][1], mids[i][0], mids[i][1])
    path.close()
    return path


def _disc(c, r, n=18):
    return _poly([(c[0] + r * math.cos(math.tau * k / n), c[1] + r * math.sin(math.tau * k / n)) for k in range(n)])


def _seg(a, b, ra, rb, bulge=0.0, n=7):
    """A limb between two joints: wide ra at a, rb at b, with a muscle bulge in the middle."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    ln = math.hypot(dx, dy) or 1.0
    ux, uy = dx / ln, dy / ln
    nx, ny = -uy, ux
    pts = []
    for k in range(n + 1):
        s = k / n
        r = ra + (rb - ra) * s + bulge * math.sin(math.pi * s)
        pts.append((a[0] + dx * s + nx * r, a[1] + dy * s + ny * r))
    for k in range(1, 5):
        an = math.pi * k / 5
        pts.append((b[0] + (nx * math.cos(an) + ux * math.sin(an)) * rb, b[1] + (ny * math.cos(an) + uy * math.sin(an)) * rb))
    for k in range(n, -1, -1):
        s = k / n
        r = ra + (rb - ra) * s + bulge * 0.6 * math.sin(math.pi * s)
        pts.append((a[0] + dx * s - nx * r, a[1] + dy * s - ny * r))
    for k in range(1, 5):
        an = math.pi * k / 5
        pts.append((a[0] + (-nx * math.cos(an) - ux * math.sin(an)) * ra, a[1] + (-ny * math.cos(an) - uy * math.sin(an)) * ra))
    return _poly(pts)


def _join(*paths):
    out = skia.Path()
    for p in paths:
        out.addPath(p)
    return out


def _hatch(box, angle, gap):
    """Parallel lines covering a box, as one path."""
    ca, sa = math.cos(math.radians(angle)), math.sin(math.radians(angle))
    cx, cy = box.centerX(), box.centerY()
    reach = math.hypot(box.width(), box.height()) / 2 + gap
    path = skia.Path()
    k = -reach
    while k <= reach:
        ox, oy = cx - sa * k, cy + ca * k
        path.moveTo(ox - ca * reach, oy - sa * reach)
        path.lineTo(ox + ca * reach, oy + sa * reach)
        k += gap
    return path


def _part(canvas, path, base, shade, light, pal, depth=16, rim=7, gap=9, angle=38, edge=5.0, hatch=True):
    """One body part: ink outline, flat colour, a shade tone with hatch lines away from the light, a rim toward it."""
    canvas.drawPath(path, _line(pal["ink"], edge * 2))
    canvas.drawPath(path, _fill(base))
    lx, ly = light
    canvas.save()
    canvas.clipPath(path, skia.ClipOp.kIntersect, True)
    lit = skia.Path(path)
    lit.offset(lx * depth, ly * depth)
    canvas.save()
    canvas.clipPath(lit, skia.ClipOp.kDifference, True)
    canvas.drawPaint(_fill(shade))
    if hatch:
        canvas.drawPath(_hatch(path.getBounds(), angle, gap), _line(pal["ink"], 2.6, 0.7))
    canvas.restore()
    if rim:
        dark = skia.Path(path)
        dark.offset(-lx * rim, -ly * rim)
        canvas.clipPath(dark, skia.ClipOp.kDifference, True)
        canvas.drawPaint(_fill(pal["rim"], 0.85))
    canvas.restore()


def _palette(scene):
    return {"ink": scene.get("ink", INK), "skin": scene.get("skin", "#E6D3B3"), "hair": scene.get("hair", "#4A3526"),
            "tunic": scene.get("tunic", "#F1E8D2"), "wing": scene.get("wing", "#F3ECD8"),
            "strap": scene.get("strap", "#8A5A34"), "rim": scene.get("rim", "#FFE9A8"),
            "char": "#2A2224", "wax": "#F6DE96"}


# ---------------------------------------------------------------- the figure

FEATHERS = 19                                          # flight feathers on one wing
UPPER, FORE, TIP = 170.0, 160.0, 210.0                 # arm bones and the wing frame past the hand


def _bend(x, y, bend):
    """A point on the chest, moved by the bend of the spine (more bend higher up)."""
    a = math.radians(bend) * clamp(-y / 330.0, 0, 1.2)
    return x * math.cos(a) - y * math.sin(a), x * math.sin(a) + y * math.cos(a)


def _dir(a, side, bend=0.0):
    """Unit vector for a wing or arm angle: 0 points straight out to the side, plus is up."""
    a = math.radians(a)
    x, y = side * math.cos(a), -math.sin(a)
    b = math.radians(bend)
    return x * math.cos(b) - y * math.sin(b), x * math.sin(b) + y * math.cos(b)


def _bones(pose, side, t):
    """Shoulder, elbow, wrist and wing tip, in the figure's own space."""
    a1, a2, a3 = pose["arms"](t, side)
    s = _bend(side * 150, -285, pose["bend"])
    d1, d2, d3 = (_dir(a, side, pose["bend"]) for a in (a1, a2, a3))
    e = (s[0] + d1[0] * UPPER, s[1] + d1[1] * UPPER)
    w = (e[0] + d2[0] * FORE, e[1] + d2[1] * FORE)
    tip = (w[0] + d3[0] * TIP, w[1] + d3[1] * TIP)
    root = _bend(side * 70, -250, pose["bend"])
    return root, s, e, w, tip


def _along(points, u):
    """The point a share u (0 to 1) of the way along a bent line."""
    lens = [math.hypot(points[i + 1][0] - points[i][0], points[i + 1][1] - points[i][1]) for i in range(len(points) - 1)]
    want = u * sum(lens)
    for i, ln in enumerate(lens):
        if want <= ln or i == len(lens) - 1:
            k = want / (ln or 1)
            return _lerp(points[i][0], points[i + 1][0], k), _lerp(points[i][1], points[i + 1][1], k)
        want -= ln


def _burn_of(pose, side, i, u, late=0.0):
    """0 to 1: how burnt this feather is. Tips go first; a few feathers never burn through."""
    start = (1 - u) * 0.75 + 0.1 * _rand(i, 50 + side) + late
    k = clamp((pose["burn"] - start) / 0.4)
    if _rand(i, 60 + side) < pose.get("keep", 0.25):
        k = min(k, 0.5)
    return k


def _feather(pose, side, i, t, count=FEATHERS, size=1.0, row=0):
    """Where one feather sits, where it points and how long it is. Its angle follows the bones late."""
    u = (i + 0.5) / count
    root, s, e, w, tip = _bones(pose, side, t)
    base = _along([root, e, w, tip], 0.04 + 0.96 * u)
    late = t - 0.04 - 0.11 * u - 0.02 * row             # outer feathers follow later: the tips drag
    a1, a2, a3 = pose["arms"](late, side)
    bone = _lerp(a1, a2, _smooth((u - 0.25) / 0.3)) if u < 0.6 else _lerp(a2, a3, _smooth((u - 0.6) / 0.2))
    spread = _smooth((u - 0.38) / 0.62) * 0.86         # inner feathers hang square to the bone, outer ones fan out
    phi = bone - 90 * (1 - spread) - 8 + 12 * u
    phi += _noise(t * 9 + i * 1.7, side) * pose.get("flutter", 1.5) * (0.4 + u)
    phi += pose.get("droop", 0.0) * u
    length = 330 + 230 * _smooth((u - 0.3) / 0.5) - 70 * clamp((u - 0.85) / 0.15)
    return {"u": u, "base": base, "phi": phi, "len": length * size, "wide": (104 - 22 * u) * (0.7 + 0.3 * size)}


def _feather_path(length, wide):
    """A feather lying along +x from its quill end at 0,0."""
    path = skia.Path()
    path.moveTo(0, 0)
    path.cubicTo(length * 0.18, -wide * 0.62, length * 0.82, -wide * 0.55, length, 0)
    path.cubicTo(length * 0.86, wide * 0.5, length * 0.2, wide * 0.5, 0, 0)
    path.close()
    return path


def _draw_feather(canvas, x, y, angle, length, wide, pal, burn=0.0, flip=1.0, edge=3.2, glow_only=False):
    """One feather at a place and angle (degrees, screen sense). burn chars it and lights the tip."""
    if burn > 0.3:
        length *= 1 - 0.68 * _smooth((burn - 0.3) / 0.6)
    canvas.save()
    canvas.translate(x, y)
    canvas.rotate(angle)
    canvas.scale(1, flip)
    path = _feather_path(length, wide)
    key = ("kit", pal["wing"], pal["ink"], round(edge, 2), round(burn, 2))
    if key not in _cache:                              # the same few paints serve every feather
        if len(_cache) > 4000:
            _cache.clear()
        body = mix(pal["wing"], pal["char"], _smooth(burn / 0.75))
        _cache[key] = (_line(pal["ink"], edge * 2), _fill(body), _fill(mix(body, pal["ink"], 0.2)),
                       _line(pal["ink"], 1.8, 0.55), _line(pal["ink"], 2.4, 0.9))
    p_edge, p_body, p_half, p_barb, p_quill = _cache[key]
    canvas.drawPath(path, p_edge)
    canvas.drawPath(path, p_body)
    half = skia.Path()                                 # the trailing half sits in shade
    half.moveTo(0, 0)
    half.lineTo(length, 0)
    half.cubicTo(length * 0.86, wide * 0.5, length * 0.2, wide * 0.5, 0, 0)
    canvas.drawPath(half, p_half)
    barbs = skia.Path()
    n = max(3, int(length / 24))
    for k in range(1, n + 1):
        s = k / (n + 1)
        bx = length * s
        reach = wide * 0.36 * math.sin(math.pi * s) ** 0.6
        barbs.moveTo(bx, 0)
        barbs.lineTo(bx + reach * 0.9, reach)
        if k % 2:
            barbs.moveTo(bx, 0)
            barbs.lineTo(bx + reach * 0.8, -reach)
    barbs.moveTo(0, 0)                                 # the quill
    barbs.lineTo(length * 0.94, 0)
    canvas.drawPath(barbs, p_barb)
    if burn > 0.02:                                    # the tip glows before it burns
        canvas.save()
        canvas.clipPath(path, skia.ClipOp.kIntersect, False)
        a = clamp(burn / 0.25) * (1 - 0.9 * clamp((burn - 0.55) / 0.4))
        for start, tone in ((0.66, "#C9401A"), (0.78, "#F08A1E"), (0.89, "#FFD35A"), (0.96, "#FFF4C4")):
            canvas.drawRect(skia.Rect.MakeLTRB(length * start, -wide, length, wide), _fill(tone, a))
        canvas.restore()
    canvas.restore()


def _wing(canvas, pose, side, t, pal, out, to_world):
    """One wing: frame, flight feathers, two rows of small cover feathers. Adds fire and wax points to out."""
    root, s, e, w, tip = _bones(pose, side, t)
    burn = pose["burn"]
    wood = mix("#A9814E", pal["char"], _smooth(burn / 0.9))
    # The frame: sticks under the feathers, seen once the feathers are gone.
    frame = skia.Path()
    frame.moveTo(*root)
    for p in (e, w, tip):
        frame.lineTo(*p)
    ribs = skia.Path()
    for i in range(1, 7):
        f = _feather(pose, side, i * 2.6, t)
        d = _dir(f["phi"], side, pose["bend"])
        ribs.moveTo(*f["base"])
        ribs.lineTo(f["base"][0] + d[0] * f["len"] * 0.5, f["base"][1] + d[1] * f["len"] * 0.5)
    canvas.drawPath(ribs, _line(pal["ink"], 12))
    canvas.drawPath(ribs, _line(wood, 6))

    rows = ((FEATHERS, 1.0, 0, 0.0), (15, 0.46, 1, 0.22), (13, 0.26, 2, 0.36))
    for count, size, row, late in rows:
        order = range(count - 1, -1, -1) if row == 0 else range(count)
        for i in order:
            f = _feather(pose, side, i, t, count, size, row)
            k = _burn_of(pose, side, i + row * 31, f["u"], late)
            gone = k >= 0.8 and _rand(i + row * 31, 70 + side) > 0.35
            d = _dir(f["phi"], side, pose["bend"])
            angle = math.degrees(math.atan2(d[1], d[0]))
            if not gone:
                _draw_feather(canvas, f["base"][0], f["base"][1], angle, f["len"], f["wide"], pal, k, flip=side,
                              edge=3.4 if row == 0 else 2.8)
            if 0.12 < k < 0.97 and not gone and (i % 2 == 0 if row == 0 else i % 4 == 1):
                heat = math.sin(math.pi * clamp((k - 0.12) / 0.88)) ** 0.7
                reach = f["len"] * (1 - 0.68 * _smooth((k - 0.3) / 0.6)) * (0.85 if not gone else 0.15)
                p = (f["base"][0] + d[0] * reach, f["base"][1] + d[1] * reach)
                out["fire"].append((to_world(p), (0.25 + 0.75 * heat) * (1.0 if row == 0 else 0.75), i * 3 + row * 40 + side))
    canvas.drawPath(frame, _line(pal["ink"], 22))
    canvas.drawPath(frame, _line(wood, 13))
    for k in range(5):                                 # wax drips hang from the frame
        out["wax"].append((to_world(_along([root, e, w, tip], 0.2 + 0.18 * k)), k * 2 + side))
    out["tips"].append(to_world(tip))
    out["tips"].append(to_world(w))


def _head(canvas, pose, t, pal, light, trail):
    """Head in its own space: centre of the skull at 0,0, chin down."""
    mouth, look = pose.get("mouth", 0.0), pose.get("look", 0.0)
    jaw = mouth * 12
    tx, ty = trail
    # hair behind the head, trailing the most
    back = []
    for k in range(7):
        a = math.radians(200 + k * 23)
        lag = 26 + 10 * math.sin(t * 5 + k)
        back.append(_disc((math.cos(a) * 66 + tx * lag, -18 + math.sin(a) * 70 + ty * lag), 34 + 6 * _rand(k, 3)))
    _part(canvas, _join(*back), pal["hair"], mix(pal["hair"], pal["ink"], 0.5), light, pal, depth=10, rim=5, gap=7)
    ears = _join(_disc((-68, 4), 15), _disc((68, 4), 15))
    _part(canvas, ears, pal["skin"], mix(pal["skin"], "#8A6A4E", 0.45), light, pal, depth=5, rim=0, hatch=False, edge=4)
    skull = _round([(0, -84), (54, -70), (72, -12), (62, 40), (34, 80 + jaw), (0, 94 + jaw),
                    (-34, 80 + jaw), (-62, 40), (-72, -12), (-54, -70)])
    _part(canvas, skull, pal["skin"], mix(pal["skin"], "#7A5A44", 0.55), light, pal, depth=20, rim=6, gap=8)
    ink = _line(pal["ink"], 5)
    y0 = -look * 10
    face = skia.Path()
    brow = pose.get("brow", 0.0)
    for sgn in (-1, 1):
        ex = sgn * 28
        face.moveTo(ex - sgn * 16, y0 - 30 - brow * 4)   # brows, lifted in joy
        face.quadTo(ex, y0 - 40 - brow * 10, ex + sgn * 17, y0 - 30 - brow * 2)
    if pose.get("eyes", "joy") == "joy":               # closed happy eyes: two arches
        for sgn in (-1, 1):
            face.moveTo(sgn * 28 - 15, y0 - 4)
            face.quadTo(sgn * 28, y0 - 22, sgn * 28 + 15, y0 - 4)
    else:                                              # open eyes looking up
        for sgn in (-1, 1):
            eye = skia.Rect.MakeXYWH(sgn * 28 - 13, y0 - 22, 26, 24)
            canvas.drawOval(eye, _fill("#FBF6E8"))
            canvas.drawOval(eye, _line(pal["ink"], 3.5))
            canvas.drawCircle(sgn * 28 + 2, y0 - 13, 6.5, _fill(pal["ink"]))
    face.moveTo(3, y0 + 2)                             # nose
    face.quadTo(12, y0 + 24, -2, y0 + 26)
    canvas.drawPath(face, ink)
    my = y0 + 44
    lips = skia.Path()
    if mouth > 0.08:                                   # open laughing mouth
        lips.moveTo(-34, my - 2)
        lips.quadTo(0, my + 8, 34, my - 2)
        lips.quadTo(30, my + 14 + mouth * 40, 0, my + 14 + mouth * 44)
        lips.quadTo(-30, my + 14 + mouth * 40, -34, my - 2)
        lips.close()
        canvas.drawPath(lips, _fill("#3A1518"))
        canvas.save()
        canvas.clipPath(lips, skia.ClipOp.kIntersect, True)
        canvas.drawOval(skia.Rect.MakeXYWH(-20, my + 14 + mouth * 22, 40, 34), _fill("#B6564C"))
        canvas.drawRect(skia.Rect.MakeXYWH(-40, my - 6, 80, 15), _fill("#FBF6E8"))
        canvas.restore()
        canvas.drawPath(lips, _line(pal["ink"], 4.5))
    else:                                              # closed smile
        lips.moveTo(-30, my)
        lips.quadTo(0, my + 20, 30, my)
        canvas.drawPath(lips, ink)
    cheeks = skia.Path()
    for sgn in (-1, 1):
        cheeks.moveTo(sgn * 40, my - 10)
        cheeks.quadTo(sgn * 48, my, sgn * 42, my + 10)
    canvas.drawPath(cheeks, _line(pal["ink"], 3, 0.7))
    # curls over the forehead and crown
    top = []
    for k in range(8):
        a = math.radians(196 + k * 21)
        lag = 10 + 8 * math.sin(t * 6 + k * 1.3)
        top.append(_disc((math.cos(a) * 60 + tx * lag, -30 + math.sin(a) * 52 + ty * lag), 27 + 7 * _rand(k, 5), 14))
    hair = _join(*top)
    _part(canvas, hair, pal["hair"], mix(pal["hair"], pal["ink"], 0.5), light, pal, depth=9, rim=5, gap=7)
    curls = skia.Path()
    for k in range(8):
        a = math.radians(196 + k * 21)
        lag = 10 + 8 * math.sin(t * 6 + k * 1.3)
        cx, cy = math.cos(a) * 60 + tx * lag, -30 + math.sin(a) * 52 + ty * lag
        curls.addArc(skia.Rect.MakeXYWH(cx - 13, cy - 13, 26, 26), 40 * k, 230)
    canvas.drawPath(curls, _line(pal["ink"], 2.6, 0.8))


def _leg(pose, side):
    thigh, knee = pose["legs"](side)
    hip = (side * 54, 6)
    a = math.radians(thigh)
    k = (hip[0] + side * math.sin(a) * 265, hip[1] + math.cos(a) * 265)
    b = math.radians(thigh - knee)
    f = (k[0] + side * math.sin(b) * 262, k[1] + math.cos(b) * 262)
    c = math.radians(thigh - knee + 55)
    toe = (f[0] + side * math.sin(c) * 78, f[1] + math.cos(c) * 78)
    return _join(_seg(hip, k, 58, 38, 9), _seg(k, f, 37, 20, 13), _seg(f, toe, 24, 15, 3, 3))


def _icarus(canvas, pose, t, pal):
    """Draw the whole figure. Returns the places (in frame pixels) where fire, wax and smoke start."""
    rot, sc = math.radians(pose["rot"]), pose["scale"]
    cr, sr = math.cos(rot), math.sin(rot)

    def to_world(p):
        return pose["x"] + sc * (cr * p[0] - sr * p[1]), pose["y"] + sc * (sr * p[0] + cr * p[1])

    def to_own(v):                                     # a direction in the frame, seen from the figure
        return cr * v[0] + sr * v[1], -sr * v[0] + cr * v[1]

    sun = pose["sun"]
    lx, ly = sun[0] - pose["x"], sun[1] - pose["y"]
    ln = math.hypot(lx, ly) or 1.0
    lx, ly = lx / ln * 0.7 - 0.85, ly / ln * 0.7 - 0.25      # the sun, plus a steady light from the upper left
    ln = math.hypot(lx, ly) or 1.0
    light = to_own((lx / ln, ly / ln))
    trail = to_own(pose["trail"])
    bend = pose["bend"]
    skin, shade = pal["skin"], mix(pal["skin"], "#7A5A44", 0.55)
    out = {"fire": [], "wax": [], "tips": []}

    canvas.save()
    canvas.translate(pose["x"], pose["y"])
    canvas.rotate(pose["rot"])
    canvas.scale(sc, sc)
    for side in (-1, 1):
        _wing(canvas, pose, side, t, pal, out, to_world)
    for side in (-1, 1):
        _part(canvas, _leg(pose, side), skin, shade, light, pal, depth=26)
        thigh, knee = pose["legs"](side)
        a = math.radians(thigh)
        kx, ky = side * 54 + side * math.sin(a) * 265, 6 + math.cos(a) * 265
        marks = skia.Path()
        marks.addArc(skia.Rect.MakeXYWH(kx - 22, ky - 30, 44, 44), 20, 140)
        marks.moveTo(kx - 14, ky + 26)
        marks.lineTo(kx - 8, ky + 60)
        canvas.drawPath(marks, _line(pal["ink"], 3, 0.7))
    # arms, behind the chest
    for side in (-1, 1):
        root, s, e, w, tip = _bones(pose, side, t)
        d = _dir(pose["arms"](t, side)[1], side, bend)
        hand = (w[0] + d[0] * 30, w[1] + d[1] * 30)
        arm = _join(_seg(s, e, 47, 32, 9), _seg(e, w, 32, 22, 8), _seg(w, hand, 23, 20, 3, 3))
        _part(canvas, arm, skin, shade, light, pal, depth=20)
        strap = skia.Path()                            # leather bands tie the arm to the frame
        for q in (e, w):
            strap.moveTo(q[0] - 26, q[1] - 12)
            strap.lineTo(q[0] + 26, q[1] + 12)
        canvas.drawPath(strap, _line(pal["ink"], 20))
        canvas.drawPath(strap, _line(pal["strap"], 12))
    # chest and belly
    right = [(40, -338), (124, -328), (172, -292), (154, -214), (126, -140), (88, -62), (104, 4), (66, 46)]
    pts = [_bend(x, y, bend) for x, y in right] + [_bend(-x, y, bend) for x, y in reversed(right)]
    torso = _round(pts)
    neck_a, neck_b = _bend(0, -318, bend), _bend(0, -400, bend * 1.1)
    _part(canvas, _seg(neck_a, neck_b, 36, 30), skin, shade, light, pal, depth=12, rim=0)
    _part(canvas, torso, skin, shade, light, pal, depth=44, rim=8)
    marks = skia.Path()
    for sgn in (-1, 1):                                # chest, ribs and belly lines
        a, b, c = _bend(sgn * 12, -205, bend), _bend(sgn * 70, -190, bend), _bend(sgn * 128, -232, bend)
        marks.moveTo(*a)
        marks.quadTo(b[0], b[1], c[0], c[1])
        a, b = _bend(sgn * 30, -322, bend), _bend(sgn * 110, -312, bend)
        marks.moveTo(*a)
        marks.lineTo(*b)
        for y in (-150, -108):
            a, b = _bend(sgn * 16, y, bend), _bend(sgn * 62, y + 6, bend)
            marks.moveTo(*a)
            marks.lineTo(*b)
    a, b = _bend(0, -300, bend), _bend(0, -84, bend)
    marks.moveTo(*a)
    marks.lineTo(*b)
    canvas.drawPath(marks, _line(pal["ink"], 3.2, 0.75))
    harness = skia.Path()                              # crossed straps hold the wings on
    for sgn in (-1, 1):
        a, b = _bend(sgn * 128, -318, bend), _bend(-sgn * 104, -96, bend)
        harness.moveTo(*a)
        harness.lineTo(*b)
    canvas.drawPath(harness, _line(pal["ink"], 24))
    canvas.drawPath(harness, _line(pal["strap"], 15))
    # short tunic from the waist: the hem is pushed along the trail and ripples
    hem = []
    for k in range(7):
        s = k / 6
        push = 46 + 26 * math.sin(t * 7 + k * 1.2)
        hem.append(((s - 0.5) * 270 + trail[0] * push, 118 + 14 * math.sin(k * 2.1) + trail[1] * push * 0.9 + 8 * math.sin(t * 8 + k * 1.9)))
    waist_l, waist_r = _bend(-94, -70, bend), _bend(94, -70, bend)
    cloth = _poly([waist_l, waist_r] + hem[::-1])
    _part(canvas, cloth, pal["tunic"], mix(pal["tunic"], "#7C7466", 0.5), light, pal, depth=20, rim=7, gap=8, angle=80)
    folds = skia.Path()
    for k in range(1, 6):
        a = (_lerp(waist_l[0], waist_r[0], k / 6), _lerp(waist_l[1], waist_r[1], k / 6))
        folds.moveTo(*a)
        folds.lineTo(_lerp(a[0], hem[k][0], 0.86), _lerp(a[1], hem[k][1], 0.86))
    canvas.drawPath(folds, _line(pal["ink"], 2.8, 0.7))
    belt = skia.Path()
    belt.moveTo(*waist_l)
    belt.lineTo(*waist_r)
    canvas.drawPath(belt, _line(pal["ink"], 26))
    canvas.drawPath(belt, _line(pal["strap"], 16))
    # head
    hx, hy = _bend(0, -444, bend * 1.1)
    turn = bend * 1.1 + pose.get("head", 0.0)
    canvas.save()
    canvas.translate(hx, hy)
    canvas.rotate(turn)
    canvas.scale(0.9, 0.9)
    h = math.radians(turn)
    own = lambda v: (math.cos(h) * v[0] + math.sin(h) * v[1], -math.sin(h) * v[0] + math.cos(h) * v[1])  # noqa: E731
    _head(canvas, pose, t, pal, own(light), own(trail))
    canvas.restore()
    canvas.restore()
    return out


# ---------------------------------------------------------------- fire, smoke, wax, loose feathers

def _flame_path(tall, lean, wide=1.0):
    path = skia.Path()
    path.moveTo(0, 0.3)
    path.cubicTo(-0.75 * wide, 0.25, -0.7 * wide, -0.4 * tall, lean * 0.35 - 0.14 * wide, -0.62 * tall)
    path.quadTo(lean * 0.8 - 0.04, -0.86 * tall, lean, -tall)
    path.quadTo(lean * 0.75 + 0.14, -0.8 * tall, lean * 0.4 + 0.22 * wide, -0.55 * tall)
    path.cubicTo(0.7 * wide, -0.35 * tall, 0.75 * wide, 0.25, 0, 0.3)
    path.close()
    return path


def _fire(canvas, places, t, wind, power=1.0):
    """Layered flames at each place: a glow, then red, orange, yellow tongues that flicker and lean with the wind."""
    if not places:
        return
    lean = math.degrees(math.atan2(wind[0], -wind[1]))
    for (x, y), heat, seed in places:
        r = 230 * U * heat * power * (0.85 + 0.15 * _noise(t * 11, seed))
        _glow(canvas, x, y, r, "#FF8A1E", 0.55)
    for layer, (tone, size, edge) in enumerate((("#B9281A", 1.0, True), ("#EE7A18", 0.76, False), ("#FFC93C", 0.52, False), ("#FFF4C4", 0.27, False))):
        for (x, y), heat, seed in places:
            grow = 0.55 + 1.0 * _rand(seed, 171)        # no two flames the same size
            big = 46 * U * heat * power * size * grow
            for tongue in range(3 if _rand(seed, 172) > 0.45 else 1):   # a main tongue, sometimes with small ones licking beside it
                sd = seed + tongue * 17.3
                part = (1.0, 0.5, 0.36)[tongue]
                tall = (3.0 + 1.1 * _noise(t * 13 + layer * 0.5, sd)) * (1.0 if tongue == 0 else 0.8)
                sway = 0.7 * _noise(t * 9 + layer * 0.4, sd + 4)
                canvas.save()
                canvas.translate(x + (0, -30, 26)[tongue] * U * heat * grow, y + (0, 6, 10)[tongue] * U)
                canvas.rotate(lean + 16 * _noise(t * 6, sd + 9) + (0, -16, 14)[tongue])
                canvas.scale(big * part, big * part)
                path = _flame_path(tall, sway, 0.82)
                if edge:
                    canvas.drawPath(path, _line("#4E120A", 0.14))
                canvas.drawPath(path, _fill(tone))
                canvas.restore()


def _embers(canvas, places, t, wind, count=40):
    """Sparks thrown off the fire, drifting with the wind."""
    if not places:
        return
    paint = skia.Paint(AntiAlias=True, BlendMode=skia.BlendMode.kPlus)
    for i in range(count):
        (x, y), heat, seed = places[i % len(places)]
        age = (t * (0.7 + 0.5 * _rand(i, 81)) + _rand(i, 82)) % 1.0
        far = (160 + 420 * _rand(i, 83)) * U * age
        px = x + wind[0] * far + math.sin(age * 9 + i) * 34 * U + (_rand(i, 84) - 0.5) * 70 * U
        py = y + wind[1] * far + math.cos(age * 7 + i) * 20 * U
        paint.setColor(skia.Color(255, 170 + int(70 * _rand(i, 85)), 70, int(255 * (1 - age) * clamp(heat * 1.6))))
        canvas.drawCircle(px, py, (2 + 4 * _rand(i, 86)) * U * (1.2 - age), paint)


def _soft_sprite(tone):
    """A soft round blot of one colour, for smoke."""
    key = ("soft", tone)
    if key not in _cache:
        n = 128
        yy, xx = np.mgrid[0:n, 0:n].astype(np.float32)
        d = np.sqrt((xx - n / 2 + 0.5) ** 2 + (yy - n / 2 + 0.5) ** 2) / (n / 2)
        a = np.clip(1.25 - 1.25 * d, 0, 1) ** 1.4
        r, g, b = rgb(tone)
        _cache[key] = _image(np.dstack([a * r, a * g, a * b, a * 255]))
    return _cache[key]


def _puff(canvas, x, y, r, alpha, tone="#2E2A30"):
    canvas.drawImageRect(_soft_sprite(tone), skia.Rect.MakeWH(128, 128), skia.Rect.MakeXYWH(x - r, y - r, r * 2, r * 2), SAMPLING,
                         skia.Paint(Alphaf=clamp(alpha)))


def _smoke(canvas, places, t, wind, amount=1.0, reach=700.0):
    """Dark soft puffs that grow and thin as they leave the fire, with a few inked curls."""
    if amount <= 0:
        return
    curl = _line(INK, 2.2 * U, 0.3)
    for n, (x, y) in enumerate(places):
        for m in range(14):
            age = (t * 0.6 + m / 14 + _rand(n, 90)) % 1.0
            far = reach * U * age
            px = x + wind[0] * far + _noise(age * 5 + t * 0.7, n * 3 + m) * 90 * U * age
            py = y + wind[1] * far + _noise(age * 4 + t * 0.7, n * 5 + m + 2) * 40 * U * age
            r = (30 + 130 * age) * U
            a = min(1.0, age * 6) * (1 - age) ** 1.3 * 0.75 * amount
            _puff(canvas, px, py, r, a)
            if m % 3 == 0:
                curl.setAlphaf(a * 0.6)
                canvas.drawArc(skia.Rect.MakeXYWH(px - r * 0.5, py - r * 0.5, r, r), 200 + m * 40 + t * 50, 170, False, curl)


def _wax(canvas, places, t, amount, pal):
    """Wax drops: each one hangs and stretches, lets go, and falls."""
    if amount <= 0:
        return
    for (x, y), seed in places:
        if _rand(seed, 95) > amount:
            continue
        q = (t * (0.9 + 0.4 * _rand(seed, 96)) + _rand(seed, 97)) % 1.0
        if q < 0.55:                                   # hanging, growing longer
            k = q / 0.55
            wide, tall, drop = (9 + 3 * k) * U, (10 + 44 * k * k) * U, 0.0
        else:                                          # falling free
            k = (q - 0.55) / 0.45
            wide, tall, drop = 9 * U * (1 - 0.3 * k), 26 * U, 620 * U * k * k
        path = skia.Path()
        top = y + drop
        path.moveTo(x, top)
        path.cubicTo(x - wide * 0.4, top + tall * 0.5, x - wide, top + tall * 0.7, x - wide, top + tall)
        path.cubicTo(x - wide, top + tall + wide * 1.4, x + wide, top + tall + wide * 1.4, x + wide, top + tall)
        path.cubicTo(x + wide, top + tall * 0.7, x + wide * 0.4, top + tall * 0.5, x, top)
        canvas.drawPath(path, _line(pal["ink"], 5 * U))
        canvas.drawPath(path, _fill(pal["wax"]))
        canvas.drawCircle(x - wide * 0.3, top + tall, wide * 0.3, _fill("#FFFBE6"))


def _drifting(canvas, t, pal, count, speed, seed=0, burnt=0.0, size=(70, 230), fade_in=0.0, clear=0.0):
    """Loose feathers. speed above 0 they sink and sway; below 0 they rush up past the camera."""
    span = H + 700 * U
    for i in range(count):
        depth = _rand(i, 101 + seed)
        length = _lerp(size[0], size[1], depth ** 1.5) * U
        if speed < 0:
            v = (500 + 1300 * depth) * -speed * U
            y = H + 350 * U - ((_rand(i, 102 + seed) * span + v * t) % span)
            x = _rand(i, 103 + seed) * W + math.sin(t * (1.6 + _rand(i, 104)) + i) * 40 * U
            turn = t * (150 + 240 * _rand(i, 105)) * (1 if i % 2 else -1) + i * 47
        else:
            v = (60 + 130 * depth) * speed * U
            y = -350 * U + ((_rand(i, 102 + seed) * span + v * t) % span)
            sway = math.sin(t * (0.9 + _rand(i, 104) * 0.8) + i * 1.7)
            x = _rand(i, 103 + seed) * W + sway * (70 + 90 * depth) * U
            turn = 90 + sway * 42 + (_rand(i, 105) - 0.5) * 50
        if fade_in and t < _rand(i, 106) * fade_in:
            continue
        if clear:                                      # keep the middle of the frame free, so nothing crosses his face
            side = 1 if x > W / 2 else -1
            x = W / 2 + side * (clear * W + abs(x - W / 2) * (1 - 2 * clear))
        flip = math.cos(t * (1.3 + 1.6 * _rand(i, 107)) + i)
        flip = math.copysign(max(0.3, abs(flip)), flip)
        _draw_feather(canvas, x, y, turn, length, length * 0.25, pal, burnt if _rand(i, 108) < 0.5 else 0.0,
                      flip=flip, edge=(1.6 + 1.8 * depth) * U)


# ---------------------------------------------------------------- sky, sun, clouds, sea

def _cloud_sprite(seed, dark):
    """One engraved cloud, drawn once: round heaps lit from the upper left, hatch arcs on the shaded side."""
    key = ("cloud", seed, dark)
    if key not in _cache:
        w, h = 1000, 620
        surface = skia.Surface(w, h)
        c = surface.getCanvas()
        c.clear(skia.ColorTRANSPARENT)
        light = mix("#E9ECEC", "#A9B2BC", dark)
        mid = mix("#9EABB8", "#5D6979", dark)
        deep = mix("#5A6778", "#262E3A", dark)
        puffs = []
        for i in range(5):                             # the big heaps
            x = 260 + 480 * (i + 0.5 * _rand(i, seed * 7 + 1)) / 5
            puffs.append((x, 330 - 120 * _rand(i, seed * 7 + 2) * math.sin(math.pi * (x - 150) / 700), 95 + 45 * _rand(i, seed * 7 + 3)))
        for i in range(26):                            # small lumps crowding along their tops
            px, py, pr = puffs[i % 5]
            a = math.radians(190 + 160 * _rand(i, seed * 7 + 6))
            puffs.append((px + math.cos(a) * pr * 0.85, py + math.sin(a) * pr * 0.8, 30 + 38 * _rand(i, seed * 7 + 7)))
        puffs.sort(key=lambda p: p[1] + p[2] * 0.5)
        for i in range(11):                            # the row along the bottom
            r = 50 + 52 * math.sin(math.pi * (i + 0.5) / 11) * (0.7 + 0.5 * _rand(i, seed * 7 + 4))
            puffs.append((90 + i * 82 + 30 * _rand(i, seed * 7 + 5), 425 - r * 0.3, r))
        for x, y, r in puffs:
            c.drawCircle(x, y, r + 3.5, _fill(INK))
        for n, (x, y, r) in enumerate(puffs):
            shader = skia.GradientShader.MakeRadial(skia.Point(x - r * 0.35, y - r * 0.5), r * 1.7,
                                                    [colour(light), colour(light), colour(mid), colour(deep)], [0, 0.32, 0.75, 1])
            c.drawCircle(x, y, r, skia.Paint(AntiAlias=True, Shader=shader))
            arcs = skia.Path()
            for k in range(int(4 + r / 14)):
                rr = r * (0.97 - 0.075 * k)
                if rr < r * 0.35:
                    break
                arcs.addArc(skia.Rect.MakeXYWH(x - rr, y - rr, rr * 2, rr * 2), 2 + 7 * k, 104 - 12 * k)
            c.drawPath(arcs, _line(INK, 1.8, 0.55))
            c.drawArc(skia.Rect.MakeXYWH(x - r, y - r, r * 2, r * 2), 175 + 40 * _rand(n, 9), 120, False, _line(INK, 2.6, 0.75))
        ruled = skia.Path()                            # ruled lines darken the flat underside
        for k in range(22):
            y = 372 + k * 8
            ruled.moveTo(40, y)
            for x in range(40, 1000, 60):
                ruled.lineTo(x, y + 3 * math.sin(x / 90.0 + k))
        c.drawPath(ruled, skia.Paint(AntiAlias=True, Color=colour(INK, 0.5), Style=skia.Paint.kStroke_Style, StrokeWidth=1.8, BlendMode=skia.BlendMode.kSrcATop))
        fade = skia.GradientShader.MakeLinear([skia.Point(0, 400), skia.Point(0, 560)], [skia.Color(0, 0, 0, 255), skia.Color(0, 0, 0, 0)])
        c.drawRect(skia.Rect.MakeWH(w, h), skia.Paint(Shader=fade, BlendMode=skia.BlendMode.kDstIn))
        _cache[key] = surface.makeImageSnapshot()
    return _cache[key]


def _clouds(canvas, t, speed, count=9, dark=0.5, gap=0.42, seed=0, band=(0.0, 1.0), drift=0.0):
    """Layers of cloud sliding past. speed above 0: they sink (he climbs). gap keeps the middle of the frame clear."""
    span = H * (band[1] - band[0]) + 900 * U
    order = sorted(range(count), key=lambda i: _rand(i, 111 + seed))
    for i in order:
        depth = _rand(i, 111 + seed)                   # 0 far, 1 near
        wide = (430 + 640 * depth) * U
        tall = wide * 0.62
        left = i % 2 == 0
        off = gap * W * (0.5 + 0.9 * _rand(i, 112 + seed)) * (0.55 + 0.45 * depth)
        x = W / 2 + (-off if left else off) + drift * t * (0.3 + depth) * U
        v = speed * (0.25 + 0.95 * depth) * U
        y = H * band[0] - 450 * U + ((_rand(i, 113 + seed) * span + v * t) % span)
        sprite = _cloud_sprite((i + seed) % 4, 1 if dark > 0.75 else 0)
        paint = skia.Paint(Alphaf=0.55 + 0.45 * depth)
        canvas.save()
        canvas.translate(x, y)
        if not left:                                   # lit side always faces the middle of the frame
            canvas.scale(-1, 1)
        canvas.drawImageRect(sprite, skia.Rect.MakeWH(1000, 620), skia.Rect.MakeXYWH(-wide * 0.5, -tall * 0.5, wide, tall), SAMPLING, paint)
        canvas.restore()


def _band(canvas, tones, top, bottom):
    """Colours blended from top to bottom. A one pixel wide strip stretched over the area: far quicker than a gradient."""
    stops = np.array([rgb(c) for c in tones], dtype=np.float32)
    at = np.linspace(0, len(tones) - 1, 96)
    low = np.clip(at.astype(int), 0, len(tones) - 2)
    k = (at - low)[:, None]
    column = stops[low] * (1 - k) + stops[low + 1] * k
    strip = np.dstack([np.repeat(column[:, None, :], 2, axis=1), np.full((96, 2, 1), 255.0)]).astype(np.uint8)
    image = _image(strip)
    canvas.drawImageRect(image, skia.Rect.MakeLTRB(0.5, 0.5, 1.5, 95.5), skia.Rect.MakeLTRB(0, top, W, bottom), SAMPLING, skia.Paint())


def _sky(canvas, tones):
    _band(canvas, tones, 0, H)


def _glow_sprite(tone):
    """A soft round light, painted once per colour and stretched to any size."""
    key = ("glow", tone)
    if key not in _cache:
        n = 192
        yy, xx = np.mgrid[0:n, 0:n].astype(np.float32)
        d = np.sqrt((xx - n / 2 + 0.5) ** 2 + (yy - n / 2 + 0.5) ** 2) / (n / 2)
        a = np.clip(1 - d, 0, 1) ** 2.2
        r, g, b = rgb(tone)
        px = np.dstack([a * r, a * g, a * b, a * 90]).astype(np.uint8)    # low alpha: the colour mostly adds, like light
        _cache[key] = _image(px)
    return _cache[key]


def _glow(canvas, x, y, r, tone, alpha=1.0):
    canvas.drawImageRect(_glow_sprite(tone), skia.Rect.MakeWH(192, 192), skia.Rect.MakeXYWH(x - r, y - r, r * 2, r * 2), SAMPLING,
                         skia.Paint(Alphaf=clamp(alpha)))


def _paper(canvas, t, amount=0.07):
    """Grain of the paper: three noise plates made once and swapped 12 times a second."""
    key = ("paper", W, H)
    if key not in _cache:
        rng = np.random.default_rng(11)
        plates = []
        for _ in range(3):
            n = rng.normal(128, 62, (H // 2, W // 2)).clip(0, 255).astype(np.uint8)
            plates.append(_image(np.dstack([n, n, n, np.full_like(n, 255)])))
        _cache[key] = plates
    plate = _cache[key][int(t * 12) % 3]
    canvas.drawImageRect(plate, skia.Rect.MakeWH(W // 2, H // 2), skia.Rect.MakeWH(W, H),
                         skia.SamplingOptions(skia.FilterMode.kNearest), skia.Paint(Alphaf=amount))


def _tones(scene, t, start, end):
    """The sky's colours, moving from one set to another across the scene."""
    if scene.get("sky"):
        return scene["sky"]
    k = _smooth(t / max(0.1, float(scene.get("length", 4.0))))
    return [mix(a, b, k) for a, b in zip(start, end)]


def _print_lines(canvas, alpha=0.16):
    """Fine ruled lines over the sky, like the plate of an engraving. Drawn once and reused."""
    key = ("lines", W, H)
    if key not in _cache:
        surface = skia.Surface(W, H)
        c = surface.getCanvas()
        c.clear(skia.ColorTRANSPARENT)
        path = skia.Path()
        y, row = 0.0, 0
        while y < H:
            path.moveTo(0, y)
            for x in range(0, W + 60, 60):
                path.lineTo(x, y + 2.5 * U * math.sin(x / (170.0 * U) + row * 0.6))
            y += 8 * U
            row += 1
        c.drawPath(path, _line(INK, 1.4 * U))
        _cache[key] = surface.makeImageSnapshot()
    canvas.drawImage(_cache[key], 0, 0, SAMPLING, skia.Paint(Alphaf=alpha))


def _sun(canvas, x, y, r, t, power=1.0, tone="#FFD98A"):
    """A sun with a wide glow, slow turning beams and fine inked rays round the disc."""
    red, green, blue = rgb(mix(tone, "#FFF6D8", 0.5))
    reach = max(W, H) * 1.3
    # The soft light is painted on a quarter-size sheet and stretched: sixteen times fewer pixels to fill.
    if ("sheet",) not in _cache:
        _cache[("sheet",)] = skia.Surface(max(1, W // 4), max(1, H // 4))
    sheet = _cache[("sheet",)]
    full, canvas = canvas, sheet.getCanvas()
    canvas.clear(skia.ColorTRANSPARENT)
    canvas.save()
    canvas.scale(sheet.width() / W, sheet.height() / H)
    _glow(canvas, x, y, r * 4.2 + 620 * U, tone, 0.85 * power)
    _glow(canvas, x, y, r * 2.2 + 160 * U, tone, 0.7 * power)
    for far, strength in ((reach, 0.1), (r * 2.4 + 520 * U, 0.12)):     # long faint beams and a brighter short set
        beams = skia.Path()
        for i in range(14):
            a = math.tau * (i + 0.5 * _rand(i, 121)) / 14 + t * 0.07 * (1 if i % 2 else -0.6)
            half = 0.035 + 0.06 * _rand(i, 122)
            beams.moveTo(x + math.cos(a) * r * 0.9, y + math.sin(a) * r * 0.9)
            beams.lineTo(x + math.cos(a - half) * far, y + math.sin(a - half) * far)
            beams.lineTo(x + math.cos(a + half) * far, y + math.sin(a + half) * far)
            beams.close()
        canvas.drawPath(beams, skia.Paint(AntiAlias=True, Color=skia.Color(red, green, blue, int(255 * clamp(1.6 * strength * power * (0.9 + 0.1 * math.sin(t * 1.7)))))))
    canvas.restore()
    canvas = full
    canvas.drawImageRect(sheet.makeImageSnapshot(), skia.Rect.MakeWH(sheet.width(), sheet.height()), skia.Rect.MakeWH(W, H), SAMPLING, skia.Paint())
    rays = skia.Path()
    for i in range(72):
        a = math.tau * i / 72 + t * 0.05
        far = r * (1.5 + 1.5 * _rand(i, 123) + 0.25 * math.sin(t * 2 + i))
        rays.moveTo(x + math.cos(a) * r * 1.12, y + math.sin(a) * r * 1.12)
        rays.lineTo(x + math.cos(a) * far, y + math.sin(a) * far)
    canvas.drawPath(rays, _line("#7A5A2A", 2.2 * U, 0.4))
    canvas.drawCircle(x, y, r, _fill(mix(tone, "#FFF6D8", 0.55)))
    canvas.drawCircle(x, y, r * 0.82, _fill("#FFF9E4", 0.75))
    canvas.drawCircle(x, y, r, _line("#7A5A2A", 3 * U, 0.6))
    _glow(canvas, x, y, r * 1.25, "#FFFFFF", 0.5)


def _shimmer(canvas, t, top, bottom, power):
    """Heat haze: thin bright wavering lines rising below the sun."""
    if power <= 0:
        return
    path = skia.Path()
    for i in range(16):
        y = bottom - ((_rand(i, 131) * (bottom - top) + t * (90 + 80 * _rand(i, 132)) * U) % (bottom - top))
        x0 = _rand(i, 133) * W * 0.8
        wide = (160 + 260 * _rand(i, 134)) * U
        path.moveTo(x0, y)
        for k in range(1, 9):
            path.lineTo(x0 + wide * k / 8, y + 7 * U * math.sin(k * 1.3 + t * 7 + i))
    canvas.drawPath(path, _line("#FFF3C8", 3 * U, 0.5 * clamp(power)))


def _sea(canvas, t, horizon, tones, sun_x=None, glint=1.0):
    """A sea from the horizon line down: inked swell lines, closer together far away, and glints under the sun."""
    if horizon >= H:
        return
    _band(canvas, tones, horizon, H)
    deep = max(1.0, H - horizon)
    waves = skia.Path()
    rows = 30
    for r in range(rows):
        k = (r / rows) ** 1.7
        y = horizon + deep * k + 3 * U
        amp, wl = (1.5 + 13 * k) * U, (50 + 330 * k) * U
        x = -40.0
        waves.moveTo(x, y)
        while x < W + 40:
            x += 26 * U
            waves.lineTo(x, y + amp * math.sin(x / wl * math.tau + t * (1.2 + 0.8 * k) + r * 1.9))
    canvas.drawPath(waves, _line(INK, 1.8 * U, 0.42))
    if sun_x is not None:
        paint = skia.Paint(AntiAlias=True, BlendMode=skia.BlendMode.kPlus, StrokeCap=skia.Paint.kRound_Cap,
                           Style=skia.Paint.kStroke_Style)
        for i in range(90):
            k = _rand(i, 141) ** 1.4
            y = horizon + deep * k + 6 * U
            x = sun_x + (_rand(i, 142) - 0.5) * (120 + 520 * k) * U + 10 * U * math.sin(t * 1.5 + i)
            a = max(0.0, math.sin(t * (2.0 + 3 * _rand(i, 143)) + i * 2.4)) * glint
            wide = (10 + 60 * k) * U
            paint.setColor(skia.Color(255, 226, 150, int(230 * a * (1 - 0.5 * k))))
            paint.setStrokeWidth((2 + 5 * k) * U)
            canvas.drawLine(x - wide, y, x + wide, y, paint)
    canvas.drawLine(0, horizon, W, horizon, _line(INK, 2.5 * U, 0.6))


def _speed_lines(canvas, t, count=16, up=True):
    """Thin streaks of air rushing past."""
    path = skia.Path()
    span = H + 800 * U
    for i in range(count):
        v = (1700 + 1800 * _rand(i, 151)) * U
        y = ((_rand(i, 152) * span + v * t) % span) - 400 * U
        if up:
            y = H - y
        x = _rand(i, 153) * W
        if abs(x - W / 2) < W * 0.12:
            continue
        path.moveTo(x, y)
        path.lineTo(x, y + (160 + 300 * _rand(i, 154)) * U)
    canvas.drawPath(path, _line("#F4EFE2", 3 * U, 0.35))


# ---------------------------------------------------------------- words and finish

def _say(canvas, text, t, at, span, y, size, accent, fade=1.0):
    """Words arrive one by one over a soft dark band. *Starred* words take the accent colour."""
    size = size * min(W, H) / 1080
    lines = wrap(text.replace("*", ""), "display", size, W * 0.84)
    starred, inside = [], False
    for word in text.split():
        starred.append(inside or "*" in word)
        if word.count("*") % 2:
            inside = not inside
    count = sum(len(row) for row in lines)
    span = span or 0.3 * count
    step = size * 1.24
    top = H * y - step * (len(lines) - 1) / 2
    shown = clamp((t - at) / 0.5) * fade
    if shown <= 0:
        return
    if ("scrim",) not in _cache:
        a = np.interp(np.linspace(0, 1, 64), [0, 0.25, 0.5, 0.75, 1], [0, 90, 255, 90, 0])
        px = np.zeros((64, 2, 4), dtype=np.uint8)
        px[..., 3] = a[:, None]
        _cache[("scrim",)] = _image(px)
    canvas.drawImageRect(_cache[("scrim",)], skia.Rect.MakeLTRB(0.5, 0, 1.5, 64),
                         skia.Rect.MakeLTRB(0, top - size * 4.2, W, top + step * (len(lines) - 1) + size * 3.6), SAMPLING,
                         skia.Paint(Alphaf=0.6 * shown))
    space = measure("n n", "display", size) - 2 * measure("n", "display", size)
    weights = [len(w) + 2 for row in lines for w in row]
    done, n = 0.0, 0
    for row, words in enumerate(lines):
        x = W / 2 - (sum(measure(w, "display", size) for w in words) + space * (len(words) - 1)) / 2
        for word in words:
            k = out_cubic((t - at - span * done / sum(weights)) / 0.55)
            if k > 0:
                base = top + row * step + (1 - k) * size * 0.45
                tone = accent if n < len(starred) and starred[n] else "#F7F1E3"
                draw_text(canvas, word, x + 3, base + 4, "display", size, "#000000", 0.55 * k * fade)
                draw_text(canvas, word, x, base, "display", size, tone, k * fade)
            x += measure(word, "display", size) + space
            done += weights[n]
            n += 1


def _words(canvas, scene, t, spec):
    """One caption, or a list of them that each fade out before the next arrives."""
    items = scene.get("captions") or ([{"text": scene["caption"], "at": scene.get("caption_at", 0.4),
                                        "span": scene.get("caption_span")}] if scene.get("caption") else [])
    for item in items:
        at, out = item.get("at", 0.4), item.get("out")
        if t < at or (out is not None and t > out + 0.4):
            continue
        _say(canvas, item["text"], t, at, item.get("span"), item.get("y", scene.get("caption_y", 0.74)),
             item.get("size", scene.get("caption_size", 78)), spec["colors"]["accent"],
             1.0 if out is None or t <= out else 1 - (t - out) / 0.4)


def _finish(canvas, scene, t, spec):
    if scene.get("tint"):
        canvas.drawRect(skia.Rect.MakeWH(W, H), skia.Paint(Color=colour(scene["tint"], scene.get("tint_level", 0.3)),
                                                          BlendMode=skia.BlendMode.kSoftLight))
    _words(canvas, scene, t, spec)
    _vignette(canvas, 0.7, bars=False)
    _paper(canvas, t, 0.07)


# ---------------------------------------------------------------- how he moves

def _flap(t, period=0.86, mid=6.0, amp=32.0):
    """Wing angle through one beat: a quick push down, a slower lift. Also says how hard the lift is right now."""
    p = (t / period) % 1.0
    w = p / 0.36 * 0.5 if p < 0.36 else 0.5 + (p - 0.36) / 0.64 * 0.5
    return mid + amp * math.cos(math.tau * w), max(0.0, -math.sin(math.tau * w))


def _flying_arms(period, mid, amp, fold=1.0):
    """Arm and wing-tip angles for flying: the forearm and the tip follow the shoulder late and fold on the lift."""
    def arms(t, side):
        t = t + 0.012 * side                           # the two wings are never perfectly together
        a1, _ = _flap(t, period, mid, amp)
        a2, lift2 = _flap(t - 0.07, period, mid, amp * 1.08)
        a3, lift3 = _flap(t - 0.15, period, mid, amp * 1.2)
        return a1, a2 - 15 * lift2 * fold, a3 - 34 * lift3 * fold
    return arms


def _pose_fly(scene, t):
    period = 0.86
    a, lift = _flap(t, period, 14.0, 34.0)
    bob = (a - 14.0) / 34.0                            # wings down: the body is pushed up
    sway = math.sin(t * 1.3)
    length = float(scene.get("length", 3.5))
    k = t / length

    def legs(side):
        late = math.sin((t - 0.25) * 1.3) * 7 + 5 * _flap(t - 0.2, period)[0] / 38.0
        return 7 + side * late + 3 * math.sin(t * 3.1 + side), 10 + 9 * math.sin((t - 0.35) * math.tau / period + side)

    return {"x": W * 0.5 + sway * 26 * U, "y": H * (0.66 - 0.07 * _smooth(k)) + bob * 30 * U,
            "rot": 4 * math.sin(t * 1.3 + 0.6), "scale": (0.56 + 0.05 * k) * U, "bend": 3 * sway - 2 * bob,
            "head": -3 * math.sin(t * 1.3 - 0.4), "look": 0.9, "mouth": 0.35 + 0.1 * math.sin(t * 4), "eyes": "open", "brow": 1.0,
            "arms": _flying_arms(period, 14.0, 34.0), "legs": legs, "burn": 0.0, "flutter": 1.6,
            "trail": (-0.2 * sway, 1.0 + 0.25 * lift)}


def _burn_amount(scene, t):
    return 1.3 * clamp((t - float(scene.get("burn_at", 0.5))) / max(0.5, float(scene.get("length", 3.0)) - 0.2 - float(scene.get("burn_at", 0.5))))


def _pose_burn(scene, t):
    length = float(scene.get("length", 3.0))
    k = clamp(t / length)
    burn = _burn_amount(scene, t)
    panic = _smooth((burn - 0.35) / 0.5)               # the beats get shorter and weaker as the feathers go
    period = 0.86
    amp = 32.0 * (1 - 0.45 * panic)
    base = _flying_arms(period, 6.0 - 6 * panic, amp)

    def arms(tt, side):
        a1, a2, a3 = base(tt, side)
        shake = panic * 9 * math.sin(tt * 23 + side)
        return a1 + shake, a2 + shake * 1.3, a3 + shake * 1.6

    a, lift = _flap(t, period, 6.0, amp)
    bob = (a - 6.0) / 32.0
    tip = _smooth((k - 0.7) / 0.3)                     # at the end he starts to tip over backward

    def legs(side):
        kick = panic * 16 * math.sin(t * 9 + side * 1.4)
        return 8 + side * 4 * math.sin(t * 1.4) + kick, 12 + 10 * math.sin(t * 6 + side) + panic * 22

    return {"x": W * 0.5 + math.sin(t * 1.5) * 20 * U + tip * W * 0.03, "y": H * (0.6 + 0.05 * tip + 0.02 * panic) + bob * 26 * U,
            "rot": 3 * math.sin(t * 1.5) + 4 * panic * math.sin(t * 7) + 26 * tip, "scale": (0.56 + 0.03 * k) * U,
            "bend": -2 * bob + 6 * tip, "head": 5 * panic * math.sin(t * 5), "look": 0.9 - 0.9 * panic,
            "mouth": 0.3 + 0.35 * panic, "eyes": "open", "brow": 1.0 + panic,
            "arms": arms, "legs": legs, "burn": burn, "keep": 0.25, "flutter": 1.6 + 5 * panic, "droop": -10 * panic,
            "trail": (0.15 * math.sin(t * 2), 1.0 - 1.7 * tip)}


def _pose_fall(scene, t):
    length = float(scene.get("length", 4.5))
    enter = out_cubic(t / 0.9)
    laugh = math.sin(t * 13) * 0.5 + 0.5               # the ha-ha of the jaw and the chest
    rot = 118 + 13 * t + 6 * math.sin(t * 1.1)

    def arms(tt, side):
        open_ = out_back(tt / 0.8)                     # thrown wide as the fall begins, then loose in the wind
        a1 = -40 + 52 * open_ + 9 * _noise(tt * 2.2, side) + 3 * math.sin(tt * 13)
        a2 = a1 - 16 + 14 * _noise((tt - 0.12) * 2.2, side + 2)
        a3 = a2 - 22 + 16 * _noise((tt - 0.26) * 2.2, side + 4)
        return a1, a2, a3

    def legs(side):
        swing = _noise(t * 1.9, side * 3.0)
        return 16 + 12 * swing + (10 if side > 0 else 0), 34 + 26 * _noise((t - 0.2) * 1.9, side * 5.0) + (22 if side < 0 else 0)

    up = math.radians(rot)
    return {"x": W * (0.5 + 0.03 * math.sin(t * 0.8)), "y": H * (0.2 + 0.25 * enter + 0.012 * t) + math.sin(t * 2.1) * 12 * U,
            "rot": rot, "scale": (1.0 - 0.14 * enter - 0.02 * t) * 0.86 * U, "bend": -9 + 3 * math.sin(t * 1.7) - 2.5 * laugh,
            "head": -8 + 5 * math.sin(t * 1.3) - 5 * laugh, "look": 0.2, "mouth": 0.62 + 0.38 * laugh, "eyes": "joy", "brow": 1.2,
            "arms": arms, "legs": legs, "burn": 1.3, "keep": 0.3, "flutter": 7.0,
            "trail": (0.12 * math.sin(t * 3), -1.25)}


def _pose_tiny(scene, t, hit, at):
    k = clamp(t / at) ** 1.6

    def arms(tt, side):
        return 30 + 10 * math.sin(tt * 5 + side), 20 + 12 * math.sin(tt * 5 - 0.5 + side), 5 + 14 * math.sin(tt * 5 - 1 + side)

    return {"x": _lerp(W * 0.62, hit[0], k), "y": _lerp(-H * 0.08, hit[1], k), "rot": 150 + 110 * t, "scale": 0.17 * U, "bend": -8,
            "head": 0, "look": 0, "mouth": 0.8, "eyes": "joy", "brow": 1,
            "arms": arms, "legs": lambda side: (18 + 10 * math.sin(t * 6 + side), 30), "burn": 1.3, "keep": 0.3, "flutter": 6.0,
            "trail": (0, -1.2)}


# ---------------------------------------------------------------- the scenes

def scene_fly(canvas, scene, t, spec):
    pal = _palette(scene)
    k = clamp(t / float(scene.get("length", 3.5)))
    _sky(canvas, _tones(scene, t, ["#E8C777", "#8FA3B4", "#4E5F74"], ["#F6D27C", "#B5AE9A", "#5C6676"]))
    sun = (W * 0.5, H * (0.07 + 0.03 * k), (105 + 90 * k) * U)
    _sun(canvas, sun[0], sun[1], sun[2], t, 0.8 + 0.2 * k)
    _sea(canvas, t, H * (0.9 + 0.13 * k), ["#6E8392", "#2E3E4E"])          # the sea, far below, slips out of sight
    _print_lines(canvas)
    _clouds(canvas, t, 270, count=10, dark=0.9, gap=0.5, seed=0)
    pose = _pose_fly(scene, t)
    pose["sun"] = sun
    _icarus(canvas, pose, t, pal)
    _drifting(canvas, t, pal, 3, 2.6, seed=3, size=(40, 90))               # a feather or two already working loose
    _finish(canvas, scene, t, spec)


def _loose_burning(canvas, scene, t, pal, pose_of, fire):
    """Feathers that have burnt free: each leaves from where it sat on the wing at the moment it let go."""
    at0 = float(scene.get("burn_at", 0.5))
    run = max(0.5, float(scene.get("length", 3.0)) - 0.2 - at0)
    for side in (-1, 1):
        for i in range(FEATHERS):
            u = (i + 0.5) / FEATHERS
            if _rand(i, 60 + side) < 0.25 or _rand(i, 70 + side) <= 0.35:
                continue
            start = (1 - u) * 0.75 + 0.1 * _rand(i, 50 + side)
            left = at0 + run * (start + 0.32) / 1.3    # the moment this feather is burnt through
            age = t - left
            if age <= 0 or age > 2.0:
                continue
            then = pose_of(scene, left)
            f = _feather(then, side, i, left)
            rot, sc = math.radians(then["rot"]), then["scale"]
            d = _dir(f["phi"], side, then["bend"])
            mx, my = f["base"][0] + d[0] * f["len"] * 0.3, f["base"][1] + d[1] * f["len"] * 0.3
            x = then["x"] + sc * (math.cos(rot) * mx - math.sin(rot) * my)
            y = then["y"] + sc * (math.sin(rot) * mx + math.cos(rot) * my)
            x += side * 60 * U * age + 46 * U * math.sin(age * 5 + i)
            y += (150 * age + 330 * age * age) * U
            angle = math.degrees(math.atan2(d[1], d[0])) + then["rot"] + age * 230 * (1 if i % 2 else -1)
            _draw_feather(canvas, x, y, angle, f["len"] * sc * 0.5, f["wide"] * sc * 0.8, pal, 0.55,
                          flip=math.copysign(max(0.35, abs(math.cos(age * 6 + i))), math.cos(age * 6 + i)), edge=2.4 * U)
            if age < 1.3:
                fire.append(((x, y), 0.45 * (1 - age / 1.3), i * 5 + side))


def scene_burn(canvas, scene, t, spec):
    pal = _palette(scene)
    length = float(scene.get("length", 3.0))
    k = clamp(t / length)
    _sky(canvas, _tones(scene, t, ["#FBE08E", "#D9A75C", "#6E6A70"], ["#FFE9A6", "#F08A2C", "#7A3B26"]))
    sun = (W * 0.5, H * (0.03 + 0.02 * k), (300 + 190 * k) * U)
    _sun(canvas, sun[0], sun[1], sun[2], t, 1.0, "#FFCB6B")
    _print_lines(canvas)
    _clouds(canvas, t, 110, count=7, dark=0.9, gap=0.62, seed=5, band=(0.35, 1.0))
    _shimmer(canvas, t, sun[1] + sun[2], H * 0.75, 0.5 + 0.5 * k)
    pose = _pose_burn(scene, t)
    pose["sun"] = sun
    burn = pose["burn"]
    wind = (0.25 * math.sin(t * 2.3), -1.0)
    out = {"fire": [], "wax": [], "tips": []}
    probe = _icarus_points(pose, t)                    # smoke goes behind him, so its places are needed first
    _smoke(canvas, probe, t, wind, amount=_smooth((burn - 0.3) / 0.5) * 0.8, reach=620)
    out = _icarus(canvas, pose, t, pal)
    fire = list(out["fire"])
    _loose_burning(canvas, scene, t, pal, _burn_pose_with_sun, fire)
    _wax(canvas, out["wax"], t, clamp(0.35 + t / 1.0) * (1 - 0.6 * _smooth((burn - 0.7) / 0.5)), pal)
    _fire(canvas, fire, t, wind, power=1.0)
    _embers(canvas, fire, t, wind, 46)
    glow = clamp(burn / 0.8)
    if glow > 0:                                       # the firelight warms the whole frame
        canvas.drawRect(skia.Rect.MakeWH(W, H), skia.Paint(Color=skia.Color(255, 110, 20, int(34 * glow * (0.8 + 0.2 * _noise(t * 12))))))
    _finish(canvas, scene, t, spec)


def _burn_pose_with_sun(scene, t):
    pose = _pose_burn(scene, t)
    pose["sun"] = (W * 0.5, 0, 1)
    return pose


def _icarus_points(pose, t):
    """The wing tips and wrists in frame pixels, without drawing anything."""
    rot, sc = math.radians(pose["rot"]), pose["scale"]
    found = []
    for side in (-1, 1):
        root, s, e, w, tip = _bones(pose, side, t)
        for p in (tip, w):
            found.append((pose["x"] + sc * (math.cos(rot) * p[0] - math.sin(rot) * p[1]),
                          pose["y"] + sc * (math.sin(rot) * p[0] + math.cos(rot) * p[1])))
    return found


def scene_fall(canvas, scene, t, spec):
    pal = _palette(scene)
    length = float(scene.get("length", 4.5))
    k = clamp(t / length)
    _sky(canvas, _tones(scene, t, ["#F7C76A", "#B98A5E", "#4A5466"], ["#E9B869", "#7F8792", "#39465A"]))
    sun = (W * 0.5, H * (0.05 - 0.02 * k), (210 - 110 * _smooth(k)) * U)
    _sun(canvas, sun[0], sun[1], sun[2], t, 0.9)
    _print_lines(canvas)
    _clouds(canvas, t, -520, count=10, dark=0.9, gap=0.55, seed=9)
    _speed_lines(canvas, t, 18, up=True)
    _drifting(canvas, t + 2, pal, 7, -0.55, seed=1, burnt=0.4, size=(40, 90))        # far feathers, behind him
    pose = _pose_fall(scene, t)
    pose["sun"] = sun
    wind = (0.1 * math.sin(t * 2.6), -1.0)
    _smoke(canvas, _icarus_points(pose, t), t, wind, amount=0.75, reach=1000)
    out = _icarus(canvas, pose, t, pal)
    _fire(canvas, out["fire"], t, wind, power=0.8)
    _embers(canvas, out["fire"], t, wind, 30)
    _drifting(canvas, t, pal, 8, -0.9, seed=2, burnt=0.45, size=(120, 330), clear=0.3)          # near feathers, torn loose
    _finish(canvas, scene, t, spec)


def scene_sea(canvas, scene, t, spec):
    pal = _palette(scene)
    horizon = H * 0.56
    _sky(canvas, _tones(scene, t, ["#2A2B3C", "#8E5546", "#F2A552"], ["#222434", "#7E4A44", "#EE9A4E"]))
    sun = (W * 0.5, horizon - 30 * U + 14 * U * t, 150 * U)
    _sun(canvas, sun[0], sun[1], sun[2], t, 0.85, "#FFC06A")
    _print_lines(canvas)
    _clouds(canvas, t, 0, count=7, dark=0.9, gap=0.5, seed=13, band=(-0.1, 0.12), drift=14)
    _sea(canvas, t, horizon, ["#E9A55A", "#5A5560", "#1C2430"], sun_x=W * 0.5)
    at = float(scene.get("splash_at", 1.3))
    hit = (W * 0.5, horizon + (H - horizon) * 0.34)
    # his smoke hangs in the air after he is gone
    for j in range(40):
        back = t - 0.03 - j * 0.035
        if back <= 0:
            continue
        born = min(back, at)                           # puffs stop being made once he is under
        if back > at and j % 2:
            continue
        kk = clamp(born / at) ** 1.6
        age = t - born
        px, py = _lerp(W * 0.62, hit[0], kk), _lerp(-H * 0.08, hit[1], kk)
        _puff(canvas, px + _noise(age * 2, j) * 40 * U * age, py - 50 * U * age, (16 + 46 * age) * U, 0.5 * clamp(1 - age / 2.6) * (1 - 0.8 * kk))
    if t < at:
        pose = _pose_tiny(scene, t, hit, at)
        pose["sun"] = sun
        out = _icarus(canvas, pose, t, pal)
        _fire(canvas, out["fire"][:2], t, (0, -1), power=0.45)
    else:
        _splash(canvas, hit, t - at, pal)
    _drifting(canvas, max(0.0, t - 0.5), pal, 9, 1.5, seed=4, burnt=0.4, size=(50, 150), fade_in=2.4)
    _finish(canvas, scene, t, spec)
    if scene.get("end_line"):
        k = out_cubic((t - float(scene.get("end_at", 2.4))) / 0.7)
        draw_text(canvas, scene["end_line"], W / 2, H * 0.93 + (1 - k) * 16 * U, "ui", 30 * U, "#F7F1E3", k,
                  anchor="centre", tracking=6 * U)


def _splash(canvas, hit, age, pal):
    """Rings spreading on the water, a column and a crown of drops."""
    x, y = hit
    cream = "#F6EFDC"
    for j in range(3):
        a = clamp(1 - (age - j * 0.18) / 1.9)
        if age < j * 0.18 or a <= 0:
            continue
        rx = (30 + 250 * (age - j * 0.18) ** 0.7) * U
        ring = skia.Rect.MakeXYWH(x - rx, y - rx * 0.2, rx * 2, rx * 0.4)
        canvas.drawOval(ring, _line(pal["ink"], 6 * U, a * 0.7))
        canvas.drawOval(ring, _line(cream, 3.5 * U, a))
    rise = math.sin(math.pi * clamp(age / 0.75))
    if rise > 0.02:
        tall, wide = 230 * U * rise, 26 * U * (0.6 + 0.4 * rise)
        column = skia.Path()
        column.moveTo(x - wide, y)
        column.quadTo(x - wide * 0.5, y - tall * 0.6, x, y - tall)
        column.quadTo(x + wide * 0.5, y - tall * 0.6, x + wide, y)
        column.close()
        canvas.drawPath(column, _line(pal["ink"], 6 * U))
        canvas.drawPath(column, _fill(cream))
    for j in range(13):
        vx = (j - 6) / 6 * 250 * U * (0.7 + 0.5 * _rand(j, 161))
        vy = -(430 + 330 * _rand(j, 162)) * U
        px, py = x + vx * age, y + vy * age + 900 * U * age * age
        if py > y + 6 * U:
            continue
        r = (6 + 7 * _rand(j, 163)) * U
        canvas.drawCircle(px, py, r + 2.5 * U, _fill(pal["ink"]))
        canvas.drawCircle(px, py, r, _fill(cream))


register("toon_fly", scene_fly, min_length=3.0, dark=True)
register("toon_burn", scene_burn, min_length=3.0, dark=True)
register("toon_fall", scene_fall, min_length=3.5, dark=True)
register("toon_sea", scene_sea, min_length=3.5, dark=True)
