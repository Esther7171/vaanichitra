"""Build a brand kit from what a business already has: a catalog PDF, a logo picture or a website.

Usage:
  python brandkit.py catalog.pdf --out brand.json
  python brandkit.py logo.png --out brand.json
  python brandkit.py https://example.com --out brand.json       (the logo is saved next to brand.json)

brand.json:
  "brand"    a guess at the name, check it
  "colors"   {"paper", "ink", "accent"}: copy this block straight into a reel spec
  "palette"  the main colours found, biggest first
  "logo"     path of the logo picture, relative to brand.json when it lies in the same folder, or null
  "fonts"    font names seen in the PDF or the site's CSS, for information only
  "source"   what was read
  "notes"    anything that was guessed or fell back to a default

These are good first guesses, not the official brand book. Websites are read without running JavaScript,
so a site that builds itself in the browser may give little.

Needs: pip install pillow numpy, and pymupdf for PDF files.
"""
import argparse
import colorsys
import io
import json
import os
import re
import sys
import urllib.error
import urllib.request
from collections import Counter
from html.parser import HTMLParser
from urllib.parse import unquote_to_bytes, urljoin, urlparse

import numpy as np
from PIL import Image, ImageOps

DEFAULT = {"paper": "#F4F1EA", "ink": "#14213D", "accent": "#B8935A"}      # same as the reel engine
AGENT = "vaanichitra"
TIMEOUT = 15
MAX_BYTES = 8 * 1024 * 1024
PICTURES = (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif", ".tif", ".tiff")
DASHES = "|\u2013\u2014\u00b7\u2022:"


# ---------- colour sums ----------

def to_rgb(code):
    return tuple(int(code[i:i + 2], 16) for i in (1, 3, 5))


def to_hex(rgb):
    return "#%02X%02X%02X" % tuple(int(np.clip(round(float(x)), 0, 255)) for x in rgb)


M = np.array([[0.4124, 0.3576, 0.1805], [0.2126, 0.7152, 0.0722], [0.0193, 0.1192, 0.9505]])
WHITE = np.array([0.9505, 1.0, 1.089])


def to_lab(rgb):
    c = np.asarray(rgb, dtype=float) / 255
    c = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    xyz = c @ M.T / WHITE
    f = np.where(xyz > 0.008856, np.cbrt(xyz), 7.787 * xyz + 16 / 116)
    return np.stack([116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])], axis=-1)


def from_lab(lab):
    l, a, b = (float(x) for x in lab)
    fy = (l + 16) / 116
    f = np.array([fy + a / 500, fy, fy - b / 200])
    xyz = np.where(f > 0.206893, f ** 3, (f - 16 / 116) / 7.787) * WHITE
    c = np.clip(np.linalg.inv(M) @ xyz, 0, 1)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - 0.055) * 255


def with_light(code, light, strength=1.0):
    """The same colour at another lightness (0 black, 100 white), and optionally weaker."""
    lab = to_lab(to_rgb(code))
    return to_hex(from_lab((light, lab[1] * strength, lab[2] * strength)))


def contrast(one, two):
    """WCAG contrast ratio, 1 to 21. Body text wants 4.5 or more, big text 3 or more."""
    def light(code):
        c = np.array(to_rgb(code)) / 255
        c = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
        return float(c @ M[1])
    a, b = sorted((light(one), light(two)), reverse=True)
    return (a + 0.05) / (b + 0.05)


# ---------- finding the main colours ----------

