#!/usr/bin/env python3
"""Visual QA for terminal UIs: screenshot every page of a base and a head binary at several sizes,
render each terminal cell to a PNG, and diff them cell by cell.

    visual_qa.py --head target/release/loopview --base /path/to/base/loopview --out DIR \
        [--args "--demo"] [--sizes 80x24,120x34,130x40] [--pages 1234567890] [--env K=V ...] [--mask-rows 0]

Writes DIR/{base,head}/<WxH>/<page>.png, DIR/diff/<WxH>/<page>.png (head with changed cells boxed red,
edge-touching text boxed amber) and DIR/SUMMARY.md. A reviewer reads SUMMARY.md, then looks at each
listed PNG with vision (zoom with a crop) like a human close up: alignment, cut text, overlap, colour.
Cells are drawn on an exact grid, so a 1-cell shift is a real shift, not anti-aliasing noise.
"""

import argparse
import os
import re
import shlex
import subprocess
import time
from PIL import Image, ImageDraw, ImageFont

FONT = "/System/Library/Fonts/Menlo.ttc"
SCALE = 2  # 2x so vision can read small glyphs
BASE16 = [
    (0, 0, 0),
    (205, 49, 49),
    (13, 188, 121),
    (229, 229, 16),
    (36, 114, 200),
    (188, 63, 188),
    (17, 168, 205),
    (229, 229, 229),
    (102, 102, 102),
    (241, 76, 76),
    (35, 209, 139),
    (245, 245, 67),
    (59, 142, 234),
    (214, 112, 214),
    (41, 184, 219),
    (255, 255, 255),
]
FG, BG = (220, 220, 220), (17, 19, 21)
SGR = re.compile(r"\x1b\[([0-9;]*)m")


