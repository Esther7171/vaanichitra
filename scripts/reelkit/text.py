"""Fonts, measuring, drawing lines of text, and the word-by-word headline.

All text is shaped by Skia's paragraph engine, so vowel signs, joined letters and
right-to-left scripts come out right without any extra library.
"""
import re
import sys
import unicodedata

from skia import textlayout

from .core import *  # noqa: F401,F403

# Scripts whose letters change shape or order next to each other. Never split these into
# single characters: Hebrew and Arabic, the Indian scripts, Thai to Myanmar, Khmer.
_COMPLEX = re.compile("[\u0590-\u08FF\u0900-\u109F\u1780-\u17FF\u1CD0-\u1CFF\uA8E0-\uA8FF\uFB1D-\uFDFF\uFE70-\uFEFE]")

# Family names to try in order: Windows, then macOS, then Linux.
_LATIN = ["Segoe UI", "Helvetica Neue", "Noto Sans", "DejaVu Sans", "Liberation Sans", "Arial"]
_SERIF = ["Georgia", "Noto Serif", "DejaVu Serif", "Times New Roman"]
_SCRIPTS = [  # first and last character of the script, then its families
    ("\u0590", "\u05FF", ["Segoe UI", "Arial Hebrew", "Noto Sans Hebrew", "DejaVu Sans"]),
    ("\u0600", "\u08FF", ["Segoe UI", "Geeza Pro", "Noto Naskh Arabic", "Noto Sans Arabic", "DejaVu Sans"]),
    ("\u0900", "\u097F", ["Nirmala UI", "Kohinoor Devanagari", "Devanagari Sangam MN", "Noto Sans Devanagari", "Lohit Devanagari"]),
    ("\u0980", "\u09FF", ["Nirmala UI", "Kohinoor Bangla", "Bangla Sangam MN", "Noto Sans Bengali", "Lohit Bengali"]),
    ("\u0A00", "\u0A7F", ["Nirmala UI", "Mukta Mahee", "Gurmukhi Sangam MN", "Gurmukhi MN", "Noto Sans Gurmukhi", "Lohit Gurmukhi"]),
    ("\u0A80", "\u0AFF", ["Nirmala UI", "Kohinoor Gujarati", "Gujarati Sangam MN", "Noto Sans Gujarati", "Lohit Gujarati"]),
    ("\u0B00", "\u0B7F", ["Nirmala UI", "Noto Sans Oriya", "Oriya Sangam MN", "Lohit Odia"]),
    ("\u0B80", "\u0BFF", ["Nirmala UI", "Tamil Sangam MN", "Noto Sans Tamil", "Lohit Tamil"]),
    ("\u0C00", "\u0C7F", ["Nirmala UI", "Kohinoor Telugu", "Telugu Sangam MN", "Noto Sans Telugu", "Lohit Telugu"]),
    ("\u0C80", "\u0CFF", ["Nirmala UI", "Noto Sans Kannada", "Kannada Sangam MN", "Lohit Kannada"]),
    ("\u0D00", "\u0D7F", ["Nirmala UI", "Malayalam Sangam MN", "Noto Sans Malayalam", "Lohit Malayalam"]),
]


def is_indic(text):
    """True when the text must be drawn as whole words (Indian scripts, Arabic, Urdu and the like)."""
    return bool(_COMPLEX.search(text))


_system = skia.FontMgr()
_provider = textlayout.TypefaceFontProvider()   # holds every font we picked, under our own names
_found, _names, _picked, _fonts, _shaped, _text = {}, {}, {}, {}, {}, {}


def _family(name, weight):
    """A system font by family name, or None."""
    key = (name, weight)
    if key not in _found:
        style = skia.FontStyle(weight, skia.FontStyle.kNormal_Width, skia.FontStyle.kUpright_Slant)
        _found[key] = _system.matchFamilyStyle(name, style)
    return _found[key]


def _playfair():
    """The bundled headline font, set to bold."""
    if "playfair" not in _found:
        path = os.path.join(FONTS, "PlayfairDisplay.ttf")
        face = skia.Typeface.MakeFromFile(path) if os.path.isfile(path) else None
        if face:
            axis = skia.FontArguments.VariationPosition.Coordinate(int.from_bytes(b"wght", "big"), 700.0)
            place = skia.FontArguments.VariationPosition(skia.FontArguments.VariationPosition.Coordinates([axis]))
            args = skia.FontArguments()
            args.setVariationDesignPosition(place)
            face = face.makeClone(args) or face
        _found["playfair"] = face
    return _found["playfair"]


