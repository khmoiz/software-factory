---
name: ratatui-tui-expert
description: Use when building ratatui TUIs. Routes dev, UX or both.
---

# ratatui-tui-expert

Pick a mode first. Load only that mode's files. Depth lives in `references/`.

## Pick the mode

| Mode | Use when | Output |
|---|---|---|
| **DEV** | Implement, fix or maintain a ratatui app in code. | Code change, tests, dev review |
| **UX** | Design round, mock, critique of a screen. No code change. | Frozen snapshot, 2 variants, PNGs, owner pick, critique |
| **BOTH** | Design first, then build the picked mock. | UX round, then a handoff spec, then a DEV build card |

If the request is unclear, ask one question: "Is this a design round, a build, or both?"

## Mode DEV: load these

- `references/architecture.md`: state, event loop, redraw, resize, panic hook, logging
- `references/widgets.md`: built-in widget API sketches and pitfalls
- `references/testing.md`: TestBackend asserts, insta snapshots, PNG evidence
- `references/checklist.md`: section **Dev review** only

Core dev rules:
1. Use built-in widgets first (Chart, BarChart, Sparkline, Gauge, LineGauge, Canvas, Table, Scrollbar, Tabs, Block). Add a crate only when needed. https://ratatui.rs/showcase/widgets/
2. Never use `tui-rs`. Archived since 2023-08. https://github.com/fdehau/tui-rs
3. Draw only from state. Widgets are rebuilt each frame. https://ratatui.rs/concepts/rendering/under-the-hood/
4. Never print to the screen while the TUI runs. Log to a file. https://ratatui.rs/recipes/apps/log-with-tracing/
5. Install a panic hook that restores the terminal first. https://ratatui.rs/recipes/apps/panic-hooks/
6. Layouts use `Constraint` and `Flex`. Test at 80x24 and 240x60.
7. Pin ratatui and crossterm versions as the project does (ratatui 0.30.x, crossterm 0.29.x).
8. Narrow widths: never cut a number. Give each number column its content width and drop WHOLE columns by a stated priority (state columns such as Health outlive provider and count columns; the key column never drops). Text may cut with `…` only while values stay distinct, and a threshold or line whose numbers carry its meaning is shown whole, wrapped or dropped, never `green…`. Put the rule in ONE shared helper (column kind Number/Text, min width, drop priority) used by every table, not per-page copies or a render-time compare against a wide screen. Test it with `references/testing.md` section 6.

## Mode UX: load these

- `references/ux.md`: hierarchy, colour and NO_COLOR, glyph safety, sizes, keys, clig.dev
- `references/patterns.md`: real-app layouts (dashboards, graphs, pipelines, detail panes, popups, help, status line, animation)
- `references/design-round.md`: the round recipe (frozen snapshot, 2 variants, PNGs, vision pass, owner pick)
- `references/checklist.md`: section **UX review** only

Core UX rules:
1. Colour is never the only signal. Every state has a symbol or word. https://no-color.org/
2. One focal point per screen. Show the most important state first.
3. Each design round changes one named choice. Two variants, side by side.
4. Judge every mock at 80x24, 130x40 and 200x50 before the owner sees it.
5. For per-card series (tries, tokens, pass@1), the owner's pick is one bar per card in its state colour WITH axis labels (y ticks, x "oldest -> now"). Line charts imply a trend between discrete cards and hide single outliers.
6. Before UI sign-off, run your own vision pass on the newest after-PNGs (widest and 80x24) against the card's item list AND the chart data-correctness section of `references/checklist.md`; post what fails as one numbered REQUIRED comment on the build card, so the requirement gate holds the card until a packet revision absorbs it. Before filing a vision finding about bar shapes or cell fill, re-ask on a `region` crop of that chart: a full-screen pass can invent defects (a "floating" bar that the crop shows filled from the baseline), and a false REQUIRED costs a whole build round.

## Mode BOTH: load these

1. Run the **UX** list above, then stop at the owner pick.
2. Read `references/handoff.md` and write the handoff spec from the picked mock.
3. Run the **DEV** list above to build from the spec.
4. Run both review sections of `references/checklist.md` before the card closes.

## Sources

- https://ratatui.rs/ , https://ratatui.rs/showcase/apps/ , https://ratatui.rs/showcase/widgets/ , https://ratatui.rs/showcase/third-party-widgets/
- https://ratatui.rs/examples/widgets/{chart,barchart,canvas,gauge,sparkline}/
- https://ratatui.rs/concepts/ and https://ratatui.rs/recipes/ (pages named in each reference)
- https://clig.dev/ , https://no-color.org/
- Full list with dates: `../tui-research.md`
- Fable review (compile result, weak round 1 options, round 2 directions): `../review-fable.md`. Compiled sketches: `../sketch-check/src/`. Images: `../shots/`.