def main_colours(rgb, weight=None, k=8):
    """Group colours with a small weighted k-means in Lab. Returns [(hex, share)], biggest first."""
    rgb = np.asarray(rgb, dtype=float).reshape(-1, 3)
    if not len(rgb):
        return []
    weight = np.ones(len(rgb)) if weight is None else np.asarray(weight, dtype=float)
    # First count nearly equal colours together: thousands of pixels become a few hundred points.
    code = (rgb // 8).astype(int) @ np.array([1024, 32, 1])
    _, spot = np.unique(code, return_inverse=True)
    spot = spot.ravel()
    mass = np.bincount(spot, weight)
    mean = np.stack([np.bincount(spot, weight * rgb[:, i]) for i in range(3)], axis=1) / mass[:, None]
    lab = to_lab(mean)

    # Start from the biggest colour, then keep adding the one that is both big and far from the rest.
    picks = [int(np.argmax(mass))]
    gap = np.linalg.norm(lab - lab[picks[0]], axis=1)
    while len(picks) < min(k, len(mass)) and gap.max() > 6:
        picks.append(int(np.argmax(np.sqrt(mass) * gap)))
        gap = np.minimum(gap, np.linalg.norm(lab - lab[picks[-1]], axis=1))
    centre = lab[picks]
    for _ in range(25):
        near = np.argmin(((lab[:, None] - centre[None]) ** 2).sum(-1), axis=1)
        moved = np.array([np.average(lab[near == j], axis=0, weights=mass[near == j]) if (near == j).any()
                          else centre[j] for j in range(len(centre))])
        still = np.abs(moved - centre).max() < 0.05
        centre = moved
        if still:
            break
    found = []
    for j in range(len(centre)):
        mine = near == j
        if mine.any():
            # Report the most used real colour of the group, not a blend that appears nowhere.
            top = np.nonzero(mine)[0][np.argmax(mass[mine])]
            found.append((to_hex(mean[top]), float(mass[mine].sum() / mass.sum())))
    return sorted(found, key=lambda x: -x[1])


def picture_pixels(image, size=220):
    """Solid pixels of a picture as an n x 3 array."""
    image = ImageOps.exif_transpose(image).convert("RGBA")
    image.thumbnail((size, size))
    p = np.array(image).reshape(-1, 4)
    return p[p[:, 3] > 200][:, :3]


def choose(palette, notes, strong=None):
    """Pick paper, ink and accent for the reel engine from [(hex, share)]. strong: a colour the site names itself."""
    info = []
    for code, share in palette:
        lab = to_lab(to_rgb(code))
        info.append((code, share, float(lab[0]), float(np.hypot(lab[1], lab[2]))))

    # Accent: the colour that is both used a lot and strong. Near-white, near-black and greys do not count.
    lively = [x for x in info if x[3] > 18 and 12 < x[2] < 93 and x[1] > 0.0015]
    accent = strong
    if not accent and lively:
        accent = max(lively, key=lambda x: x[1] ** 0.5 * min(x[3], 70))[0]
    plain = not accent
    if plain:
        accent = DEFAULT["accent"]
        notes.append("no strong brand colour found, the accent is the default gold: change it if you like")

    # Paper: a light colour they already use. Pure white becomes a soft tint so white cards still stand out.
    light = [x for x in info if x[2] > 88 and x[3] < 16 and x[1] > 0.02]
    paper = max(light, key=lambda x: x[1])[0] if light else None
    if paper is None or to_lab(to_rgb(paper))[0] > 97:
        paper = DEFAULT["paper"] if plain else with_light(accent, 95.5, min(1.0, 4 / max(1.0, chroma(accent))))
    # Ink: their own dark colour, or a very dark version of the accent.
    dark = [x for x in info if x[2] < 32 and x[1] > 0.0003]          # small text covers few pixels
    other = [x for x in dark if np.linalg.norm(to_lab(to_rgb(x[0])) - to_lab(to_rgb(accent))) > 15]
    dark = other or dark                               # text in the accent colour itself would look flat
    ink = max(dark, key=lambda x: x[1] * (1 + x[3] / 20))[0] if dark else None
    if ink is None:
        ink = DEFAULT["ink"] if plain else with_light(accent, 14, min(1.0, 22 / max(1.0, chroma(accent))))
        notes.append("no dark text colour found, the ink colour was made up to match")
    if contrast(paper, ink) < 12:                      # easy to read, and leaves room for an accent in between
        for level in range(int(to_lab(to_rgb(ink))[0]), -1, -1):
            ink = with_light(ink, level)
            if contrast(paper, ink) >= 12:
                break
        notes.append("the ink colour was darkened so text is easy to read")

    # The engine writes in the accent colour on paper and on ink, so it has to stand out from both.
    def shows(code):
        return contrast(code, paper) >= 2.4 and contrast(code, ink) >= 3

    if not shows(accent):
        # Same hue, different lightness: the nearest one that works.
        hue, level, rich = colorsys.rgb_to_hls(*(v / 255 for v in to_rgb(accent)))
        tries = [to_hex([v * 255 for v in colorsys.hls_to_rgb(hue, n / 100, rich)])
                 for n in sorted(range(8, 93), key=lambda n: abs(n / 100 - level))]
        better = next((c for c in tries if shows(c)), DEFAULT["accent"])
        lighter = to_lab(to_rgb(better))[0] > to_lab(to_rgb(accent))[0]
        notes.append(f"accent {accent} was made {'lighter' if lighter else 'darker'} "
                     "so it shows on both the light and the dark background")
        accent = better
    return {"paper": paper.upper(), "ink": ink.upper(), "accent": accent.upper()}


def chroma(code):
    lab = to_lab(to_rgb(code))
    return float(np.hypot(lab[1], lab[2]))


def tidy_name(text):
    text = re.sub(r"\s+", " ", text or "").strip(" -_" + DASHES)
    return text[:60]


def name_from_file(path):
    stem = os.path.splitext(os.path.basename(path))[0]
    words = [w for w in re.split(r"[\s_\-.]+", stem) if w and not re.fullmatch(
        r"(?i)logo|final|copy|v?\d+|catalog(ue)?|brochure|icon|web|print|new|rgb|cmyk|white|black|transparent", w)]
    return tidy_name(" ".join(w if w.isupper() else w.capitalize() for w in words))


# ---------- picture ----------

def from_picture(path, folder):
    try:
        with Image.open(path) as image:
            palette = main_colours(picture_pixels(image))
    except OSError as why:
        sys.exit(f"{path} cannot be opened as a picture ({why}).")
    if not palette:
        sys.exit(f"{path} has no solid pixels to read colours from.")
    notes = ["the name was guessed from the file name"]
    return {"brand": name_from_file(path), "colors": choose(palette, notes), "palette": palette,
            "logo": os.path.abspath(path), "fonts": [], "notes": notes}


# ---------- PDF ----------

def from_pdf(path, folder):
    try:
        import pymupdf as fitz
    except ImportError:
        try:
            import fitz
        except ImportError:
            sys.exit("Reading a PDF needs PyMuPDF. Install it with: pip install pymupdf")
    try:
        doc = fitz.open(path)
    except Exception as why:                           # PyMuPDF has many error types of its own
        sys.exit(f"{path} cannot be opened as a PDF ({why}).")
    if doc.needs_pass:
        sys.exit(f"{path} is locked with a password.")
    if not len(doc):
        sys.exit(f"{path} has no pages.")
    notes, fonts, pictures, lines = [], Counter(), Counter(), []
    first_seen = {}
    pages = sorted({round(i * (len(doc) - 1) / 11) for i in range(12)}) if len(doc) > 12 else range(len(doc))
    design, everything = [], []
    for number in pages:
        page = doc[number]
        zoom = 260 / max(page.rect.width, page.rect.height, 1)
        pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), colorspace=fitz.csRGB, alpha=False)
        shot = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.stride)[:, :pix.width * 3]
        shot = shot.reshape(pix.height, pix.width, 3)
        # Product photos would drown the brand colours, so look at the page around them first.
        keep = np.ones(shot.shape[:2], dtype=bool)
        for item in page.get_image_info(xrefs=True):
            box = fitz.Rect(item["bbox"]) * page.rotation_matrix
            x0, y0, x1, y1 = (int(round(v * zoom)) for v in (box.x0, box.y0, box.x1, box.y1))
            keep[max(0, y0 - 1):max(0, y1 + 1), max(0, x0 - 1):max(0, x1 + 1)] = False
            if item.get("xref"):
                pictures[item["xref"]] += 1
                first_seen.setdefault(item["xref"], (number, box, page.rect))
        design.append(shot[keep])
        everything.append(shot.reshape(-1, 3))
        for font in page.get_fonts():
            fonts[re.sub(r"^[A-Z]{6}\+", "", font[3])] += 1
        if number == 0:
            for block in page.get_text("dict")["blocks"]:
                for line in block.get("lines", []):
                    text = "".join(s["text"] for s in line["spans"]).strip()
                    if len(re.findall(r"[^\W\d_]", text)) >= 2:
                        lines.append((max(s["size"] for s in line["spans"]), text))

    around, whole = np.concatenate(design), np.concatenate(everything)
    palette = main_colours(around)
    if len(around) < 0.05 * len(whole) or not any(chroma(c) > 18 and share > 0.0015 for c, share in palette):
        full = main_colours(whole)                     # scanned pages, or a design made only of pictures
        if any(chroma(c) > 18 for c, _ in full):
            notes.append("the colours come from the pictures in the PDF, because the pages around them are plain")
        palette = full

    # The logo is usually the small picture that comes back on many pages, or sits on the cover.
    logo, best = None, 0
    for xref, times in pictures.items():
        number, box, rect = first_seen[xref]
        part = box.width * box.height / max(1, rect.width * rect.height)
        if part > 0.2 or min(box.width, box.height) < 12:
            continue
        score = times + (1.5 if number == 0 else 0) if times > 1 or number == 0 else 0
        if score > best:
            logo, best = xref, score
    logo_path = None
    if logo:
        pix = fitz.Pixmap(doc, logo)
        mask = doc.extract_image(logo).get("smask", 0)
        if pix.colorspace is None:                     # a bare stencil, not a real picture
            pix = None
        else:
            if pix.colorspace.n != 3:
                pix = fitz.Pixmap(fitz.csRGB, pix)
            if mask and not pix.alpha:
                try:
                    pix = fitz.Pixmap(pix, fitz.Pixmap(doc, mask))
                except Exception:                      # a mask of another size: the solid logo is still useful
                    pass
        if pix:
            logo_path = os.path.join(folder, "logo.png")
            pix.save(logo_path)
            notes.append("the logo is a guess: the small picture on the cover or on most pages")
    if not logo_path:
        notes.append("no logo picture found in the PDF (it may be drawn as shapes)")

    title = tidy_name((doc.metadata or {}).get("title"))
    if re.search(r"(?i)untitled|\.(docx?|pptx?|indd|pdf|ai|cdr)\b|microsoft|^document\d*$", title):
        title = ""
    biggest = tidy_name(max(lines, key=lambda x: x[0])[1]) if lines else ""
    brand = biggest if biggest and len(biggest) <= 40 else title or name_from_file(path)
    notes.append("the name was guessed from the biggest words on the cover, the PDF title or the file name")
    return {"brand": brand, "colors": choose(palette, notes), "palette": palette, "logo": logo_path,
            "fonts": [f for f, _ in fonts.most_common(8)], "notes": notes}