def _face(role, char):
    """The best font we can find that really has this character."""
    key = (role, char)
    if key not in _picked:
        weight = 700 if role == "display" or is_indic(char) else 600
        families = next((names for lo, hi, names in _SCRIPTS if lo <= char <= hi), [])
        choices = [_playfair] if role == "display" and not families else []
        names = families + (_SERIF if role == "display" else []) + _LATIN
        choices += [lambda name=name: _family(name, weight) for name in names]
        style = skia.FontStyle(weight, skia.FontStyle.kNormal_Width, skia.FontStyle.kUpright_Slant)
        choices.append(lambda: _system.matchFamilyStyleCharacter("", style, [], ord(char)))
        face = None
        for choice in choices:
            face = choice()
            if face and face.unicharToGlyph(ord(char)):
                break
        else:   # nobody has it: draw a box in the normal font, never crash
            face = _face(role, "n") if char != "n" else skia.Typeface.MakeDefault()
        _picked[key] = face
    return _picked[key]


def _name(face):
    """Register the font once and return the name the paragraph engine knows it by."""
    uid = face.uniqueID()
    if uid not in _names:
        _names[uid] = "reel-%d" % uid
        _provider.registerTypeface(face, _names[uid])
    return _names[uid]


def _visible(text):
    return [ch for ch in text if not ch.isspace() and unicodedata.category(ch)[0] not in "CM"]


def _faces(role, word):
    """Every font this word needs, its own script first so digits and marks match the letters."""
    chars = sorted(_visible(word) or ["n"], key=lambda ch: not is_indic(ch))
    faces = []
    for ch in chars:
        face = _face(role, ch)
        if all(face.uniqueID() != f.uniqueID() for f in faces):
            faces.append(face)
    return faces


def font_for(role, size, text):
    """The skia.Font for the text. role is 'display' (headlines) or 'label' (small capitals, buttons)."""
    face = _faces(role, text)[0]
    key = (face.uniqueID(), size)
    if key not in _fonts:
        _fonts[key] = skia.Font(face, size)
        _fonts[key].setSubpixel(True)
    return _fonts[key]


def _direction(text, default="L"):
    """'R' or 'L', from the first letter that has a direction."""
    for ch in text:
        kind = unicodedata.bidirectional(ch)
        if kind in ("R", "AL"):
            return "R"
        if kind == "L":
            return "L"
    return default


_engine = {}


def _unicode():
    """Skia's language data, or None if this machine cannot load it (then text is drawn unshaped)."""
    if "icu" not in _engine:
        # Skia looks beside python.exe first and prints "datafile missing" even though it then finds
        # the file in its own folder, so its messages are hidden for this one call.
        try:
            keep, quiet = os.dup(2), os.open(os.devnull, os.O_WRONLY)
        except OSError:      # started without a console: nothing to hide
            keep = None
        if keep is not None:
            os.dup2(quiet, 2)
            os.close(quiet)
        try:
            _engine["icu"] = skia.Unicode.ICU_Make()
        finally:
            if keep is not None:
                os.dup2(keep, 2)
                os.close(keep)
        if not _engine["icu"]:
            print("Text shaping is not available: Hindi, Urdu and similar scripts will look wrong.", file=sys.stderr)
    return _engine["icu"]


