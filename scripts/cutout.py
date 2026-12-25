"""Cut a product out of a photo with a plain background. No AI model, nothing is downloaded.

Good at: products shot on a plain wall, paper sweep or studio backdrop, soft gradients and soft shadows included.
Not good at: rooms, streets, shelves, people in front of things, glass, and white products on white paper.
A photo like that is reported as "background too busy, left unchanged" and no file is written for it.

Usage:
  python cutout.py photo.jpg --out cut
  python cutout.py a.jpg b.jpg c.jpg --out cut --bg "#F4F1EA" --shadow
  python cutout.py bag.jpg --out cut --holes cut       (also open the gap inside a handle on a white backdrop)

From other code:
  from cutout import cutout
  picture = cutout(Image.open("photo.jpg"))            (RGBA; the whole photo comes back if it was too busy)

Needs: pip install pillow numpy scipy. OpenCV and rembg are used only if they are already installed.
"""
import argparse
import glob
import importlib.util
import os
import sys

import numpy as np
from PIL import Image, ImageOps
from scipy import ndimage

PAPER = "#F4F1EA"        # the reel engine's default background
LONGEST = 2400           # bigger photos are made smaller first: plenty for a 1080p or 1920p reel
BUSY = "background too busy, left unchanged"
UNCLEAR = "no clear product found, left unchanged"


class NotPlain(Exception):
    """This photo is not one the simple method can do well."""


# ---------- colour ----------

def to_lab(rgb):
    """sRGB 0..255 to CIE Lab, where equal distances look about equally different to the eye."""
    c = np.asarray(rgb, dtype=np.float32) / 255
    c = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    m = np.array([[0.4124, 0.3576, 0.1805], [0.2126, 0.7152, 0.0722], [0.0193, 0.1192, 0.9505]], dtype=np.float32)
    xyz = c @ m.T / np.array([0.9505, 1.0, 1.089], dtype=np.float32)
    f = np.where(xyz > 0.008856, np.cbrt(xyz), 7.787 * xyz + 16 / 116)
    return np.stack([116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])], axis=-1)


# ---------- what does the background look like ----------

def surface_terms(h, w):
    """A gentle curved surface over the picture: enough for a gradient or darker corners."""
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    x, y = x / max(1, w - 1) * 2 - 1, y / max(1, h - 1) * 2 - 1
    return np.stack([np.ones_like(x), x, y, x * x, y * y, x * y], axis=-1)


def fit_surface(terms, lab, where):
    """Fit the background colour as a smooth surface, ignoring pixels that clearly do not belong."""
    a, b = terms[where], lab[where]
    if len(a) > 40000:                                   # plenty for six numbers per channel
        step = len(a) // 40000 + 1
        a, b = a[::step], b[::step]
    middle = np.median(b, axis=0)
    off = np.linalg.norm(b - middle, axis=1)
    keep = off <= max(12.0, np.percentile(off, 60))
    for _ in range(6):
        fit = np.linalg.lstsq(a[keep], b[keep], rcond=None)[0]
        off = np.linalg.norm(b - a @ fit, axis=1)
        keep = off <= max(4.0, 2.5 * np.median(off[keep]))
        if keep.sum() < 50:
            raise NotPlain(BUSY)
    return fit


