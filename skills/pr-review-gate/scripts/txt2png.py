"""Render tmux text captures (*.txt) in a folder to PNGs beside them (Menlo 14, dark background).

Usage: python3 txt2png.py <dir>
Use it when a worker re-captured the screen text but not the images: a PNG older than the head commit shows the old screen.
"""

import glob
import os
import sys

from PIL import Image, ImageDraw, ImageFont

d = sys.argv[1]
font = ImageFont.truetype("/System/Library/Fonts/Menlo.ttc", 14)
for f in sorted(glob.glob(os.path.join(d, "*.txt"))):
    lines = open(f, encoding="utf-8").read().split("\n")
    cw = font.getbbox("M")[2]
    lh = 19
    w = max(len(line) for line in lines) * cw + 20
    h = len(lines) * lh + 20
    img = Image.new("RGB", (w, h), (18, 18, 20))
    dr = ImageDraw.Draw(img)
    for i, line in enumerate(lines):
        dr.text((10, 10 + i * lh), line, font=font, fill=(220, 220, 220))
    out = f[:-4] + ".png"
    img.save(out)
    print(os.path.basename(out), img.size)