def _shape(text, role, size, hex_colour):
    """Lay out one line. Returns (paragraph or None, advance width, baseline, height)."""
    key = (text, role, size, hex_colour)
    if key in _shaped:
        return _shaped[key]
    text = re.sub(r"[\r\n\t]", " ", text)
    icu = _unicode()
    if not icu:
        font = font_for(role, size, text)
        m = font.getMetrics()
        _shaped[key] = (None, font.measureText(text), -m.fAscent, m.fDescent - m.fAscent)
        return _shaped[key]

    def style(word):
        s = textlayout.TextStyle()
        s.setFontFamilies([_name(f) for f in _faces(role, word)])
        s.setFontSize(size)
        s.setColor(colour(hex_colour))
        return s

    # Each word gets its own fonts, so a Hindi line keeps the usual look for its English words.
    words = re.findall(r"\s*\S+\s*$|\s*\S+|\s+", text) or [text]
    styles = [style(w) for w in words]
    whole = textlayout.ParagraphStyle()
    whole.setTextStyle(styles[0])
    fonts = textlayout.FontCollection()
    fonts.setDefaultFontManager(_provider)
    builder = textlayout.ParagraphBuilder.make(whole, fonts, icu)
    rtl = _direction(text) == "R"
    for i, word in enumerate(words):
        builder.pushStyle(styles[i])
        # These two invisible marks make the line read right to left, full stops included.
        builder.addText(("\u202B" if rtl and i == 0 else "") + word + ("\u202C" if rtl and i == len(words) - 1 else ""))
        builder.pop()
    para = builder.Build()
    para.layout(1e6)
    _shaped[key] = (para, para.MaxIntrinsicWidth, para.AlphabeticBaseline, para.Height)
    return _shaped[key]


def text_image(text, role, size, hex_colour):
    """Return (skia image, advance width, ascent, pad). The image has `pad` clear pixels all round."""
    key = (text, role, size, hex_colour)
    if key not in _text:
        para, advance, baseline, height = _shape(text, role, size, hex_colour)
        ascent = math.ceil(baseline)
        pad = int(size) // 3
        surface = skia.Surface(math.ceil(advance) + pad * 2 + 1, math.ceil(height) + 1 + pad * 2)
        canvas = surface.getCanvas()
        canvas.clear(skia.ColorTRANSPARENT)
        if para:
            para.paint(canvas, pad, pad + ascent - baseline)
        else:
            canvas.drawString(text, pad, pad + ascent, font_for(role, size, text), skia.Paint(Color=colour(hex_colour), AntiAlias=True))
        _text[key] = (surface.makeImageSnapshot(), advance, ascent, pad)
    return _text[key]


def draw_text(canvas, text, x, baseline, role, size, hex_colour, alpha=1.0, anchor="left", tracking=0):
    """Draw one line. With tracking, each character is spaced out (capitals in labels)."""
    if alpha <= 0.003 or not text:
        return 0
    paint = skia.Paint(AntiAlias=True)
    paint.setAlphaf(clamp(alpha))
    if tracking and not is_indic(text):
        parts = [text_image(ch, role, size, hex_colour) for ch in unicodedata.normalize("NFC", text)]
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
    return _shape(text, role, size, "#000000")[1]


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


def _screen_order(words, base):
    """Positions of the words from left to right on screen. Urdu and Arabic lines run the other way.

    base is the direction of the whole headline, 'R' or 'L'."""
    runs, last = [], base
    for i, word in enumerate(words):
        last = _direction(word, "L" if last == "L" else base)   # a number after an English word stays with it
        if not runs or runs[-1][0] != last:
            runs.append((last, []))
        runs[-1][1].append(i)
    if base == "R":
        runs.reverse()
    return [i for way, run in runs for i in (run[::-1] if way == "R" else run)]


def headline(canvas, text, t, top_baseline, hex_colour, accent, size=82, start=0.3, width=940):
    """Words rise in one after another, then a short accent bar grows under the last line."""
    if not text:
        return
    while size > 48 and len(wrap(text, "display", size, width)) > 3:
        size -= 6
    lines = wrap(text, "display", size, width)
    space, step, n = measure("n n", "display", size) - 2 * measure("n", "display", size), size * 1.18, 0
    base = _direction(text)
    if is_indic(text):
        step = size * 1.3   # room for the signs above and below the letters
    for row, words in enumerate(lines):
        total = sum(measure(w, "display", size) for w in words) + space * (len(words) - 1)
        x = W / 2 - total / 2
        for i in _screen_order(words, base):
            word = words[i]
            k = out_cubic((t - start - (n + i) * 0.07) / 0.45)
            draw_text(canvas, word, x, top_baseline + row * step + (1 - k) * 46, "display", size, hex_colour, k)
            x += measure(word, "display", size) + space
        n += len(words)
    k = out_cubic((t - start - n * 0.07 - 0.1) / 0.5)
    if k > 0:
        y = top_baseline + (len(lines) - 1) * step + size * 0.42
        canvas.drawRect(skia.Rect.MakeXYWH(W / 2 - 90 * k, y, 180 * k, 7), skia.Paint(Color=colour(accent), AntiAlias=True))