def background_mask(rgb, holes="auto"):
    """True where the backdrop is. Works on a small copy (about 900 pixels). Raises NotPlain if there is none.

    Returns (mask, notes)."""
    h, w = rgb.shape[:2]
    notes = []
    # A light blur calms camera noise and JPEG blocks before anything is measured.
    lab = to_lab(ndimage.gaussian_filter(rgb.astype(np.float32), (0.7, 0.7, 0)))
    terms = surface_terms(h, w)
    rim = max(3, round(min(h, w) * 0.02))
    border = np.ones((h, w), dtype=bool)
    border[rim:-rim, rim:-rim] = False

    # 1. Is the border one smooth surface? Spread is how far a typical backdrop pixel is from it.
    fit = fit_surface(terms, lab, border)
    off = np.linalg.norm(lab - terms @ fit, axis=-1)
    near = off[border] < 7
    if near.mean() < 0.55:
        raise NotPlain(BUSY)
    spread = float(np.sqrt(np.mean(off[border][near] ** 2)))
    if spread > 3.6:
        raise NotPlain(BUSY)
    limit = float(np.clip(4 * spread, 5, 9))

    # 2. How fast lightness changes from pixel to pixel. Real shadows fade, product edges jump.
    light = ndimage.gaussian_filter(lab[..., 0], 1.0)
    slope = np.hypot(ndimage.sobel(light, 0), ndimage.sobel(light, 1)) / 8
    everywhere = np.ones((3, 3), dtype=bool)

    for again in range(3):
        model = terms @ fit
        diff = lab - model
        off = np.linalg.norm(diff, axis=-1)
        plain = off < limit
        # A shadow is the same colour, only darker. When a colour gets darker its a and b shrink with it.
        darker = np.clip(lab[..., 0] / np.maximum(model[..., 0], 1), 0, 1.2)
        tint = np.hypot(lab[..., 1] - model[..., 1] * darker, lab[..., 2] - model[..., 2] * darker)
        strength = np.hypot(model[..., 1], model[..., 2])
        shade = (darker > 0.5) & (darker < 1.02) & (tint < 6)
        # On a coloured backdrop a hard-edged shadow still gives itself away by its colour. On white or grey
        # it could just as well be a grey product, so there it stays with the product.
        hard = shade & (strength > 8) & (tint < np.minimum(5, strength * 0.45))
        # Flood in from the edges: only backdrop that is joined to the border counts. A grey product can look like
        # a shadow of a white wall. The give-away is a sharp outline against the backdrop, which soft shadows do
        # not have. When that shows up, try again and accept only paler shadows.
        for palest in (0.5, 0.75, 0.88, 2):
            soft = shade & (slope < 1.6) & (darker > palest)
            names, _ = ndimage.label(plain | soft | hard, structure=everywhere)
            touching = np.unique(names[border & plain])
            back = np.isin(names, touching[touching > 0])
            shadow = ndimage.binary_opening(back & ~plain & ~hard, iterations=2)
            if shadow.sum() < h * w * 0.002:
                break
            rim_line = (slope > 1.6) & ~back
            outline = rim_line & ndimage.binary_dilation(shadow, iterations=5) \
                & ndimage.binary_dilation(back & plain, iterations=5)
            if outline.sum() < 0.6 * np.sqrt(shadow.sum()):
                break
        paler = palest > 0.5
        if again < 2 and (back & plain).sum() > 500:
            fit = fit_surface(terms, lab, back & plain)
    if paler:
        notes.append("the product and its shadow are alike, so some shadow may remain")
    # A table top or floor joins the product to the sides of the photo: that is not a plain backdrop.
    sides = [1 - back[edge].mean() for edge in (np.s_[:rim], np.s_[-rim:], np.s_[:, :rim], np.s_[:, -rim:])]
    if back[border].mean() < 0.72 or max(sides) > 0.95:
        raise NotPlain(BUSY)

    # 3. Close pinholes and hairlines the flood left in the backdrop, drop specks of dust.
    product = ndimage.binary_opening(~back, iterations=1) | (~back & ndimage.binary_dilation(
        ndimage.binary_erosion(~back, iterations=2), iterations=6))
    names, count = ndimage.label(product, structure=everywhere)
    if not count:
        raise NotPlain(UNCLEAR)
    sizes = ndimage.sum_labels(product, names, np.arange(1, count + 1))
    if paler and sizes.max() < 0.85 * sizes.sum():         # only scraps of a pale product were found
        raise NotPlain(UNCLEAR)
    product = np.isin(names, 1 + np.nonzero(sizes >= max(30, sizes.max() * 0.02))[0])

    # 4. Backdrop seen through the product: the gap inside a bag handle. On a white backdrop this could be a
    #    white label instead, so it is only opened there when asked.
    enclosed, inner = ndimage.binary_fill_holes(product), np.zeros((h, w), dtype=bool)
    names, count = ndimage.label(enclosed & plain)
    kept = 0
    for n, box in enumerate(ndimage.find_objects(names), 1):
        spot = names[box] == n
        if spot.sum() < h * w * 0.0004:
            continue
        match = np.median(off[box][spot]) < max(2.5, 1.5 * spread)
        # Labels are white or black, so a match with a coloured or mid-tone backdrop is no accident.
        coloured = np.median(strength[box][spot]) > 8 or 12 < np.median(model[..., 0][box][spot]) < 92
        if match and (holes == "cut" or (holes == "auto" and coloured)):
            inner[box] |= spot
        elif match and holes == "auto":
            kept += 1
    if kept:
        notes.append(f"{kept} backdrop-coloured area(s) inside the product kept, use --holes cut to open them")
    product = enclosed & ~inner

    share = product.mean()
    if share < 0.004 or share > 0.93:
        raise NotPlain(UNCLEAR)
    # A product and backdrop of nearly the same colour give a ragged guess. Better to say so.
    edge = product & ~ndimage.binary_erosion(product, iterations=3)
    if np.median(np.linalg.norm(lab - model, axis=-1)[edge]) < limit * 1.15:
        raise NotPlain(UNCLEAR)
    return ~product, notes


