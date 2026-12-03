"""Pixel check of the banner frame corners in a terminal screenshot: walk out from each gold corner along the
line's row and column, and report any run of background pixels (a gap) before the silver line starts."""

import sys
from PIL import Image

im = Image.open(sys.argv[1]).convert("RGB")
W, H = im.size
bg = im.getpixel((2, 2))


def is_bg(p):
    return sum(abs(a - b) for a, b in zip(p, bg)) < 40


def is_gold(p):
    return p[0] > 150 and p[1] > 110 and p[2] < 130 and p[0] - p[2] > 60


gold = [(x, y) for y in range(H) for x in range(W) if is_gold(im.getpixel((x, y)))]
xs, ys = [p[0] for p in gold], [p[1] for p in gold]
# corner clusters: gold pixels near each extreme
corners = {
    "top-left": (min(xs), min(ys)),
    "top-right": (max(xs), min(ys)),
    "bottom-left": (min(xs), max(ys)),
    "bottom-right": (max(xs), max(ys)),
}
ok = True
for name, (cx, cy) in corners.items():
    pts = [p for p in gold if abs(p[0] - cx) < 30 and abs(p[1] - cy) < 30]
    gx0, gx1, gy0, gy1 = min(p[0] for p in pts), max(p[0] for p in pts), min(p[1] for p in pts), max(p[1] for p in pts)
    row = max(set(p[1] for p in pts), key=lambda y: sum(1 for p in pts if p[1] == y))  # the arm's thickest row
    col = max(set(p[0] for p in pts), key=lambda x: sum(1 for p in pts if p[0] == x))
    step = 1 if "left" in name else -1
    x = gx1 + 1 if step == 1 else gx0 - 1
    hgap = 0
    while 0 <= x < W and is_bg(im.getpixel((x, row))) and hgap < 40:
        hgap += 1
        x += step
    vstep = 1 if "top" in name else -1
    y = gy1 + 1 if vstep == 1 else gy0 - 1
    vgap = 0
    while 0 <= y < H and is_bg(im.getpixel((col, y))) and vgap < 40:
        vgap += 1
        y += vstep
    print(f"{name}: gold box x{gx0}-{gx1} y{gy0}-{gy1}; gap to horizontal line {hgap}px, to vertical line {vgap}px")
    ok &= hgap == 0 and vgap == 0
    im.crop((max(0, gx0 - 30), max(0, gy0 - 30), min(W, gx1 + 30), min(H, gy1 + 30))).resize(
        (240, 240), Image.NEAREST
    ).save(sys.argv[1].replace(".png", f"-{name}.png"))
print("JOINED" if ok else "GAP FOUND")
