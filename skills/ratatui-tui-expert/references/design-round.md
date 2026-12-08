# Design round recipe (UX mode)

Source of the method: the loopview round 1 design (`runs/loop/t_8e902dea/round1.md`), which used this shape. Steps are the method used there. [verified in round1.md]

## Steps

1. **Freeze the baseline.** Save the current screen as text (buffer dump) and PNG at 80x24, 130x40 and 200x50. Name it `baseline`. Do not edit it later.
2. **Name the choice.** One sentence that says what differs. Example from round 1: "A: main visual is a band on top, table below. B: main visual is a column on the left, table on the right."
3. **Build two variants.** Both use the same code for everything except the named choice. Put the variant switch in one enum (round 1: `enum Variant` in the mock).
4. **Render PNGs.** Each variant at 80x24, 130x40 and 200x50. Keep the coloured frame (ANSI) and the cell text (txt) next to each PNG.
5. **Side-by-side image.** Put A and B next to each other at 130x40. Label each side.
6. **Vision pass.** Look at every PNG. Check: focal point, overlap, cut-off text, empty space, glyph boxes, colour-only signals. Write findings per size.
7. **Owner pick.** Show the side-by-side image and the named choice. The owner picks A, B, or asks for a new round. Do not pick for them.
8. **Record.** Write `round<N>.md`: the choice, the images, the pick (or "no pick"), and the open items.

## Rules

- Never change the baseline. A new round starts from a new snapshot.
- One named choice per round. If you need two, make two rounds.
- Colour changes count as a choice. Name them.
- Images come before words. The owner decides from pictures.
- Test the NO_COLOR version of the picked variant before the handoff (ux.md).

## Output files

- `<round>/<variant>-<page>-<WxH>.png`
- `<round>/txt/<name>.txt` (cell text) and `<name>.ansi` (coloured)
- `<round>/side-by-side-130x40.png`
- `<round>/round<N>.md`