# ---------- soft edge ----------

def matte(rgb, product, grown=1.0):
    """Turn a hard mask into a soft one, and take the backdrop's colour out of the edge pixels.

    Near the edge each pixel is a blend of product and backdrop. Looking at the closest pure product pixel and
    the closest pure backdrop pixel tells how much of each it holds. grown: how much the mask was enlarged."""
    h, w = product.shape
    ys, xs = np.nonzero(product)
    m = 16                                              # only the part around the product needs work
    y0, y1, x0, x1 = max(0, ys.min() - m), min(h, ys.max() + m + 1), max(0, xs.min() - m), min(w, xs.max() + m + 1)
    part, inside = rgb[y0:y1, x0:x1].astype(np.float32), product[y0:y1, x0:x1]
    reach = max(2, int(np.ceil(2 * grown)))
    depth_in = ndimage.distance_transform_edt(np.pad(inside, 1, mode="edge"))[1:-1, 1:-1]
    depth_out = ndimage.distance_transform_edt(~inside)
    sure_in, sure_out = depth_in > reach, depth_out > reach
    band = ~sure_in & ~sure_out
    simple = np.clip(ndimage.gaussian_filter(inside.astype(np.float32), 0.8), 0, 1)
    alpha = np.where(sure_in, 1.0, np.where(sure_out, 0.0, simple)).astype(np.float32)
    colour = part.copy()
    if sure_in.any() and sure_out.any():
        # Averages of pure pixels only, so one noisy neighbour cannot decide.
        def pure(where):
            weight = ndimage.gaussian_filter(where.astype(np.float32), 1.2)
            total = ndimage.gaussian_filter(part * where[..., None], (1.2, 1.2, 0))
            return total / np.maximum(weight, 1e-4)[..., None]

        far, (iy, ix) = ndimage.distance_transform_edt(~sure_in, return_indices=True)
        front = pure(sure_in)[iy, ix]
        iy, ix = ndimage.distance_transform_edt(~sure_out, return_distances=False, return_indices=True)
        behind = pure(sure_out)[iy, ix]
        line = front - behind
        length = (line ** 2).sum(-1)
        blend = ((part - behind) * line).sum(-1) / np.maximum(length, 1)
        # Thin straps have no pure middle, and look-alike colours give no answer: keep the simple edge there.
        usable = band & (far <= reach * 2 + 1.5) & (length > 24 ** 2)
        alpha[usable] = np.clip((blend[usable] - 0.06) / 0.88, 0, 1)
        # A dark outline or bright rim on the product is not a blend of the two: inside the mask it stays solid.
        stray = np.linalg.norm(part - behind - np.clip(blend, 0, 1)[..., None] * line, axis=-1)
        apart = np.linalg.norm(part - behind, axis=-1)
        alpha[band & (depth_in > 1) & (stray > 45) & (apart > 70)] = 1
        # Remove the backdrop's share from the colour: seen = a * product + (1 - a) * backdrop.
        a = alpha[..., None]
        clean = (part - (1 - a) * behind) / np.maximum(a, 0.25)
        trust = np.clip((a - 0.25) / 0.5, 0, 1)
        clean = clean * trust + front * (1 - trust)
        clean = np.where((far <= reach * 2 + 1.5)[..., None], clean, part)
        colour = np.where((band & (alpha < 0.999))[..., None], np.clip(clean, 0, 255), part)
        # Fully clear pixels carry the product's colour too, so later resizing never shows a light line.
        colour = np.where((alpha <= 0.001)[..., None] & (far < 12)[..., None], front, colour)
    out = np.zeros((h, w, 4), dtype=np.uint8)
    out[y0:y1, x0:x1, :3] = np.round(colour)
    out[y0:y1, x0:x1, 3] = np.round(alpha * 255)
    return out


# ---------- the optional stronger helpers ----------

