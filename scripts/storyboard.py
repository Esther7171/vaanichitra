"""Join one still per scene into a single numbered storyboard image.

Part of the vaanichitra skill. Used to show the user every scene
before any slow render starts.

Usage:
  python storyboard.py --out storyboard.png scene01.png scene02.png scene03.png
  python storyboard.py --out storyboard.png --columns 4 stills/*.png

Needs: pip install pillow.
"""
import argparse
import glob
import sys

from PIL import Image, ImageDraw, ImageFont

GAP = 24
BACK = (18, 18, 22)
BADGE = (255, 196, 0)


def badge_font(size):
    # Windows, macOS, then the usual Linux fonts. Pillow searches each system's font folders by file name.
    for name in ("segoeuib.ttf", "arialbd.ttf", "Arial Bold.ttf", "DejaVuSans-Bold.ttf",
                 "LiberationSans-Bold.ttf", "NotoSans-Bold.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            pass
    return ImageFont.load_default(size)


def build(stills, out, columns=0, cell_height=0):
    """Write a grid of the stills to `out`, each with its scene number in the corner."""
    if not stills:
        sys.exit("No scene images were given.")
    pics = [Image.open(p).convert("RGB") for p in stills]
    tall = pics[0].height > pics[0].width
    columns = columns or (min(len(pics), 4) if tall else min(len(pics), 3))
    cell_height = cell_height or (640 if tall else 360)
    cells = [p.resize((max(2, round(p.width * cell_height / p.height)), cell_height), Image.LANCZOS) for p in pics]
    cell_width = max(c.width for c in cells)
    rows = -(-len(cells) // columns)
    sheet = Image.new("RGB", (GAP + columns * (cell_width + GAP), GAP + rows * (cell_height + GAP)), BACK)
    draw = ImageDraw.Draw(sheet)
    font = badge_font(30)
    for i, cell in enumerate(cells):
        x = GAP + (i % columns) * (cell_width + GAP) + (cell_width - cell.width) // 2
        y = GAP + (i // columns) * (cell_height + GAP)
        sheet.paste(cell, (x, y))
        label = str(i + 1)
        box = draw.textbbox((0, 0), label, font=font)
        bw, bh = box[2] - box[0] + 24, box[3] - box[1] + 20
        draw.rectangle([x, y, x + bw, y + bh], fill=BADGE)
        draw.text((x + 12 - box[0], y + 10 - box[1]), label, font=font, fill=(0, 0, 0))
    sheet.save(out)
    return out


def main():
    p = argparse.ArgumentParser(description="Make a numbered storyboard from scene stills.")
    p.add_argument("stills", nargs="+", help="scene images in order (wildcards allowed)")
    p.add_argument("--out", default="storyboard.png")
    p.add_argument("--columns", type=int, default=0)
    a = p.parse_args()
    files = []
    for item in a.stills:
        files.extend(sorted(glob.glob(item)) or [item])
    build(files, a.out, a.columns)
    print(f"saved {a.out} ({len(files)} scenes)")


if __name__ == "__main__":
    main()
