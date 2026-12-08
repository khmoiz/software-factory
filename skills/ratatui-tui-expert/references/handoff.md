# Handoff spec: picked mock to build card (BOTH mode)

Use after the owner picks a variant. The spec is the input to the DEV build. It is written once and does not change during the build without a new owner note.

## Required fields

1. **Picked variant.** Name, round number, and the mock files (PNG and txt).
2. **Named choice.** One sentence, copied from the round.
3. **Pages in scope.** List each page and its sizes (80x24, 130x40, 200x50).
4. **Layout spec.** For each page: top-level split (vertical or horizontal), constraints (Length, Fill, Min, Percentage), and Flex mode. Give the constraint list in code form.
5. **Widgets per region.** Name the ratatui widget for each region (Chart, Sparkline, Gauge, Table, Canvas, Paragraph, Block). Name the third-party crate only if the built-in cannot do it, with version and licence (see `widgets.md`).
6. **Data.** For each widget: the source field, the update rate, the bounds or scale, and the stale rule.
7. **Keys.** Key list for the page, the help text, and the focus order.
8. **Colour and signals.** Each state with its colour, symbol and word. The NO_COLOR result.
9. **Sizes and fallbacks.** What shows at 80x24 (what is hidden), and the minimum size message.
10. **Out of scope.** What the round did not change.
11. **Tests required.** Buffer or snapshot tests at 80x24 and 200x50, empty and error states, NO_COLOR.
12. **Acceptance.** The owner-visible result, in one line, that the dev review checks against the PNG.

## Build card template

```
Title: <page or feature> per <round>/<variant>
Spec: <path to this file>
Mock: <PNG paths at 80x24, 130x40, 200x50>
Done when: DEV checklist passes; UX review checklist passes on the rendered PNGs; owner accepts the new PNGs.
```

## Rules

- Do not invent layout that is not in the picked mock. Ask the owner.
- If the build cannot match the mock at 80x24, say so in the card and propose the smallest change. Do not change the mock silently.
- After the build, render new PNGs at the same three sizes and compare them with the picked mock.