def by_grabcut(rgb, cv2):
    """OpenCV's GrabCut, started from a frame just inside the picture. Returns the product mask."""
    h, w = rgb.shape[:2]
    mask = np.full((h, w), cv2.GC_PR_FGD, dtype=np.uint8)
    rim = max(3, round(min(h, w) * 0.03))
    mask[:rim], mask[-rim:], mask[:, :rim], mask[:, -rim:] = (cv2.GC_BGD,) * 4
    cv2.grabCut(rgb[..., ::-1].copy(), mask, None, np.zeros((1, 65)), np.zeros((1, 65)), 6, cv2.GC_INIT_WITH_MASK)
    product = ndimage.binary_opening((mask == cv2.GC_FGD) | (mask == cv2.GC_PR_FGD), iterations=2)
    names, count = ndimage.label(product)
    if not count:
        raise NotPlain(BUSY)
    sizes = ndimage.sum_labels(product, names, np.arange(1, count + 1))
    main = names == 1 + int(np.argmax(sizes))
    # One solid thing should be left. Scattered pieces mean the guess failed.
    if sizes.max() < 0.8 * sizes.sum() or not 0.03 < main.mean() < 0.8:
        raise NotPlain(BUSY)
    return ndimage.binary_fill_holes(main)


def by_rembg(image):
    """Use rembg only when it and its model file are already on this computer."""
    home = os.environ.get("U2NET_HOME", os.path.join(os.path.expanduser("~"), ".u2net"))
    if importlib.util.find_spec("rembg") is None or not os.path.isfile(os.path.join(home, "u2net.onnx")):
        raise NotPlain("rembg or its model is not on this computer (nothing is downloaded), left unchanged")
    from rembg import new_session, remove
    return np.array(remove(image, session=new_session("u2net")).convert("RGBA"))


def load_cv2():
    try:
        import cv2
        return cv2
    except ImportError:
        return None


# ---------- putting it together ----------

