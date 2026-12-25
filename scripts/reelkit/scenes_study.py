"""Scene types for study and explainer videos made from notes.

Seven scenes: title, bullets, flow, table, timeline, define, teacher. Each one is
draw(canvas, scene, t, spec) and depends only on t, so frames can be drawn in any order.
All text goes through reelkit.text, so Hindi works wherever English does.

Keys shared by every scene here (all optional):
  "kicker"  small spaced label at the very top, for example "CRIMINAL PROCEDURE"
  "at"      list of times in scene seconds, one per item (point, node, row, event). An item
            appears at its time, so it can land on the narrator's word. Items without a time
            come in evenly. An item written as an object may carry its own "at" instead.
  "length"  how long the scene lasts, in seconds. If given, items with no "at" time are
            spread evenly over it. If missing, a fixed gap is used.

"title"     chapter card
  "number"  "3" or "03" is drawn as a big numeral, longer text ("Part 2") as a label
  "label"   small word above the number, for example "CHAPTER"
  "title"   the title, comes in word by word; a thin rule then draws itself
  "sub"     one or two lines under the rule

"bullets"   a heading and up to 5 points
  "heading" heading text
  "points"  list of strings, or of {"text": "...", "at": 2.4}
  "mark"    "tick" (default), "dot" or "number"

"flow"      a flowchart whose boxes pop in and whose arrows draw themselves
  "heading" optional heading
  "nodes"   list of {"id": "fir", "text": "FIR is filed"} (or plain strings), shown in this order
  "edges"   list of ["from", "to"] or ["from", "to", "label"]. Leave it out for a simple chain
  "direction" "down" or "right". Leave it out and the better one for the frame is chosen.
            A long chain folds into several rows or columns so the boxes stay readable.

"table"     a small table, rows revealed one by one
  "heading" optional heading
  "columns" header texts (up to 4)
  "rows"    list of rows, each a list of cell texts (up to 6 rows)

"timeline"  dated events on a line that draws itself
  "heading" optional heading
  "events"  list of {"date": "1950", "text": "..."} or ["1950", "..."] (up to 6)
  "direction" "down" or "right". Default: down in a tall frame, right in a wide one

"define"    a dictionary card
  "term"    the word being defined
  "kind"    small label over the term, for example "noun, criminal law"
  "meaning" the definition
  "example" optional example sentence, drawn slanted

"teacher"   a cartoon teacher beside a board
  "heading" heading written on the board
  "points"  up to 5 points on the board (strings or {"text", "at"}); the pointer follows them
  "images"  one picture shown on the board (the first is used), alone or with points
  "talk"    list of [start, end] times in scene seconds when the voice is speaking. The mouth
            moves only then. If missing, the teacher talks for the whole scene.
  "side"    "left" or "right": where the teacher stands. Default: right when tall, left when wide
  "skin", "hair", "shirt"  colours such as "#D9A074". Shirt defaults to the accent colour.
"""
from PIL import Image

from .cards import card, shadow_image
from .core import *  # noqa: F401,F403
from .scenes import register
from .text import draw_text, measure, wrap

TALL = H >= W
U = min(W, H) / 1080.0          # one design unit: sizes below are written for a 1080 short side


def px(n):
    """A design size turned into whole pixels for this frame."""
    return max(1, int(round(n * U)))


def _area():
    """The part of the frame that content may use: left, top, right, bottom."""
    mx = W * (0.075 if TALL else 0.07)
    return mx, H * (0.115 if TALL else 0.11), W - mx, H * (0.90 if TALL else 0.93)


def _num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def _lum(hex_colour):
    r, g, b = rgb(hex_colour)
    return 0.299 * r + 0.587 * g + 0.114 * b


def _on(fill, c):
    """Ink or paper, whichever reads better on top of the colour `fill`."""
    return max((c["paper"], c["ink"]), key=lambda x: abs(_lum(x) - _lum(fill)))


def _fill(hex_colour, alpha=1.0):
    return skia.Paint(AntiAlias=True, Color=colour(hex_colour, alpha))


def _stroke(hex_colour, width, alpha=1.0, corner=0):
    paint = skia.Paint(AntiAlias=True, Style=skia.Paint.kStroke_Style, StrokeWidth=width,
                       Color=colour(hex_colour, alpha), StrokeCap=skia.Paint.kRound_Cap,
                       StrokeJoin=skia.Paint.kRound_Join)
    if corner:
        paint.setPathEffect(skia.CornerPathEffect.Make(corner))
    return paint


def _polyline(points):
    path = skia.Path()
    path.moveTo(*points[0])
    for p in points[1:]:
        path.lineTo(*p)
    return path


def _part(path, k):
    """The first fraction k of a path. Returns (part, tip point, direction at the tip)."""
    meter = skia.PathMeasure(path, False)
    length = meter.getLength()
    part = skia.Path()
    meter.getSegment(0, length * clamp(k), part, True)
    pos, tan = meter.getPosTan(length * clamp(k))
    return part, pos, tan


# Layout answers that do not change from frame to frame are worked out once per scene.
_plans = {}


def _memo(scene, name, make):
    hit = _plans.get((id(scene), name))
    if hit is None or hit[0] is not scene:
        hit = (scene, make())
        _plans[(id(scene), name)] = hit
    return hit[1]


# ---------------------------------------------------------------- text helpers

def _raw(text, role, size, width):
    return [" ".join(words) for words in wrap(str(text), role, int(size), int(width))]


def _widest(lines, role, size):
    return max((measure(line, role, size) for line in lines), default=0)


def _cut(lines, keep):
    """Keep at most `keep` lines; mark a cut with three dots."""
    if len(lines) > keep:
        lines = lines[:keep]
        lines[-1] = lines[-1].rstrip(" .,;:") + "..."
    return lines


def _fit(text, role, size, width, max_lines=3, floor=None):
    """Shrink the text until it fits in max_lines of the given width. Returns (size, lines)."""
    text = str(text or "").strip()
    if not text:
        return size, []
    floor = floor or px(22)
    while True:
        lines = _raw(text, role, size, width)
        if (len(lines) <= max_lines and _widest(lines, role, size) <= width) or size <= floor:
            break
        size = max(floor, min(size - 1, int(size * 0.93)))
    return size, _cut(lines, max_lines)