# ---------- website ----------

def fetch(url):
    """Download one address. Returns (bytes, content type, final address)."""
    if url.startswith("data:"):
        head, _, body = url[5:].partition(",")
        raw = unquote_to_bytes(body)
        if head.endswith(";base64"):
            import base64
            raw = base64.b64decode(raw)
        return raw, head.split(";")[0], url
    if urlparse(url).scheme not in ("http", "https"):
        raise ValueError("only http and https addresses are read")
    ask = urllib.request.Request(url, headers={"User-Agent": AGENT, "Accept": "*/*"})
    with urllib.request.urlopen(ask, timeout=TIMEOUT) as answer:
        raw = answer.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            raise ValueError("the file is too big")
        return raw, answer.headers.get("Content-Type", ""), answer.geturl()


def as_text(raw, kind):
    found = re.search(r"charset=[\"']?([\w-]+)", kind) or re.search(rb"<meta[^>]+charset=[\"']?([\w-]+)", raw[:3000])
    name = found.group(1) if found else "utf-8"
    try:
        return raw.decode(name if isinstance(name, str) else name.decode("ascii"), "replace")
    except LookupError:
        return raw.decode("utf-8", "replace")


class Page(HTMLParser):
    """Collects only what the brand kit needs from a web page."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.meta, self.icons, self.sheets, self.logos = {}, [], [], []
        self.title, self.css, self.inside, self.base = "", [], None, None
        self.drawing = 0

    def handle_starttag(self, tag, attrs):
        a = {k: v or "" for k, v in attrs}
        if tag == "svg":
            self.drawing += 1                          # <title> inside a drawing is not the page title
        if tag == "base" and a.get("href"):
            self.base = self.base or a["href"]
        elif tag == "meta":
            key = (a.get("property") or a.get("name") or "").lower()
            if key and a.get("content"):
                self.meta.setdefault(key, a["content"].strip())
        elif tag == "link" and a.get("href"):
            rel = a.get("rel", "").lower().split()
            if "stylesheet" in rel:
                self.sheets.append(a["href"])
            elif "apple-touch-icon" in rel or "apple-touch-icon-precomposed" in rel:
                self.icons.append((180, a["href"]))
            elif "icon" in rel:
                size = re.match(r"\d+", a.get("sizes", ""))
                self.icons.append((int(size.group()) if size else 150 if ".svg" in a["href"] else 16, a["href"]))
        elif tag == "img":
            words = " ".join(a.get(k, "") for k in ("src", "class", "id", "alt")).lower()
            link = a.get("src") or a.get("data-src")
            if "logo" in words and link:
                self.logos.append(link)
        if tag == "style" or (tag == "title" and not self.drawing):
            self.inside = tag
        if a.get("style"):
            self.css.append(a["style"] + ";")

    def handle_endtag(self, tag):
        if tag == "svg":
            self.drawing = max(0, self.drawing - 1)
        if tag == self.inside:
            self.inside = None

    def handle_data(self, data):
        if self.inside == "style":
            self.css.append(data)
        elif self.inside == "title":
            self.title += data


def css_colour(text):
    """'#abc', '#aabbcc', 'rgb(...)' or 'hsl(...)' to '#AABBCC'. None for anything else or mostly clear colours."""
    text = text.strip().lower()
    if text.startswith("#"):
        h = text[1:]
        if len(h) in (3, 4):
            h = "".join(c * 2 for c in h)
        if len(h) == 8 and int(h[6:], 16) < 128:
            return None
        return "#" + h[:6].upper() if len(h) in (6, 8) else None
    found = re.match(r"(rgb|hsl)a?\(([^)]*)\)", text)
    if not found:
        return None
    bits = re.findall(r"(-?[\d.]+)(%?)", found.group(2))
    try:
        n = [float(x) for x, _ in bits]
        if len(n) < 3 or (len(n) > 3 and n[3] / (100 if bits[3][1] else 1) < 0.5):
            return None
        if found.group(1) == "rgb":
            return to_hex([x * 2.55 if p else x for x, (_, p) in zip(n[:3], bits)])
        return to_hex([x * 255 for x in colorsys.hls_to_rgb(n[0] % 360 / 360, min(1, n[2] / 100), min(1, n[1] / 100))])
    except ValueError:
        return None


COLOUR = r"#[0-9a-fA-F]{3,8}\b|(?:rgb|hsl)a?\([^)]*\)"


def css_facts(css):
    """Count the colours and fonts of a stylesheet. Also returns colours the site itself calls its brand colour."""
    css = re.sub(r"/\*.*?\*/", " ", css, flags=re.S)
    counts, named, fonts = Counter(), Counter(), Counter()
    for name, value in re.findall(r"([\w-]+)\s*:\s*([^;{}]+)", css):
        low = name.lower()
        if low.startswith("--wp--preset"):             # WordPress ships the same rainbow with every site
            continue
        if low == "font-family":
            first = value.split(",")[0].replace("!important", "").strip(" \"'\n\t")
            if first and not re.match(r"(?i)var\(|inherit|initial|unset|sans-serif|serif|monospace|system-ui|-apple-"
                                      r"|blinkmac|ui-|.*(icon|awesome|emoji)", first):
                fonts[first] += 1
            continue
        for found in re.findall(COLOUR, value):
            code = css_colour(found)
            if code:
                counts[code] += 3 if "background" in low else 1
                if re.search(r"(?:^|-)(brand|primary|accent|theme)(?:-(?:color|colour|main|base|500|600|default))?$", low):
                    named[code] += 1
    return counts, named, fonts


def save_logo(raw, kind, folder):
    """Save a downloaded logo as logo.png, whatever it came as. Returns the path or None."""
    out = os.path.join(folder, "logo.png")
    if b"<svg" in raw[:4000].lower():
        try:                                           # skia is there when the reel engine is installed
            import skia
            view = skia.SVGDOM.MakeFromStream(skia.MemoryStream(raw))
            size = view.containerSize()
            w, h = size.width(), size.height()
            box = re.search(rb"viewBox=[\"']\s*[-\d.]+[\s,]+[-\d.]+[\s,]+([\d.]+)[\s,]+([\d.]+)", raw)
            if box and (w < 2 or h < 2 or b"%" in (re.search(rb"<svg[^>]*?\swidth=[\"']([^\"']*)", raw) or [b"", b"%"])[1]):
                w, h = float(box.group(1)), float(box.group(2))
            if w < 1 or h < 1:
                return None
            zoom = 800 / max(w, h)
            surface = skia.Surface(max(1, round(w * zoom)), max(1, round(h * zoom)))
            canvas = surface.getCanvas()
            canvas.clear(skia.ColorTRANSPARENT)
            canvas.scale(zoom, zoom)
            view.setContainerSize(skia.Size(w, h))
            view.render(canvas)
            picture = Image.fromarray(surface.toarray(colorType=skia.kRGBA_8888_ColorType,
                                                      alphaType=skia.kUnpremul_AlphaType))
            if not (np.array(picture)[..., 3] > 0).any():
                return None
            picture.save(out)
            return out
        except Exception:                              # no skia, or a drawing it cannot read
            return None
    try:
        with Image.open(io.BytesIO(raw)) as image:
            image.convert("RGBA").save(out)
        return out
    except Exception:                                  # not a picture after all
        return None


def from_web(url, folder):
    try:
        raw, kind, url = fetch(url)
    except (urllib.error.URLError, OSError, ValueError) as why:
        sys.exit(f"{url} could not be read ({why}).")
    if "html" not in kind.lower() and b"<html" not in raw[:3000].lower():
        sys.exit(f"{url} is not a web page ({kind or 'unknown type'}). Download the file and pass its path instead.")
    page = Page()
    page.feed(as_text(raw, kind))
    base = urljoin(url, page.base) if page.base else url
    notes = []

    css = "\n".join(page.css)
    for link in list(dict.fromkeys(page.sheets))[:8]:
        try:
            sheet, sheet_kind, _ = fetch(urljoin(base, link))
            css += "\n" + as_text(sheet, sheet_kind)
        except (urllib.error.URLError, OSError, ValueError):
            notes.append("one stylesheet could not be read")
    counts, named, fonts = css_facts(css)

    logo, seen = None, page.logos[:4] + [link for _, link in sorted(page.icons, key=lambda x: -x[0])[:4]]
    shared = page.meta.get("og:image") or page.meta.get("twitter:image")
    for link in seen + ([shared] if shared else []):
        try:
            data, data_kind, _ = fetch(urljoin(base, link))
        except (urllib.error.URLError, OSError, ValueError):
            continue
        logo = save_logo(data, data_kind, folder)
        if logo:
            if link == shared and link not in seen:
                notes.append("no logo found, saved the site's sharing picture instead")
            elif link not in page.logos:
                notes.append("the logo is the site's icon")
            break

    # Weigh three sources: CSS colours by how often they are used, the logo, and the colour the site names itself.
    colours, weight = [], []
    total = sum(counts.values())
    for code, n in counts.items():
        colours.append(to_rgb(code))
        weight.append(n / total)
    if logo:
        with Image.open(logo) as image:
            pixels = picture_pixels(image, 120)
        if len(pixels):
            colours += [tuple(p) for p in pixels.tolist()]
            weight += [0.5 / len(pixels)] * len(pixels)
    theme = css_colour(page.meta.get("theme-color", ""))
    strong = None
    for code in [theme] + [c for c, _ in named.most_common()]:
        if code and chroma(code) > 18 and 12 < to_lab(to_rgb(code))[0] < 93:
            strong = code
            break
    if strong:
        colours.append(to_rgb(strong))
        weight.append(0.5)
    palette = main_colours(colours, weight) if colours else []
    if not palette:
        notes.append("no colours found, the site may build itself with JavaScript")

    host = (urlparse(url).hostname or "").removeprefix("www.")
    title = re.sub(r"\s+", " ", page.title).strip()
    brand = tidy_name(page.meta.get("og:site_name") or page.meta.get("application-name"))
    if not brand and title:
        # "Buy bags online | Acme" : take the part that looks like the web address, else the shortest.
        parts = [tidy_name(x) for x in re.split(r"\s+-\s+|\s*[%s]\s+" % re.escape(DASHES), title) if tidy_name(x)]
        flat = [re.sub(r"\W", "", x).lower() for x in parts]
        first = re.sub(r"\W", "", host.split(".")[0])
        match = [p for p, f in zip(parts, flat) if f and (f in first or first in f)]
        brand = min(match or parts or [""], key=len)
    brand = brand or tidy_name(host.split(".")[0].capitalize())
    return {"brand": brand, "colors": choose(palette, notes, strong), "palette": palette, "logo": logo,
            "fonts": [f for f, _ in fonts.most_common(8)], "notes": notes}


def main():
    p = argparse.ArgumentParser(description="Build a brand kit (name, colours, logo, fonts) from a PDF, a logo picture "
                                            "or a website. The result is a first guess: look it over before using it.")
    p.add_argument("source", metavar="SOURCE", help="a PDF, a picture, or a web address")
    p.add_argument("--out", default="brand.json", metavar="brand.json")
    a = p.parse_args()

    out = os.path.abspath(a.out)
    folder = os.path.dirname(out)
    os.makedirs(folder, exist_ok=True)
    web = re.match(r"(?i)https?://", a.source)
    if web:
        kit = from_web(a.source, folder)
    elif not os.path.isfile(a.source):
        sys.exit(f"{a.source} was not found. For a website, start the address with https://")
    elif a.source.lower().endswith(".pdf"):
        kit = from_pdf(a.source, folder)
    elif a.source.lower().endswith(PICTURES):
        kit = from_picture(a.source, folder)
    else:
        sys.exit("SOURCE must be a PDF, a picture (png, jpg, webp) or a web address.")

    logo = kit["logo"]
    if logo:
        try:
            near = os.path.relpath(logo, folder)
        except ValueError:                             # another drive on Windows
            near = ".."
        logo = (logo if near.startswith("..") else near).replace("\\", "/")
    kit = {"brand": kit["brand"], "colors": kit["colors"], "palette": [c for c, _ in kit["palette"]],
           "logo": logo, "fonts": kit["fonts"], "source": a.source, "notes": list(dict.fromkeys(kit["notes"]))}
    with open(out, "w", encoding="utf-8") as f:
        json.dump(kit, f, ensure_ascii=False, indent=2)
        f.write("\n")
    c = kit["colors"]
    print(f"saved {out}")
    print(f"  brand   {kit['brand']}")
    print(f"  paper {c['paper']}  ink {c['ink']}  accent {c['accent']}  (text contrast {contrast(c['paper'], c['ink']):.1f})")
    print(f"  logo    {logo or 'not found'}")
    for note in kit["notes"]:
        print(f"  note: {note}")


if __name__ == "__main__":
    main()