def finish(rgba, bg, shadow, pad):
    """Trim to the product, add room around it, then the optional shadow and backdrop colour."""
    ys, xs = np.nonzero(rgba[..., 3] > 8)
    rgba = rgba[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    h, w = rgba.shape[:2]
    size = max(h, w)
    room = round(size * max(0, pad))
    blur, drop = size * 0.022, round(size * 0.022)
    below = max(room, round(drop + blur * 2.6)) if shadow else room       # never cut the shadow off
    side = max(room, round(blur * 2.6)) if shadow else room
    out = np.zeros((h + room + below, w + side * 2, 4), dtype=np.float32)
    body = out.copy()
    body[room:room + h, side:side + w] = rgba
    top_alpha = body[..., 3:] / 255
    if shadow:
        cast = np.roll(body[..., 3], drop, axis=0)
        cast[:drop] = 0
        cast = ndimage.gaussian_filter(cast, blur)[..., None] / 255 * 0.34
        full = top_alpha + cast * (1 - top_alpha)
        dark = np.array([20, 24, 40], dtype=np.float32)
        mixed = (body[..., :3] * top_alpha + dark * cast * (1 - top_alpha)) / np.maximum(full, 1e-4)
        out[..., :3] = np.where(top_alpha > 0, mixed, dark)
        out[..., 3:] = full * 255
    else:
        out = body
    picture = Image.fromarray(np.round(np.clip(out, 0, 255)).astype(np.uint8), "RGBA")
    if bg != "transparent":
        flat = Image.new("RGBA", picture.size, PAPER if bg == "paper" else bg)
        flat.alpha_composite(picture)
        picture = flat
    return picture


def process(image, mode="auto", bg="transparent", shadow=False, pad=0.08, holes="auto"):
    """Like cutout(), but returns (picture, how it was done) and raises NotPlain if the photo is not suitable."""
    image = ImageOps.exif_transpose(image)
    if max(image.size) > LONGEST:
        image = image.copy()
        image.thumbnail((LONGEST, LONGEST), Image.LANCZOS)
    if min(image.size) < 24:
        raise NotPlain("picture is too small, left unchanged")
    if image.mode in ("RGBA", "LA", "PA") or "transparency" in image.info:
        ready = np.array(image.convert("RGBA"))
        if (ready[..., 3] < 128).mean() > 0.02 and (ready[..., 3] > 128).any():
            return finish(ready, bg, shadow, pad), "already cut out, only trimmed"
    rgb = np.array(image.convert("RGB"))
    if mode == "rembg":
        ready = by_rembg(image.convert("RGB"))
        if not (ready[..., 3] > 128).any():
            raise NotPlain(UNCLEAR)
        return finish(ready, bg, shadow, pad), "rembg"

    # The mask is found on a small copy, the soft edge on the full picture.
    small = image.convert("RGB")
    small.thumbnail((900, 900), Image.LANCZOS)
    small = np.array(small)
    cv2 = load_cv2() if mode in ("auto", "grabcut") else None
    notes = []
    how = "plain backdrop"
    try:
        if mode == "grabcut" and cv2 is not None:
            product, how = by_grabcut(small, cv2), "GrabCut, check the edges"
        else:
            back, notes = background_mask(small, holes)
            product = ~back
    except NotPlain:
        if mode != "auto" or cv2 is None:
            raise
        product, how = by_grabcut(small, cv2), "GrabCut on a busy background, check the edges"
    grown = rgb.shape[1] / product.shape[1]
    if product.shape != rgb.shape[:2]:
        big = Image.fromarray((product * 255).astype(np.uint8)).resize((rgb.shape[1], rgb.shape[0]), Image.BICUBIC)
        product = np.array(big) > 127
    if ndimage.binary_dilation(product)[[0, -1]].any() or product[:, [0, -1]].any():
        notes.append("the product touches the edge of the photo, so it is cut off there")
    return finish(matte(rgb, product, grown), bg, shadow, pad), "; ".join([how] + notes)


def cutout(image, mode="auto", bg="transparent", shadow=False, pad=0.08, holes="auto"):
    """PIL picture in, RGBA PIL picture out. A photo that is too busy comes back whole and solid."""
    try:
        return process(image, mode, bg, shadow, pad, holes)[0]
    except NotPlain:
        return ImageOps.exif_transpose(image).convert("RGBA")


def main():
    p = argparse.ArgumentParser(
        description="Cut products out of photos that have a plain background. No AI model and no download. "
                    "It works on plain walls, paper and studio backdrops, with soft gradients and shadows. For a busy "
                    "background it says so and leaves the photo alone. White products on white, glass and fine hair "
                    "do not come out well.")
    p.add_argument("photos", nargs="+", metavar="IN", help="photos, or patterns such as photos/*.jpg")
    p.add_argument("--out", required=True, metavar="DIR", help="folder for the PNG files")
    p.add_argument("--mode", choices=["auto", "plain", "grabcut", "rembg"], default="auto",
                   help="auto: the plain method, and GrabCut for busy photos if OpenCV is already installed. "
                        "grabcut: always GrabCut (plain if OpenCV is missing). rembg: only if already installed with its model")
    p.add_argument("--bg", default="transparent", help='transparent, paper (%s) or a colour like "#FFFFFF"' % PAPER)
    p.add_argument("--shadow", action="store_true", help="add a soft shadow under the product")
    p.add_argument("--pad", type=float, default=0.08, help="room around the product, as a part of its size (0.08 = 8%%)")
    p.add_argument("--holes", choices=["auto", "cut", "keep"], default="auto",
                   help="backdrop seen through the product (a handle). auto: opened on coloured, grey and dark backdrops, "
                        "kept on white ones because it may be a white label")
    a = p.parse_args()
    if a.bg not in ("transparent", "paper"):
        code = a.bg.lstrip("#")
        if len(code) != 6 or any(c not in "0123456789abcdefABCDEF" for c in code):
            p.error('--bg must be transparent, paper or a colour like "#F4F1EA"')
        a.bg = "#" + code
    if not 0 <= a.pad <= 2:
        p.error("--pad must be between 0 and 2")
    os.makedirs(a.out, exist_ok=True)

    photos = []
    for item in a.photos:                                # Windows does not expand *.jpg by itself
        photos += sorted(glob.glob(item)) if not os.path.exists(item) and glob.has_magic(item) else [item]
    done, used = 0, set()
    for path in photos:
        try:
            with Image.open(path) as image:
                picture, how = process(image, a.mode, a.bg, a.shadow, a.pad, a.holes)
        except NotPlain as why:
            print(f"{path}: {why}")
            continue
        except OSError as why:
            print(f"{path}: cannot be opened as a picture ({why})")
            continue
        name = base = os.path.splitext(os.path.basename(path))[0]
        n = 2
        while name.lower() in used:                      # two folders may both hold a photo called 1.jpg
            name, n = f"{base}-{n}", n + 1
        used.add(name.lower())
        out = os.path.join(a.out, name + ".png")
        if os.path.exists(out) and os.path.samefile(out, path):
            out = os.path.join(a.out, name + "-cut.png")
        picture.save(out)
        done += 1
        print(f"{path}: saved {out} ({picture.width}x{picture.height}, {how})")
    print(f"{done} of {len(photos)} cut out.")
    sys.exit(0 if done or not photos else 1)


if __name__ == "__main__":
    main()