def _fit_box(text, role, size, width, height, floor, lead=1.22):
    """Shrink the text until it fits a box of width by height. Returns (size, lines)."""
    text = str(text or "").strip()
    if not text:
        return size, []
    while True:
        lines = _raw(text, role, size, width)
        fits = len(lines) * size * lead <= height and _widest(lines, role, size) <= width
        if fits or size <= floor:
            break
        size = max(floor, min(size - 1, int(size * 0.93)))
    return size, _cut(lines, max(1, int(height // (size * lead))))


def _centred(canvas, lines, cx, cy, role, size, hex_colour, alpha=1.0, lead=1.22):
    """Lines of text centred on the point (cx, cy)."""
    first = cy - (len(lines) - 1) * size * lead / 2 + size * 0.35
    for n, line in enumerate(lines):
        draw_text(canvas, line, cx, first + n * size * lead, role, size, hex_colour, alpha, "centre")


def _words(canvas, lines, t, x, baseline, size, hex_colour, start, centre=False, gap=0.06):
    """Display text whose words rise in one after another. Returns the time the last one starts."""
    space, step, n = measure("n n", "display", size) - 2 * measure("n", "display", size), size * 1.16, 0
    for row, line in enumerate(lines):
        words = line.split()
        total = sum(measure(w, "display", size) for w in words) + space * (len(words) - 1)
        at = x - total / 2 if centre else x
        for word in words:
            k = out_cubic((t - start - n * gap) / 0.42)
            draw_text(canvas, word, at, baseline + row * step + (1 - k) * px(36), "display", size, hex_colour, k)
            at += measure(word, "display", size) + space
            n += 1
    return start + n * gap


def _heading(canvas, text, t, c, x, top, width, size=68, centre=False, hex_colour=None):
    """A heading with a short accent rule. Returns the y where the content below may start.

    Pass canvas=None to only measure.
    """
    if not text:
        return top
    size, lines = _fit(text, "display", px(size), width, 2, px(38))
    base = top + size * 0.92
    under = base + (len(lines) - 1) * size * 1.16 + size * 0.36
    if canvas is not None:
        _words(canvas, lines, t, x, base, size, hex_colour or c["ink"], 0.15, centre)
        k = in_out((t - 0.45) / 0.6)
        if k > 0:
            w = px(130) * k
            canvas.drawRect(skia.Rect.MakeXYWH(x - (w / 2 if centre else 0), under, w, px(6)), _fill(c["accent"]))
    return under + px(6) + size * 0.62


# ---------------------------------------------------------------- shared pieces

_pages = {}


def _page(canvas, scene, t, spec):
    """Paper background with a faint dotted grid, like a notebook, plus the kicker."""
    c = spec["colors"]
    key = (c["paper"], c["ink"])
    if key not in _pages:
        surface = skia.Surface(W, H)
        cv = surface.getCanvas()
        cv.clear(colour(c["paper"]))
        dot, step = _fill(mix(c["paper"], c["ink"], 0.09)), px(54)
        for y in range(step // 2, H, step):
            for x in range(step // 2, W, step):
                cv.drawCircle(x, y, 2.2 * U, dot)
        _pages[key] = surface.makeImageSnapshot()
    canvas.drawImage(_pages[key], 0, 0)
    k = out_cubic(t / 0.5)
    draw_text(canvas, str(scene.get("kicker") or ""), W / 2, H * (0.078 if TALL else 0.075) + (1 - k) * px(14),
              "label", px(28), c["accent"], k, "centre", px(6))


def _times(scene, items, first, step):
    """When each item appears: its own "at", else the scene's "at" list, else evenly."""
    n = len(items)
    if _num(scene.get("length")) and n:
        step = clamp((scene["length"] - first - 1.0) / n, 0.3, 3.0)
    times = [first + i * step for i in range(n)]
    given = scene.get("at") if isinstance(scene.get("at"), (list, tuple)) else []
    for i in range(n):
        own = items[i].get("at") if isinstance(items[i], dict) else None
        if _num(own):
            times[i] = float(own)
        elif i < len(given) and _num(given[i]):
            times[i] = float(given[i])
    return times


def _current(times, t):
    """Index of the item that appeared most recently, or -1 before the first."""
    shown = [i for i, at in enumerate(times) if at <= t]
    return max(shown, key=lambda i: (times[i], i)) if shown else -1


def _lit(times, i, t, fade=0.3):
    """1 while item i is the current one, easing in and out."""
    later = [at for at in times if at > times[i]]
    k = clamp((t - times[i]) / fade)
    return k * (1 - clamp((t - min(later)) / fade)) if later else k


def _panel(canvas, x, y, w, h, radius, hex_colour, alpha=1.0, shade=0.6):
    """A rounded panel with a soft shadow under it."""
    if alpha <= 0.01:
        return
    soft, m = shadow_image(int(w), int(h), int(radius))
    fade = skia.Paint(AntiAlias=True)
    fade.setAlphaf(clamp(alpha * shade))
    canvas.drawImage(soft, x - m, y - m + px(12), SAMPLING, fade)
    canvas.drawRRect(skia.RRect.MakeRectXY(skia.Rect.MakeXYWH(x, y, w, h), radius, radius), _fill(hex_colour, alpha))


def _texts(items):
    out = []
    for item in items or []:
        text = item.get("text", "") if isinstance(item, dict) else item
        if str(text).strip():
            out.append((str(text).strip(), item))
    return out


def _mark(canvas, kind, n, cx, cy, r, t0, t, hex_mark, hex_tick):
    """The tick, dot or number that pops in beside a point."""
    k = out_back((t - t0) / 0.4)
    if k <= 0.01:
        return
    canvas.save()
    canvas.translate(cx, cy)
    canvas.scale(k, k)
    if kind == "dot":
        canvas.drawCircle(0, 0, r * 0.42, _fill(hex_mark))
    else:
        canvas.drawCircle(0, 0, r, _fill(hex_mark))
        if kind == "number":
            draw_text(canvas, str(n + 1), 0, r * 0.4, "label", max(8, int(r * 1.15)), hex_tick, 1.0, "centre")
        else:                                          # the tick draws itself just after the pop
            tick = _polyline([(-0.45 * r, 0.03 * r), (-0.12 * r, 0.36 * r), (0.48 * r, -0.33 * r)])
            part = _part(tick, out_cubic((t - t0 - 0.15) / 0.3))[0]
            canvas.drawPath(part, _stroke(hex_tick, max(2.0, r * 0.2)))
    canvas.restore()


def _point_list(canvas, texts, times, t, x, y, width, height, hex_text, hex_mark, hex_tick,
                mark="tick", size=48, centre=True):
    """Points that slide in one at a time. Returns the centre of each point's mark.

    Pass canvas=None to only measure: then the total height is returned.
    """
    n, floor, keep = len(texts), px(26), 4
    while True:
        r, lh, gap = size * 0.48, size * 1.28, size * 0.72
        indent = 2 * r + size * 0.5
        rows = [_cut(_raw(text, "label", size, width - indent), keep) for text in texts]
        total = sum(len(row) * lh for row in rows) + gap * (n - 1)
        if total <= height or (size <= floor and keep == 1):
            break
        if size > floor:
            size = max(floor, min(size - 1, int(size * 0.93)))
        else:                                          # smallest type already: allow fewer lines per point
            keep -= 1
    if canvas is None:
        return total
    top = y + (max(0, (height - total) / 2) if centre else 0)
    spots = []
    for i, row in enumerate(rows):
        cy = top + lh / 2
        spots.append((x + r, cy))
        k = out_cubic((t - times[i]) / 0.45)
        if k > 0:
            dim = 0.62 + 0.38 * _lit(times, i, t, 0.4) if i != n - 1 else 1.0
            later = [at for at in times if at > times[i]]
            if not later:
                dim = 1.0
            _mark(canvas, mark, i, x + r, cy, r, times[i], t, hex_mark, hex_tick)
            for j, line in enumerate(row):
                draw_text(canvas, line, x + indent + (1 - k) * px(54), cy + size * 0.35 + j * lh,
                          "label", size, hex_text, k * dim)
        top += len(row) * lh + gap
    return spots


# ---------------------------------------------------------------- title

def scene_title(canvas, scene, t, spec):
    c = spec["colors"]
    _page(canvas, scene, t, spec)
    x0, top, x1, bottom = _area()
    width = min(x1 - x0, px(1500))
    number, label = str(scene.get("number") or "").strip(), str(scene.get("label") or "").strip()
    big = bool(number) and len(number) <= 3
    size, lines = _fit(scene.get("title"), "display", px(104), width, 3, px(54))
    sub_size, sub = _fit(scene.get("sub"), "label", px(40), width * 0.9, 2, px(26))
    step = size * 1.16
    # Heights of the stacked parts, so the whole block sits in the middle of the frame.
    h_label = px(64) if label else 0
    h_number = (px(196) if big else px(76)) if number else 0
    h_title = len(lines) * step
    h_rule = px(70)
    h_sub = len(sub) * sub_size * 1.3
    y = (top + bottom) / 2 - (h_label + h_number + h_title + h_rule + h_sub) / 2

    k = out_cubic((t - 0.1) / 0.5)
    draw_text(canvas, label, W / 2, y + px(34) + (1 - k) * px(16), "label", px(30), c["ink"], k * 0.75, "centre", px(10))
    y += h_label
    if number:
        k = out_back((t - 0.15) / 0.55)
        if k > 0.01:
            canvas.save()
            canvas.translate(W / 2, y + h_number * 0.45)
            canvas.scale(k, k)
            if big:
                draw_text(canvas, number, 0, px(52), "display", px(150), c["accent"], clamp(k), "centre")
            else:
                draw_text(canvas, number, 0, px(12), "label", px(40), c["accent"], clamp(k), "centre", px(8))
            canvas.restore()
    y += h_number
    done = _words(canvas, lines, t, W / 2, y + size * 0.92, size, c["ink"], 0.4, centre=True, gap=0.09)
    y += h_title
    # The rule draws itself outwards from the middle, with a small diamond that spins into place.
    k = in_out((t - done - 0.05) / 0.7)
    if k > 0:
        half, ry = min(width * 0.3, px(300)) * k, y + px(30)
        paint = _fill(c["accent"])
        canvas.drawRect(skia.Rect.MakeXYWH(W / 2 - half, ry - px(2), half * 2, px(4)), paint)
        canvas.save()
        canvas.translate(W / 2, ry)
        canvas.rotate(45 + 180 * (1 - k))
        d = px(10) * k
        canvas.drawRect(skia.Rect.MakeXYWH(-d, -d, d * 2, d * 2), paint)
        canvas.restore()
    y += h_rule
    for n, line in enumerate(sub):
        k = out_cubic((t - done - 0.4 - n * 0.12) / 0.5)
        draw_text(canvas, line, W / 2, y + sub_size * 0.95 + n * sub_size * 1.3 + (1 - k) * px(18),
                  "label", sub_size, mix(c["ink"], c["paper"], 0.25), k, "centre")


# ---------------------------------------------------------------- bullets

def scene_bullets(canvas, scene, t, spec):
    c = spec["colors"]
    _page(canvas, scene, t, spec)
    x0, top, x1, bottom = _area()
    width = min(x1 - x0, px(1380))
    left = W / 2 - width / 2
    items = _texts(scene.get("points"))[:5]
    times = _times(scene, [item for _, item in items], 0.8, 0.75)
    # Measure first so heading and points together sit in the middle.
    head_h = _heading(None, scene.get("heading"), t, c, left, 0, width, 74)
    room = bottom - top - head_h
    mark = scene.get("mark") if scene.get("mark") in ("tick", "dot", "number") else "tick"
    args = ([text for text, _ in items], times, t, left)
    used = _point_list(None, *args, 0, width, room, c["ink"], c["accent"], c["ink"], mark, px(50)) if items else 0
    y = _heading(canvas, scene.get("heading"), t, c, left, top + max(0, (room - used) * 0.42), width, 74)
    if items:
        _point_list(canvas, *args, y, width, bottom - y, c["ink"], c["accent"], _on(c["accent"], c), mark, px(50), centre=False)


# ---------------------------------------------------------------- flow

def _flow_graph(scene):
    """Read nodes and edges from the scene, dropping anything that makes no sense."""
    nodes, index = [], {}
    for n, node in enumerate(scene.get("nodes") or []):
        if isinstance(node, dict):
            nid = str(node.get("id", n))
            text = str(node.get("text", nid))
        else:
            nid = text = str(node)
        if nid not in index:
            index[nid] = len(nodes)
            nodes.append((nid, text, node))
    edges = []
    if scene.get("edges") is None:                      # no edges given: a simple chain
        edges = [(i, i + 1, "") for i in range(len(nodes) - 1)]
    for e in scene.get("edges") or []:
        if isinstance(e, (list, tuple)) and len(e) >= 2 and str(e[0]) in index and str(e[1]) in index:
            a, b = index[str(e[0])], index[str(e[1])]
            if a != b and not any(x[0] == a and x[1] == b for x in edges):
                edges.append((a, b, str(e[2]) if len(e) > 2 and e[2] else ""))
    return nodes, edges


def _chain_order(n, edges):
    """If the graph is one simple chain, return its nodes in walking order, else None."""
    nxt, ins = {}, [0] * n
    for a, b, _ in edges:
        if a in nxt:
            return None
        nxt[a] = b
        ins[b] += 1
    if n == 0 or len(edges) != n - 1 or max(ins) > 1:
        return None
    at, order = ins.index(0), []
    while at is not None and at not in order:
        order.append(at)
        at = nxt.get(at)
    return order if len(order) == n else None


def _flow_cells(n, edges, down, rect):
    """Place every node. Returns (centres, box width, box height)."""
    x0, y0, x1, y1 = rect
    main, cross = (y1 - y0, x1 - x0) if down else (x1 - x0, y1 - y0)
    order = _chain_order(n, edges)
    if order is not None:
        # A chain: fold it like a snake when the boxes would get too small.
        small, gap, cgap = (px(120), px(58), px(70)) if down else (px(250), px(66), px(64))
        cap = max(1, int((main + gap) // (small + gap)))
        folds = -(-n // cap)
        per = -(-n // folds)
        m_size = min(px(170) if down else px(380), (main - gap * (per - 1)) / per)
        c_size = min(px(620) if down else px(230), (cross - cgap * (folds - 1)) / folds)
        slots = {}
        for j, node in enumerate(order):
            fold, pos = divmod(j, per)
            slots[node] = (per - 1 - pos if fold % 2 else pos, fold)
        levels, lanes = per, folds
    else:
        # A tree or a general graph: level = longest way from a root, leaves get lanes side by side.
        gap, cgap = (px(74), px(26)) if down else (px(92), px(26))
        level = [0] * n
        for _ in range(n):
            moved = False
            for a, b, _l in edges:
                if level[b] < level[a] + 1 < n:
                    level[b], moved = level[a] + 1, True
            if not moved:
                break
        parent, kids = [None] * n, [[] for _ in range(n)]
        for a, b, _l in edges:
            if parent[b] is None and level[a] < level[b]:
                parent[b] = a
                kids[a].append(b)
        lane, used = [0.0] * n, [0]

        def place(i):
            if kids[i]:
                for k in kids[i]:
                    place(k)
                lane[i] = (lane[kids[i][0]] + lane[kids[i][-1]]) / 2
            else:
                lane[i] = used[0]
                used[0] += 1

        for i in range(n):
            if parent[i] is None:
                place(i)
        levels, lanes = max(level) + 1, max(1, used[0])
        m_size = min(px(200) if down else px(400), (main - gap * (levels - 1)) / levels)
        c_size = min(px(440) if down else px(210), (cross - cgap * (lanes - 1)) / lanes)
        slots = {i: (level[i], lane[i]) for i in range(n)}
    # Spare room goes into wider gaps (up to a point), so a small chart does not huddle in the middle.
    if levels > 1:
        gap += clamp((main - levels * m_size - (levels - 1) * gap) / (levels - 1), 0, gap * 0.9)
    if lanes > 1:
        cgap += clamp((cross - lanes * c_size - (lanes - 1) * cgap) / (lanes - 1), 0, cgap * 1.2)
    m0 = (main - (levels * m_size + (levels - 1) * gap)) / 2 + m_size / 2
    c0 = (cross - (lanes * c_size + (lanes - 1) * cgap)) / 2 + c_size / 2
    centres = []
    for i in range(n):
        m, cr = m0 + slots[i][0] * (m_size + gap), c0 + slots[i][1] * (c_size + cgap)
        centres.append((x0 + cr, y0 + m) if down else (x0 + m, y0 + cr))
    return centres, (c_size if down else m_size), (m_size if down else c_size)


def _edge_points(a, b, bw, bh, down):
    """Corner points of the arrow from box a to box b, edge to edge."""
    (ax, ay), (bx, by) = a, b
    dx, dy, lift = bx - ax, by - ay, px(5)
    sx, sy = (1 if dx >= 0 else -1), (1 if dy >= 0 else -1)
    apart_v, apart_h = abs(dy) >= bh - 1, abs(dx) >= bw - 1
    if (down and apart_v) or (not apart_h and apart_v):
        start, end = (ax, ay + sy * bh / 2), (bx, by - sy * (bh / 2 + lift))
        if abs(dx) < 1:
            return [start, end]
        mid = (start[1] + end[1]) / 2
        return [start, (ax, mid), (bx, mid), end]
    start, end = (ax + sx * bw / 2, ay), (bx - sx * (bw / 2 + lift), by)
    if abs(dy) < 1:
        return [start, end]
    mid = (start[0] + end[0]) / 2
    return [start, (mid, ay), (mid, by), end]


def _flow_plan(scene, rect):
    nodes, edges = _flow_graph(scene)
    n = len(nodes)
    if not n:
        return None
    wanted = scene.get("direction")
    tries = [wanted == "down"] if wanted in ("down", "right") else [TALL, not TALL]
    best = None
    for down in tries:                                  # keep the direction that gives the roomiest boxes
        centres, bw, bh = _flow_cells(n, edges, down, rect)
        score = min(bw / px(300), bh / px(120))
        if best is None or score > best[0] * 1.15:
            best = (score, down, centres, bw, bh)
    _, down, centres, bw, bh = best
    pad = min(px(22), bw * 0.1)
    floor = px(18)
    size = min(_fit_box(text, "label", px(38), bw - 2 * pad, bh - pad, floor)[0] for _, text, _n in nodes)
    lines = [_fit_box(text, "label", size, bw - 2 * pad, bh - pad, size)[1] for _, text, _n in nodes]
    arrows = [(a, b, label, _edge_points(centres[a], centres[b], bw, bh, down)) for a, b, label in edges]
    return {"nodes": nodes, "centres": centres, "bw": bw, "bh": bh, "size": size, "lines": lines, "arrows": arrows}


def scene_flow(canvas, scene, t, spec):
    c = spec["colors"]
    _page(canvas, scene, t, spec)
    x0, top, x1, bottom = _area()
    y = _heading(canvas, scene.get("heading"), t, c, W / 2, top, x1 - x0, 64, centre=True)
    rect = (x0, y, x1, bottom)
    plan = _memo(scene, ("flow", rect), lambda: _flow_plan(scene, rect))
    if not plan:
        return
    bw, bh, size = plan["bw"], plan["bh"], plan["size"]
    times = _times(scene, [node for _, _, node in plan["nodes"]], 0.6, 0.7)
    step = min([b - a for a, b in zip(times, times[1:]) if b > a] or [0.7])
    draw_for = clamp(step * 0.65, 0.2, 0.5)
    card_fill, line_colour = mix(c["paper"], "#FFFFFF", 0.75), mix(c["ink"], c["paper"], 0.2)
    head = px(15)

    # Arrows first, so boxes sit on top of their ends.
    for a, b, label, points in plan["arrows"]:
        k = in_out((t - max(times[a] + 0.15, times[b] - draw_for)) / draw_for)
        if k <= 0:
            continue
        path = _polyline(points)
        length = skia.PathMeasure(path, False).getLength()
        if length < 1:
            continue
        _, tip, tan = _part(path, k)
        body = _part(path, max(0.0, k - head * 0.8 / length))[0]
        canvas.drawPath(body, _stroke(line_colour, px(4), 1.0, px(14)))
        canvas.save()                                   # the arrow head rides on the moving tip
        canvas.translate(tip.x(), tip.y())
        canvas.rotate(math.degrees(math.atan2(tan.y(), tan.x())))
        grow = clamp(k * length / (head * 1.5))
        canvas.drawPath(_polyline([(0, 0), (-head * 1.5 * grow, -head * 0.8 * grow), (-head * 1.5 * grow, head * 0.8 * grow)]),
                        _fill(line_colour))
        canvas.restore()
        if label:
            fade = clamp((k - 0.5) / 0.4)
            ls = px(24)
            lw = measure(label, "label", ls)
            if len(points) == 2 and abs(points[0][0] - points[1][0]) < 1:      # upright arrow: label beside it
                lx, ly = points[0][0] + px(16) + lw / 2, (points[0][1] + points[1][1]) / 2
            elif len(points) == 2:                                             # level arrow: label above it
                lx, ly = (points[0][0] + points[1][0]) / 2, points[0][1] - px(26)
            else:                                                              # bent arrow: label near the far end
                lx, ly = (points[2][0] * 0.75 + points[1][0] * 0.25), (points[1][1] + points[2][1]) / 2
                if abs(points[1][0] - points[2][0]) < 1:                       # sideways chart: above the last stretch
                    lx, ly = (points[2][0] + points[3][0]) / 2, points[3][1] - px(24)
            canvas.drawRRect(skia.RRect.MakeRectXY(skia.Rect.MakeXYWH(lx - lw / 2 - px(10), ly - ls * 0.7, lw + px(20), ls * 1.4),
                                                   ls * 0.7, ls * 0.7), _fill(c["paper"], fade * 0.94))
            draw_text(canvas, label, lx, ly + ls * 0.35, "label", ls, c["accent"], fade, "centre")

    on_accent = _on(c["accent"], c)
    for i, (cx, cy) in enumerate(plan["centres"]):
        k = out_back((t - times[i]) / 0.45)
        if k <= 0.01:
            continue
        lit = _lit(times, i, t)
        canvas.save()
        canvas.translate(cx, cy)
        s = k * (1 + 0.045 * lit)
        canvas.scale(s, s)
        radius = min(px(22), bh * 0.3)
        _panel(canvas, -bw / 2, -bh / 2, bw, bh, radius, mix(card_fill, c["accent"], lit), clamp(k * 1.4), 0.45)
        canvas.drawRRect(skia.RRect.MakeRectXY(skia.Rect.MakeXYWH(-bw / 2, -bh / 2, bw, bh), radius, radius),
                         _stroke(mix(c["ink"], c["accent"], lit), px(3), clamp(k * 1.4)))
        _centred(canvas, plan["lines"][i], 0, 0, "label", size, c["ink"], clamp(k) * (1 - lit))
        _centred(canvas, plan["lines"][i], 0, 0, "label", size, on_accent, clamp(k) * lit)
        canvas.restore()


# ---------------------------------------------------------------- table

def _table_plan(scene, width, height):
    cols = [str(x) for x in (scene.get("columns") or [])][:4]
    rows = [[str(v) for v in (r if isinstance(r, (list, tuple)) else [r])][:4] for r in (scene.get("rows") or [])][:6]
    count = max([len(cols)] + [len(r) for r in rows])
    if not count:
        return None
    grid = ([cols + [""] * (count - len(cols))] if cols else []) + [r + [""] * (count - len(r)) for r in rows]
    size, floor = px(38), px(22)
    while True:
        pad, lh = size * 0.6, size * 1.25
        # Every column is at least as wide as its longest word; what is left is shared by need.
        least = [max([measure(w, "label", size) for row in grid for w in row[i].split()] or [0]) + 2 * pad + 1 for i in range(count)]
        natural = [max(least[i], min(width * 0.6, max(measure(row[i], "label", size) for row in grid) + 2 * pad + 1)) for i in range(count)]
        if sum(natural) <= width or sum(least) >= width:
            widths = [width * w / sum(natural) for w in natural]
        else:
            share = (width - sum(least)) / max(1.0, sum(natural) - sum(least))
            widths = [least[i] + (natural[i] - least[i]) * share for i in range(count)]
        cells = [[_raw(row[i], "label", size, widths[i] - 2 * pad) for i in range(count)] for row in grid]
        heights = [max(1, max(len(cell) for cell in row)) * lh + pad * 1.9 for row in cells]
        fits = all(_widest(cell, "label", size) <= widths[i] - 2 * pad for row in cells for i, cell in enumerate(row))
        if (fits and sum(heights) <= height and max(heights) <= 4 * lh + pad * 1.9) or size <= floor:
            break
        size = max(floor, min(size - 1, int(size * 0.93)))
    return {"cells": cells, "widths": widths, "heights": heights, "size": size, "head": bool(cols)}


def scene_table(canvas, scene, t, spec):
    c = spec["colors"]
    _page(canvas, scene, t, spec)
    x0, top, x1, bottom = _area()
    width = min(x1 - x0, px(1500))
    left = W / 2 - width / 2
    head_h = _heading(None, scene.get("heading"), t, c, left, 0, width, 66)
    plan = _memo(scene, ("table", width, bottom - top - head_h), lambda: _table_plan(scene, width, bottom - top - head_h))
    total = sum(plan["heights"]) if plan else 0
    y = _heading(canvas, scene.get("heading"), t, c, left, top + max(0, (bottom - top - head_h - total) / 2), width, 66)
    if not plan:
        return
    size, pad, lh = plan["size"], plan["size"] * 0.6, plan["size"] * 1.25
    body = plan["cells"][1:] if plan["head"] else plan["cells"]
    times = _times(scene, body, 0.9, 0.7)
    canvas.save()
    canvas.clipRRect(skia.RRect.MakeRectXY(skia.Rect.MakeXYWH(left, y, width, total), px(18), px(18)), True)
    row_y = y
    for n, row in enumerate(plan["cells"]):
        h = plan["heights"][n]
        is_head = plan["head"] and n == 0
        i = n - (1 if plan["head"] else 0)
        k = out_cubic((t - (0.35 if is_head else times[i])) / 0.5)
        if k > 0:
            if is_head:                                 # the header wipes in from the left
                canvas.drawRect(skia.Rect.MakeXYWH(left, row_y, width * k, h), _fill(c["ink"]))
                text_colour, shift = _on(c["ink"], c), 0
            else:
                zebra = mix(c["paper"], "#FFFFFF", 0.8) if i % 2 == 0 else mix(c["paper"], c["ink"], 0.07)
                shift = (1 - k) * px(26)
                canvas.drawRect(skia.Rect.MakeXYWH(left, row_y + shift, width, h), _fill(zebra, k))
                lit = _lit(times, i, t)
                if lit > 0:                             # a bar marks the row being talked about
                    canvas.drawRect(skia.Rect.MakeXYWH(left, row_y + shift, px(9), h), _fill(c["accent"], lit * k))
                text_colour = c["ink"]
            cell_x = left
            for j, cell in enumerate(row):
                colour_here = text_colour if (is_head or j == 0) else mix(c["ink"], c["paper"], 0.18)
                first = row_y + shift + (h - len(cell) * lh) / 2 + lh / 2 + size * 0.35
                for m, line in enumerate(cell):
                    draw_text(canvas, line, cell_x + pad, first + m * lh, "label", size, colour_here, k)
                cell_x += plan["widths"][j]
        row_y += h
    canvas.restore()


# ---------------------------------------------------------------- timeline

def _events(scene):
    out = []
    for e in scene.get("events") or []:
        if isinstance(e, dict):
            date, text = str(e.get("date", "")), str(e.get("text", ""))
        elif isinstance(e, (list, tuple)):
            date, text = (str(e[0]) if e else ""), (str(e[1]) if len(e) > 1 else "")
        else:
            date, text = "", str(e)
        if date or text:
            out.append((date, text, e))
    return out[:6]


def _front(keys, t):
    """Where the tip of the line is at time t, given (time, place) pairs."""
    if t <= keys[0][0]:
        return None
    for (ta, pa), (tb, pb) in zip(keys, keys[1:]):
        if t < tb:
            return pa + (pb - pa) * in_out((t - ta) / max(0.01, tb - ta))
    return keys[-1][1]


def _dot(canvas, x, y, t0, t, lit, c):
    k = out_back((t - t0) / 0.4)
    if k <= 0.01:
        return
    r = px(15) * k
    ring = clamp((t - t0) / 0.7)                        # a ring spreads out once as the dot lands
    if 0 < ring < 1:
        canvas.drawCircle(x, y, r + px(30) * ring, _stroke(c["accent"], px(3), 1 - ring))
    canvas.drawCircle(x, y, r, _fill(mix(c["paper"], c["accent"], lit)))
    canvas.drawCircle(x, y, r, _stroke(c["accent"], px(5)))


def scene_timeline(canvas, scene, t, spec):
    c = spec["colors"]
    _page(canvas, scene, t, spec)
    x0, top, x1, bottom = _area()
    events = _events(scene)
    n = len(events)
    down = scene.get("direction") == "down" if scene.get("direction") in ("down", "right") else TALL
    width = min(x1 - x0, px(1700) if not down else px(1100))
    left = W / 2 - width / 2
    y = _heading(canvas, scene.get("heading"), t, c, W / 2 if not down else left, top, width, 66, centre=not down)
    if not n:
        return
    times = _times(scene, [e for _, _, e in events], 0.9, 0.8)
    track, soft = mix(c["paper"], c["ink"], 0.14), mix(c["ink"], c["paper"], 0.12)
    if down:
        date_size = px(44)
        while date_size > px(26) and max(measure(d, "display", date_size) for d, _, _ in events) > width * 0.3:
            date_size -= 2
        date_w = max(measure(d, "display", date_size) for d, _, _ in events)
        line_x = left + date_w + px(44)
        text_x, text_w = line_x + px(44), left + width - (line_x + px(44))
        row = min(px(270), (bottom - y) / n)
        y += (bottom - y - row * n) / 2
        spots = [y + row * i + row * 0.3 for i in range(n)]
        ends = (spots[0] - row * 0.3 + px(6), spots[-1] + row * 0.5)
        canvas.drawLine(line_x, ends[0], line_x, ends[1], _stroke(track, px(6)))
        tip = _front([(times[0] - 0.45, ends[0])] + list(zip(times, spots)) + [(times[-1] + 0.6, ends[1])], t)
        if tip is not None:
            canvas.drawLine(line_x, ends[0], line_x, tip, _stroke(c["ink"], px(6)))
        for i, (date, text, _) in enumerate(events):
            _dot(canvas, line_x, spots[i], times[i], t, _lit(times, i, t), c)
            k = out_cubic((t - times[i]) / 0.45)
            draw_text(canvas, date, line_x - px(44) - measure(date, "display", date_size) - (1 - k) * px(30),
                      spots[i] + date_size * 0.34, "display", date_size, c["accent"], k)
            size, lines = _fit_box(text, "label", px(38), text_w, row - px(30), px(24), 1.26)
            for j, line in enumerate(lines):
                draw_text(canvas, line, text_x + (1 - k) * px(40), spots[i] + size * 0.35 + j * size * 1.26,
                          "label", size, soft, k)
    else:
        col = width / n
        line_y = y + (bottom - y) * 0.4
        spots = [left + col * (i + 0.5) for i in range(n)]
        ends = (left, left + width)
        canvas.drawLine(ends[0], line_y, ends[1], line_y, _stroke(track, px(6)))
        tip = _front([(times[0] - 0.45, ends[0])] + list(zip(times, spots)) + [(times[-1] + 0.6, ends[1])], t)
        if tip is not None:
            canvas.drawLine(ends[0], line_y, tip, line_y, _stroke(c["ink"], px(6)))
        date_size = px(46)
        while date_size > px(24) and max(measure(d, "display", date_size) for d, _, _ in events) > col - px(24):
            date_size -= 2
        size = min(_fit_box(text, "label", px(38), col - px(36), bottom - line_y - px(70), px(20), 1.26)[0] for _, text, _ in events)
        for i, (date, text, _) in enumerate(events):
            _dot(canvas, spots[i], line_y, times[i], t, _lit(times, i, t), c)
            k = out_cubic((t - times[i]) / 0.45)
            draw_text(canvas, date, spots[i], line_y - px(48) - (1 - k) * px(24), "display", date_size, c["accent"], k, "centre")
            lines = _fit_box(text, "label", size, col - px(36), bottom - line_y - px(70), size, 1.26)[1]
            for j, line in enumerate(lines):
                draw_text(canvas, line, spots[i], line_y + px(66) + size * 0.5 + j * size * 1.26 + (1 - k) * px(24),
                          "label", size, soft, k, "centre")


# ---------------------------------------------------------------- define

def scene_define(canvas, scene, t, spec):
    c = spec["colors"]
    _page(canvas, scene, t, spec)
    x0, top, x1, bottom = _area()
    w = int(min(x1 - x0, px(1200)))
    pad = px(64)
    inner = w - 2 * pad - px(14)
    kind = str(scene.get("kind") or "").strip()
    term_size, term = _fit(scene.get("term"), "display", px(100), inner, 2, px(50))
    room = bottom - top - 2 * pad - (px(50) if kind else 0) - len(term) * term_size * 1.16 - px(60)
    has_example = bool(str(scene.get("example") or "").strip())
    mean_size, meaning = _fit_box(scene.get("meaning"), "label", px(46), inner, room * (0.62 if has_example else 1), px(26), 1.34)
    ex_size, example = _fit_box(scene.get("example"), "label", px(38), inner - px(40), room * 0.3, px(24), 1.3)
    h_kind = px(50) if kind else 0
    h_term = len(term) * term_size * 1.16
    h_mean = len(meaning) * mean_size * 1.34
    h_ex = (len(example) * ex_size * 1.3 + px(44)) if example else 0
    h = int(2 * pad + h_kind + h_term + px(60) + h_mean + h_ex)
    x, y = W / 2 - w / 2, (top + bottom) / 2 - h / 2

    k = out_cubic(t / 0.55)                             # the card rises in
    canvas.save()
    canvas.translate(0, (1 - k) * px(70))
    _panel(canvas, x, y, w, h, px(28), mix(c["paper"], "#FFFFFF", 0.85), k)
    canvas.save()
    canvas.clipRRect(skia.RRect.MakeRectXY(skia.Rect.MakeXYWH(x, y, w, h), px(28), px(28)), True)
    canvas.drawRect(skia.Rect.MakeXYWH(x, y, px(14), h * in_out((t - 0.2) / 0.6)), _fill(c["accent"]))
    canvas.restore()
    tx, ty = x + pad + px(14), y + pad
    fade = out_cubic((t - 0.25) / 0.5)
    draw_text(canvas, kind, tx, ty + px(28), "label", px(28), c["accent"], fade, "left", px(4))
    ty += h_kind
    done = _words(canvas, term, t, tx, ty + term_size * 0.92, term_size, c["ink"], 0.3, gap=0.1)
    ty += h_term
    rule = in_out((t - done - 0.1) / 0.6)
    canvas.drawRect(skia.Rect.MakeXYWH(tx, ty + px(22), inner * rule, px(3)), _fill(mix(c["paper"], c["ink"], 0.25)))
    ty += px(60)
    for n, line in enumerate(meaning):
        a = out_cubic((t - done - 0.35 - n * 0.14) / 0.5)
        draw_text(canvas, line, tx, ty + mean_size * 0.95 + n * mean_size * 1.34 + (1 - a) * px(16),
                  "label", mean_size, c["ink"], a)
    ty += h_mean
    if example:
        start = done + 0.6 + len(meaning) * 0.14
        a = out_cubic((t - start) / 0.6)
        canvas.drawRect(skia.Rect.MakeXYWH(tx, ty + px(36), px(5), (h_ex - px(44)) * in_out((t - start) / 0.5)), _fill(c["accent"]))
        for n, line in enumerate(example):              # no italic font, so the line is slanted instead
            canvas.save()
            canvas.translate(tx + px(30) + (1 - a) * px(24), ty + px(36) + ex_size * 0.95 + n * ex_size * 1.3)
            canvas.skew(-0.2, 0)
            draw_text(canvas, line, 0, 0, "label", ex_size, mix(c["ink"], c["paper"], 0.3), a)
            canvas.restore()
    canvas.restore()


# ---------------------------------------------------------------- teacher

def _hash(n):
    """A fixed 'random' number from 0 to 1 for a whole number n. No random state."""
    x = math.sin(n * 127.1 + 311.7) * 43758.5453
    return x - math.floor(x)


def _noise(x):
    """Smooth wiggle between the fixed random numbers."""
    i = math.floor(x)
    f = x - i
    f = f * f * (3 - 2 * f)
    return _hash(i) * (1 - f) + _hash(i + 1) * f


def _speaking(scene, t):
    """0 to 1: is the teacher speaking right now."""
    talk = scene.get("talk")
    if isinstance(talk, (list, tuple)):
        best = 0.0
        for span in talk:
            if isinstance(span, (list, tuple)) and len(span) >= 2 and _num(span[0]) and _num(span[1]):
                best = max(best, min(clamp((t - span[0]) / 0.07), clamp((span[1] - t) / 0.1)))
        return best
    f = (t / 2.6) % 1.0                                 # no times given: talk, with a short breath now and then
    breath = clamp((f - 0.84) / 0.03) * clamp((0.97 - f) / 0.03)
    return clamp((t - 0.3) / 0.1) * (1 - breath)


def _mouth(scene, t):
    """How far the mouth is open, 0 to 1: quick syllables shaped by a slower rise and fall."""
    syllable = _noise(t * 8.5)
    stress = 0.55 + 0.45 * _noise(t * 2.7 + 40)
    return clamp((syllable * 1.7 - 0.25) * stress) * _speaking(scene, t)


def _blink(t):
    """How open the eyes are, 1 open, 0 shut. A blink every three seconds or so, never quite regular."""
    period = 2.9
    for k in (math.floor(t / period), math.floor(t / period) - 1):
        d = (t - (k * period + 0.5 + _hash(k + 9) * 1.9)) / 0.17
        if 0 <= d <= 1:
            return 1 - math.sin(d * math.pi)
    return 1.0


def _teacher(canvas, x, feet, height, facing, target, t, scene, c):
    """Draw the teacher standing at (x, feet). The figure is 1000 units tall with y going up as minus.

    facing=1 means the board is on the right; -1 mirrors the whole figure.
    target is the point on screen the pointer aims at.
    """
    skin = scene.get("skin") or "#D9A074"
    hair = scene.get("hair") or "#2A1C1A"
    shirt = scene.get("shirt") or c["accent"]
    dark, shade = mix(c["ink"], "#000000", 0.25), mix(skin, "#7A3B1E", 0.28)
    s = height / 1000.0
    speak, mouth, eyes = _speaking(scene, t), _mouth(scene, t), _blink(t)
    tx, ty = (target[0] - x) / (s * facing), (target[1] - feet) / s

    canvas.save()
    canvas.translate(x, feet)
    canvas.scale(s * facing, s)
    canvas.drawOval(skia.Rect.MakeLTRB(-175, -16, 185, 24), _fill(c["ink"], 0.13))
    for lx in (-56, 56):                                # legs and shoes
        canvas.drawRRect(skia.RRect.MakeRectXY(skia.Rect.MakeLTRB(lx - 40, -340, lx + 40, -26), 28, 28), _fill(c["ink"]))
        canvas.drawRRect(skia.RRect.MakeRectXY(skia.Rect.MakeLTRB(lx - 44, -46, lx + 72, 0), 23, 23), _fill(dark))

    canvas.save()
    canvas.translate(0, math.sin(t * 1.7) * 3)          # breathing
    # The far arm hangs by the side and holds a book.
    arm = _stroke(mix(shirt, "#000000", 0.14), 54)
    canvas.drawPath(_polyline([(-98, -572), (-134, -452), (-106, -350)]), arm)
    canvas.save()
    canvas.translate(-104, -318)
    canvas.rotate(-10)
    canvas.drawRRect(skia.RRect.MakeRectXY(skia.Rect.MakeLTRB(-50, -66, 50, 66), 9, 9), _fill(mix(c["ink"], "#FFFFFF", 0.18)))
    canvas.drawRect(skia.Rect.MakeLTRB(-50, -40, 50, -28), _fill(c["paper"]))
    canvas.restore()
    canvas.drawCircle(-106, -344, 29, _fill(skin))
    # Body.
    canvas.drawRRect(skia.RRect.MakeRectXY(skia.Rect.MakeLTRB(-118, -612, 118, -300), 58, 58), _fill(shirt))
    canvas.drawRect(skia.Rect.MakeLTRB(-110, -400, 110, -300), _fill(shirt))
    canvas.drawRRect(skia.RRect.MakeRectXY(skia.Rect.MakeLTRB(-110, -330, 110, -286), 14, 14), _fill(c["ink"]))
    canvas.drawRect(skia.Rect.MakeLTRB(-30, -660, 30, -596), _fill(shade))
    canvas.drawPath(_polyline([(-46, -614), (46, -614), (0, -540)]), _fill(mix(c["paper"], "#FFFFFF", 0.6)))
    for by in (-490, -430):
        canvas.drawCircle(0, by, 7, _fill(mix(shirt, "#000000", 0.25)))

    # Head: bobs gently, nods a little more while speaking.
    canvas.save()
    canvas.translate(0, math.sin(t * 2.3 + 1) * (2.5 + 3.5 * speak) - mouth * 3)
    canvas.rotate(math.sin(t * 1.25) * (1.4 + 1.8 * speak) + 2, 0, -630)
    canvas.drawCircle(-4, -778, 152, _fill(hair))
    canvas.drawCircle(-52, -934, 58, _fill(hair))       # a bun
    canvas.drawCircle(-124, -748, 25, _fill(shade))
    canvas.drawRRect(skia.RRect.MakeRectXY(skia.Rect.MakeLTRB(-120, -884, 130, -628), 116, 120), _fill(skin))
    fringe = skia.Path()
    fringe.moveTo(-124, -768)
    fringe.cubicTo(-150, -935, 150, -940, 134, -782)
    fringe.cubicTo(112, -846, 44, -866, -28, -852)
    fringe.cubicTo(-80, -842, -110, -814, -124, -768)
    fringe.close()
    canvas.drawPath(fringe, _fill(hair))
    for ex in (-30, 66):                                # eyes, brows and round glasses
        canvas.drawCircle(ex - 34 if ex < 0 else ex + 34, -698, 21, _fill("#E8736B", 0.28))
        if eyes > 0.25:
            canvas.drawOval(skia.Rect.MakeLTRB(ex - 13, -742 - 18 * eyes, ex + 13, -742 + 18 * eyes), _fill("#1B1412"))
            canvas.drawCircle(ex + 5, -742 - 8 * eyes, 4.5, _fill("#FFFFFF", eyes))
        else:
            lid = skia.Path()
            lid.moveTo(ex - 15, -742)
            lid.quadTo(ex, -734, ex + 15, -742)
            canvas.drawPath(lid, _stroke("#1B1412", 6))
        brow = skia.Path()
        lift = 7 * mouth + 4 * (1 - eyes)
        brow.moveTo(ex - 20, -800 - lift)
        brow.quadTo(ex, -812 - lift, ex + 20, -800 - lift)
        canvas.drawPath(brow, _stroke(hair, 7))
        canvas.drawCircle(ex, -742, 38, _stroke(c["ink"], 5))
    canvas.drawLine(8, -744, 28, -744, _stroke(c["ink"], 5))
    nose = skia.Path()
    nose.moveTo(22, -716)
    nose.quadTo(34, -700, 20, -696)
    canvas.drawPath(nose, _stroke(shade, 5))
    mx, my, half = 20, -664, 25 - 6 * mouth
    lips = skia.Path()
    if mouth < 0.07:                                    # closed: a small smile
        lips.moveTo(mx - 24, my - 2)
        lips.quadTo(mx, my + 16, mx + 24, my - 2)
        canvas.drawPath(lips, _stroke("#5A1E22", 6))
    else:                                               # open: a dark shape with a tongue at the bottom
        drop = 8 + 34 * mouth
        lips.moveTo(mx - half, my)
        lips.quadTo(mx, my - 7, mx + half, my)
        lips.cubicTo(mx + half, my + drop * 1.25, mx - half, my + drop * 1.25, mx - half, my)
        lips.close()
        canvas.drawPath(lips, _fill("#5A1E22"))
        canvas.save()
        canvas.clipPath(lips, True)
        canvas.drawOval(skia.Rect.MakeLTRB(mx - half * 0.8, my + drop * 0.55, mx + half * 0.8, my + drop * 1.5), _fill("#E06A6A"))
        canvas.restore()
    canvas.restore()

    # The pointing arm: shoulder, bent elbow, hand, then the stick towards the target.
    sx, sy = 98, -574
    angle = clamp(math.atan2(ty - sy, tx - sx), -1.15, 0.8) + math.sin(t * 2.1) * 0.02 - mouth * 0.015
    ux, uy = math.cos(angle), math.sin(angle)
    reach, bone = 212, 132
    hx, hy = sx + ux * reach, sy + uy * reach
    bend = math.sqrt(bone * bone - (reach / 2) ** 2)
    ex, ey = (sx + hx) / 2 - uy * bend * 0.9, (sy + hy) / 2 + ux * bend * 0.9
    stick = clamp(math.hypot(tx - hx, ty - hy) - 14, 70, 330)
    canvas.drawLine(hx - ux * 26, hy - uy * 26, hx + ux * stick, hy + uy * stick, _stroke("#8C5E34", 11))
    canvas.drawLine(hx + ux * (stick - 26), hy + uy * (stick - 26), hx + ux * stick, hy + uy * stick, _stroke("#F6EFE2", 11))
    canvas.drawPath(_polyline([(sx, sy), (ex, ey), (hx, hy)]), _stroke(shirt, 54))
    canvas.drawPath(_polyline([(sx, sy), (ex, ey), (hx, hy)]), _stroke(mix(shirt, "#000000", 0.18), 3, 0.0))
    canvas.drawCircle(hx, hy, 30, _fill(skin))
    canvas.restore()
    canvas.restore()


_sizes = {}


def _shape(path):
    """Width divided by height of a picture file, read once."""
    if path not in _sizes:
        try:
            with Image.open(path) as img:
                _sizes[path] = img.width / max(1, img.height)
        except OSError:
            _sizes[path] = 1.0
    return _sizes[path]


def _desk(canvas, cx, floor, c):
    """A small desk with books, to fill the empty corner in a tall frame."""
    w, top = px(360), floor - px(230)
    wood = mix(c["accent"], c["ink"], 0.35)
    for lx in (cx - w * 0.4, cx + w * 0.4 - px(22)):
        canvas.drawRect(skia.Rect.MakeXYWH(lx, top, px(22), floor - top), _fill(mix(wood, "#000000", 0.2)))
    canvas.drawRRect(skia.RRect.MakeRectXY(skia.Rect.MakeXYWH(cx - w / 2, top - px(22), w, px(30)), px(8), px(8)), _fill(wood))
    y = top - px(22)
    for n, (bw, shade) in enumerate(((px(210), 0.0), (px(180), 0.45), (px(150), 0.2))):
        y -= px(38)
        canvas.drawRRect(skia.RRect.MakeRectXY(skia.Rect.MakeXYWH(cx - bw / 2 + (n - 1) * px(12), y, bw, px(36)), px(6), px(6)),
                         _fill(mix(c["ink"], c["accent"], shade)))
        canvas.drawRect(skia.Rect.MakeXYWH(cx - bw / 2 + (n - 1) * px(12) + px(16), y + px(13), bw * 0.3, px(8)),
                        _fill(c["paper"], 0.8))


def scene_teacher(canvas, scene, t, spec):
    c = spec["colors"]
    _page(canvas, scene, t, spec)
    x0, top, x1, bottom = _area()
    side = scene.get("side") if scene.get("side") in ("left", "right") else ("right" if TALL else "left")
    facing = 1 if side == "left" else -1
    if TALL:
        board = (x0, top, x1 - x0, H * 0.575 - top)
        tall, feet = H * 0.335, H * 0.935
        tx = x0 + (x1 - x0) * (0.24 if side == "left" else 0.76)
        _desk(canvas, x0 + (x1 - x0) * (0.74 if side == "left" else 0.26), feet, c)
    else:
        column = (x1 - x0) * 0.25
        board = (x0 + (column if side == "left" else 0), top, x1 - x0 - column, H * 0.86 - top)
        tall, feet = H * 0.74, H * 0.945
        tx = (x0 + column * 0.42) if side == "left" else (x1 - column * 0.42)
    canvas.drawLine(x0, feet + px(6), x1, feet + px(6), _stroke(mix(c["paper"], c["ink"], 0.18), px(4)))

    # The board: a dark panel in a frame, with a chalk tray under it.
    bx, by, bw, bh = board
    slate = mix(c["ink"], "#000000", 0.12)
    chalk = _on(slate, c)
    k = out_cubic(t / 0.5)
    canvas.save()
    canvas.translate(0, -(1 - k) * px(60))
    _panel(canvas, bx, by, bw, bh, px(26), mix(c["accent"], c["ink"], 0.25), k)
    rim = px(14)
    canvas.drawRRect(skia.RRect.MakeRectXY(skia.Rect.MakeXYWH(bx + rim, by + rim, bw - 2 * rim, bh - 2 * rim), px(14), px(14)),
                     _fill(slate, k))
    canvas.drawRRect(skia.RRect.MakeRectXY(skia.Rect.MakeXYWH(bx + bw * 0.3, by + bh - px(4), bw * 0.4, px(18)), px(8), px(8)),
                     _fill(mix(c["accent"], c["ink"], 0.45), k))
    canvas.clipRect(skia.Rect.MakeXYWH(bx + rim, by + rim, bw - 2 * rim, bh - 2 * rim), True)   # nothing spills off the board
    pad = px(54)
    ix, iy, iw, ih = bx + pad, by + pad, bw - 2 * pad, bh - 2 * pad
    points = _texts(scene.get("points"))[:5]
    times = _times(scene, [item for _, item in points], 1.0, 0.8)
    pictures = [p for p in (scene.get("images") or []) if isinstance(p, str)]
    aims = [(ix + px(40), iy + px(40))]                 # where the pointer rests before the first point
    y = _heading(canvas, scene.get("heading"), t, c, ix, iy, iw, 66, hex_colour=chalk)
    if scene.get("heading"):
        aims = [(ix + px(10), iy + px(40))]
    rest_h = iy + ih - y
    if pictures:
        if points and TALL:
            zone = (ix, y, iw, rest_h * 0.46)
            y += rest_h * 0.46 + px(24)
        elif points:
            zone = (ix + iw * 0.56, y, iw * 0.44, rest_h)
            iw = iw * 0.56 - px(30)
        else:
            zone = (ix, y, iw, rest_h)
        shape = clamp(_shape(pictures[0]), 0.5, 2.4)
        ph = min(zone[3], zone[2] / shape) * 0.93
        pw = ph * shape
        grow = out_back((t - 0.5) / 0.6)
        card(canvas, pictures[0], zone[0] + zone[2] / 2, zone[1] + zone[3] / 2, int(pw), int(ph), rot=-1.5 * (2 - grow),
             scale=max(0.0, grow), alpha=clamp((t - 0.5) / 0.25), border=px(10), radius=px(20))
        if not points:
            aims.append((zone[0] + zone[2] / 2 + (-pw / 2 if facing > 0 else pw / 2), zone[1] + zone[3] / 2))
            times = [0.9]
    if points:
        spots = _point_list(canvas, [text for text, _ in points], times, t, ix, y, iw, iy + ih - y,
                            chalk, c["accent"], _on(c["accent"], c), scene.get("mark") if scene.get("mark") in ("tick", "dot", "number") else "number",
                            px(50), centre=False)
        aims += [(sx - facing * px(46), sy) for sx, sy in spots]       # aim just beside the mark, not on it
    canvas.restore()

    # The pointer glides from one point to the next as each appears.
    order = sorted(range(len(times)), key=lambda i: times[i])
    aim = aims[0]
    for i in order:
        if i + 1 < len(aims):
            g = in_out((t - times[i] + 0.1) / 0.45)
            aim = (aim[0] + (aims[i + 1][0] - aim[0]) * g, aim[1] + (aims[i + 1][1] - aim[1]) * g)
    enter = out_cubic((t - 0.1) / 0.55)                 # the teacher steps in from the side
    canvas.save()
    canvas.translate(-facing * (1 - enter) * px(420), 0)
    _teacher(canvas, tx, feet, tall, facing, aim, t, scene, c)
    canvas.restore()


register("title", scene_title, min_length=3.4)
register("bullets", scene_bullets, min_length=5.2)
register("flow", scene_flow, min_length=5.8)
register("table", scene_table, min_length=5.2)
register("timeline", scene_timeline, min_length=5.8)
register("define", scene_define, min_length=4.6)
register("teacher", scene_teacher, min_length=5.6)