def c256(n):
    if n < 16:
        return BASE16[n]
    if n < 232:
        n -= 16
        return tuple(0 if v == 0 else 55 + v * 40 for v in (n // 36, n // 6 % 6, n % 6))
    v = 8 + (n - 232) * 10
    return (v, v, v)


def parse(line):
    """ANSI line -> list of (char, fg, bg, bold)."""
    cells, fg, bg, bold, pos = [], FG, BG, False, 0
    for m in SGR.finditer(line + "\x1b[m"):
        for ch in line[pos : m.start()]:
            cells.append((ch, fg, bg, bold))
        pos = m.end()
        p = [int(x) if x else 0 for x in m.group(1).split(";")] or [0]
        i = 0
        while i < len(p):
            v = p[i]
            if v == 0:
                fg, bg, bold = FG, BG, False
            elif v == 1:
                bold = True
            elif v == 22:
                bold = False
            elif 30 <= v <= 37:
                fg = BASE16[v - 30]
            elif 90 <= v <= 97:
                fg = BASE16[v - 82]
            elif 40 <= v <= 47:
                bg = BASE16[v - 40]
            elif 100 <= v <= 107:
                bg = BASE16[v - 92]
            elif v == 39:
                fg = FG
            elif v == 49:
                bg = BG
            elif v in (38, 48) and i + 1 < len(p):
                col = (
                    c256(p[i + 2])
                    if p[i + 1] == 5 and i + 2 < len(p)
                    else tuple(p[i + 2 : i + 5])
                    if p[i + 1] == 2 and i + 4 < len(p)
                    else None
                )
                i += 2 if p[i + 1] == 5 else 4
                if col and len(col) == 3:
                    fg, bg = (col, bg) if v == 38 else (fg, col)
            elif v == 7:
                fg, bg = bg, fg
            i += 1
    return cells


def capture(binary, args, env, w, h, pages):
    s = f"vqa{os.getpid()}"
    cmd = " ".join([*(f"{k}={shlex.quote(v)}" for k, v in env), shlex.quote(binary), args])
    subprocess.run(["tmux", "new-session", "-d", "-s", s, "-x", str(w), "-y", str(h), f"env {cmd}"], check=True)
    out = {}
    try:
        time.sleep(2.5)
        for p in pages:
            subprocess.run(["tmux", "send-keys", "-t", s, p], check=True)
            time.sleep(0.7)
            raw = subprocess.run(
                ["tmux", "capture-pane", "-p", "-e", "-t", s], capture_output=True, text=True, check=True
            ).stdout
            out[p] = [parse(line) for line in raw.split("\n")[:h]]
    finally:
        subprocess.run(["tmux", "kill-session", "-t", s], capture_output=True)
    return out


def grid(rows, w, h):
    g = [[(" ", FG, BG, False)] * w for _ in range(h)]
    for y, r in enumerate(rows[:h]):
        for x, c in enumerate(r[:w]):
            g[y][x] = c
    return g


def render(g, path, boxes=()):
    font = ImageFont.truetype(FONT, 13 * SCALE)
    bold = ImageFont.truetype(FONT, 13 * SCALE, index=1)
    cw, ch = (
        font.getbbox("M")[2],
        sum(font.getmetrics()),
    )  # ascent+descent: box-drawing glyphs fill the cell, no false gaps
    img = Image.new("RGB", (cw * len(g[0]), ch * len(g)), BG)
    d = ImageDraw.Draw(img)
    for y, row in enumerate(g):
        for x, (c, fg, bg, b) in enumerate(row):
            if bg != BG:
                d.rectangle([x * cw, y * ch, (x + 1) * cw - 1, (y + 1) * ch - 1], fill=bg)
            if c.strip():
                d.text((x * cw, y * ch), c, fill=fg, font=bold if b else font)
    for x0, y0, x1, y1, col in boxes:
        d.rectangle([x0 * cw, y0 * ch, (x1 + 1) * cw - 1, (y1 + 1) * ch - 1], outline=col, width=2)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    img.save(path)


def edge_touch(g):
    """Rows whose text runs into the last column: a likely cut."""
    return [
        y
        for y, row in enumerate(g)
        if row[-1][0].strip() and not "\u2500" <= row[-1][0] <= "\u257f" and row[-2][0].strip()
    ]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--head", required=True)
    ap.add_argument("--base")
    ap.add_argument("--out", required=True)
    ap.add_argument("--args", default="--demo")
    ap.add_argument("--sizes", default="80x24,120x34,130x40")
    ap.add_argument(
        "--pages", default="1234567890", help="one key per character, or comma-separated tmux key names (S,Enter,Down)"
    )
    ap.add_argument("--env", action="append", default=[])
    ap.add_argument("--mask-rows", default="0", help="rows to ignore in the diff, e.g. a clock line")
    a = ap.parse_args()
    a.pages = a.pages.split(",") if "," in a.pages else list(a.pages)
    env = [tuple(e.split("=", 1)) for e in a.env]
    mask = {int(r) for r in a.mask_rows.split(",") if r}
    lines = ["# Visual QA", "", f"head `{a.head}`" + (f", base `{a.base}`" if a.base else ""), ""]
    for size in a.sizes.split(","):
        w, h = map(int, size.split("x"))
        head = capture(a.head, a.args, env, w, h, a.pages)
        base = capture(a.base, a.args, env, w, h, a.pages) if a.base else {}
        for p in a.pages:
            hg = grid(head[p], w, h)
            render(hg, f"{a.out}/head/{size}/{p}.png")
            boxes, notes = [], []
            for y in edge_touch(hg):
                boxes.append((w - 3, y, w - 1, y, (255, 176, 0)))
                notes.append(f"row {y} text touches the right edge")
            changed = 0
            if base:
                bg_ = grid(base[p], w, h)
                render(bg_, f"{a.out}/base/{size}/{p}.png")
                for y in range(h):
                    if y in mask:
                        continue
                    xs = [x for x in range(w) if hg[y][x] != bg_[y][x]]
                    if xs:
                        changed += len(xs)
                        boxes.append((min(xs), y, max(xs), y, (255, 40, 40)))
            if boxes:
                render(hg, f"{a.out}/diff/{size}/{p}.png", boxes)
                lines.append(
                    f"- {size} page {p}: {changed} changed cells; {len(notes)} edge rows -> `diff/{size}/{p}.png`"
                    + (f" ({'; '.join(notes[:3])})" if notes else "")
                )
    if len(lines) == 4:
        lines.append("No changed cells and no edge-touching rows.")
    open(f"{a.out}/SUMMARY.md", "w").write("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
