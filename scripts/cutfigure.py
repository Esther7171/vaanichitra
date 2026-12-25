"""Lift a figure out of a painting or photo so it can move on its own in a film scene.

cutout.py handles products on a plain backdrop. This tool is for everything else: a person in a
painting, a bird against clouds, a statue in a street. Someone (or Claude) looks at the picture and
gives a rough outline; the tool makes a clean figure with a clear background, and a second picture
of the scene with the figure painted out, ready for the "fall" and "film" scenes of the reel engine.

Step 1, see the picture with a numbered grid (1000 units across, the same scale down):
    python scripts/cutfigure.py grid painting.jpg --out grid.png

Step 2, read points round the figure off the grid and cut:
    python scripts/cutfigure.py cut painting.jpg --outline "330,690 335,620 350,570 ..." \
        --figure figure.png --background empty.jpg

Options for cut:
    --erase "x,y x,y ..."   another outline to paint out of the background (a second figure). Repeatable.
    --trim                  inside the outline, also drop plain, colourless backdrop (grey sky, white wall)
                            that the rough outline caught. Good when the figure is more colourful than
                            what is behind it.
    --keep "x0,y0,x1,y1"    a box where --trim must not remove anything (pale things such as white
                            feathers or a white shirt). Repeatable.
    --size 1800             width the picture is worked at.
"""
import argparse
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFilter
from scipy import ndimage


def points(text):
    """ "10,20 30,40" to [(10, 20), (30, 40)] """
    try:
        found = [tuple(float(n) for n in pair.split(",")) for pair in text.replace(";", " ").split()]
    except ValueError:
        sys.exit(f"Could not read these points: {text[:60]}... Write them as \"x,y x,y x,y\".")
    if len(found) < 3 or any(len(p) != 2 for p in found):
        sys.exit("An outline needs at least three points, each written as x,y.")
    return found


def grid(a):
    img = Image.open(a.image).convert("RGB")
    img = img.resize((1000, round(img.height * 1000 / img.width)), Image.LANCZOS)
    draw = ImageDraw.Draw(img)
    for x in range(0, 1000, 50):
        draw.line([(x, 0), (x, img.height)], fill=(255, 255, 0) if x % 100 == 0 else (255, 255, 0, 90), width=1)
        if x % 100 == 0:
            draw.text((x + 3, 3), str(x), fill=(255, 255, 0))
    for y in range(0, img.height, 50):
        draw.line([(0, y), (1000, y)], fill=(255, 255, 0), width=1)
        if y % 100 == 0:
            draw.text((3, y + 3), str(y), fill=(255, 255, 0))
    img.save(a.out)
    print(f"saved {a.out} ({img.width} x {img.height} grid units). Read the outline points off it.")


def shape(size, outline, unit):
    mask = Image.new("L", size, 0)
    ImageDraw.Draw(mask).polygon([(x * unit, y * unit) for x, y in outline], fill=255)
    return np.array(mask) > 0


def cut(a):
    img = Image.open(a.image).convert("RGB")
    if img.width != a.size:
        img = img.resize((a.size, round(img.height * a.size / img.width)), Image.LANCZOS)
    unit = img.width / 1000
    pixels = np.array(img).astype(np.float32)
    outline = points(a.outline)
    inside = shape(img.size, outline, unit)

    solid = inside
    if a.trim:
        strongest = pixels.max(-1)
        colourful = (strongest - pixels.min(-1)) / np.maximum(strongest, 1) > 0.2
        body = colourful | (strongest < 95)                       # colourful or dark counts as figure
        body = ndimage.binary_opening(ndimage.binary_closing(body, iterations=5), iterations=3)
        yy, xx = np.mgrid[0:img.height, 0:img.width] / unit
        for box in a.keep or []:
            x0, y0, x1, y1 = (float(n) for n in box.split(","))
            body |= (xx >= x0) & (xx <= x1) & (yy >= y0) & (yy <= y1)
        body &= inside
        labels, count = ndimage.label(body)                        # throw away small stray islands
        if count:
            areas = ndimage.sum(body, labels, range(1, count + 1))
            body = np.isin(labels, [i + 1 for i, area in enumerate(areas) if area > 0.002 * inside.sum()])
        solid = ndimage.binary_fill_holes(body)
    if not solid.any():
        sys.exit("Nothing was left inside the outline. Try without --trim, or check the points.")

    alpha = Image.fromarray((solid * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(max(1.0, unit * 1.4)))
    figure = img.convert("RGBA")
    figure.putalpha(alpha)
    box = alpha.point(lambda v: 255 if v > 8 else 0).getbbox()
    figure.crop(box).save(a.figure)
    print(f"saved {a.figure} ({box[2] - box[0]} x {box[3] - box[1]})")

    if a.background:
        # Paint the figure out: fill the hole from the colours round it, near ones first, then soften.
        hole = inside.copy()
        for extra in a.erase or []:
            hole |= shape(img.size, points(extra), unit)
        hole = ndimage.binary_dilation(hole, iterations=round(26 * unit))
        known = (~hole).astype(np.float32)
        filled = pixels.copy()
        for reach in (11, 28, 60, 120, 260):
            sigma = reach * unit
            weight = ndimage.gaussian_filter(known, sigma)
            guess = np.stack([ndimage.gaussian_filter(filled[..., c] * known, sigma) for c in range(3)], -1)
            guess /= np.maximum(weight, 1e-4)[..., None]
            ready = hole & (known == 0) & (weight > 0.02)
            filled[ready] = guess[ready]
            known = np.where(ready, 1.0, known).astype(np.float32)
        still = hole & (known == 0)
        if still.any():
            filled[still] = filled[~hole].mean(0)
        soft = ndimage.gaussian_filter(hole.astype(np.float32), 8 * unit)[..., None]
        blurred = np.stack([ndimage.gaussian_filter(filled[..., c], 5 * unit) for c in range(3)], -1)
        result = filled * (1 - soft) + blurred * soft
        Image.fromarray(np.clip(result, 0, 255).astype(np.uint8)).save(a.background, quality=90)
        print(f"saved {a.background} (the scene with the figure painted out)")


def main():
    p = argparse.ArgumentParser(description="Lift a figure out of a picture from a rough outline.")
    sub = p.add_subparsers(dest="job", required=True)
    g = sub.add_parser("grid", help="save the picture with a numbered grid to read points from")
    g.add_argument("image")
    g.add_argument("--out", default="grid.png")
    c = sub.add_parser("cut", help="cut the figure out and paint it out of the background")
    c.add_argument("image")
    c.add_argument("--outline", required=True, help='points round the figure, "x,y x,y ...", in grid units')
    c.add_argument("--figure", default="figure.png")
    c.add_argument("--background", help="also save the picture with the figure painted out")
    c.add_argument("--erase", action="append", help="another outline to paint out of the background")
    c.add_argument("--trim", action="store_true", help="drop plain colourless backdrop caught inside the outline")
    c.add_argument("--keep", action="append", help='"x0,y0,x1,y1" box that --trim leaves alone')
    c.add_argument("--size", type=int, default=1800)
    a = p.parse_args()
    grid(a) if a.job == "grid" else cut(a)


if __name__ == "__main__":
    main()
