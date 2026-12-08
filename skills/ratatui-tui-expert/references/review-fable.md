---
type: review
status: proposed
task: t_5298120b
tags: [loopview, tui, ratatui, design, review]
relatedTo: [t_8e902dea]
---

# Fable review: TUI research pack for loopview design round 2

Reviewer: reviewer-fable, model `claude-fable-5-2`. Written 2026-11-19, 09:02 EST.
All paths are from the repository root. This card wrote only in `runs/loop/fable-tui-review/`.

## 1. Result

- The API names in the Haiku sketches are correct for ratatui 0.30.2. All 12 sketches compile.
- The pack was thin in 4 places. This review adds compiled sketches, text frames and 16 images for them.
- Round 1 changed the position of the items and the colours. It did not change what the page tells the owner. Section 4 names 10 weak options.
- Section 5 gives 5 round 2 directions. Each direction is one named choice with 2 sides.
- The Braille Canvas wire, which the research pack and the brief propose, is the wrong tool for the Flow wire. The rendered frame shows why (section 3).

## 2. Compile summary

Log: `runs/loop/fable-tui-review/sketch-check.log`. Crate: `runs/loop/fable-tui-review/sketch-check/` (ratatui `=0.30.2`, crossterm 0.29.0, cargo 1.100.0).

| Pass | Content | Result |
|---|---|---|
| 1 | `src/draft.rs`: the 12 sketches of the draft as written (10 from widgets.md, 1 from architecture.md, 1 from testing.md) | exit 101, 2 errors |
| 2 | The same sketch text, with owned inputs, plus `src/deep.rs` (the round 2 sketches) | exit 0 |
| Final | Bare `cargo build`, then the binary | build exit 0, 0 warnings, run exit 0 |

- The 2 errors of pass 1 were in the input types that I gave the test frame (`&[u64]`, `&mut TableState`). They were not in an API name. They show 2 real pitfalls, and `widgets.md` now has them.
- `deep::self_check()` has 13 asserts (colour depth, stacked bar width, bullet width and words, draw rule). The binary writes 12 text frames to `shots/sketch-*.txt`.
- Items of the draft that changed from "unverified" to "compiled": `TableState`, `ScrollbarState`, `Clear` popup, `ratatui::init` and `restore`, `ctx.print`, `Event::Resize`, `Event::FocusGained`.
- New API facts, compiled: `Rect::centered`, `Block::merge_borders(MergeStrategy::Exact)`, `Spacing::Overlap(1)`, `SparklineBar::style`, `BarGroup`, `Bar::text_value`, `LegendPosition`.

Not compiled: each third-party crate (tui-nodes, throbber-widgets-tui, tui-big-text, tui-popup and the others). They stay unverified for 0.30.2. No round 2 direction needs one.

## 3. What this review added

| Area of the brief | Added | Where |
|---|---|---|
| Real-app images | 10 app or widget rows from opened images: bottom, oxker, oha, trippy, kdash, gitui, bandwhich, television, ratatui demo2, 5 ratatui widget images | `skill-draft/references/patterns.md` section "Seen in screenshots", `shots/*.png` (16 files) |
| Pipeline view | 2 compiled versions of the Flow wire: a Braille Canvas and a box-drawing rail | `deep::flow_canvas`, `deep::flow_rail`, `shots/sketch-flow-*.txt` |
| Resize, focus, panic hook | Compiled event match and panic hook | `skill-draft/references/architecture.md`, `deep::needs_draw`, `deep::install_panic_hook` |
| Colour depth | A detection order and a fallback map, with asserts | `skill-draft/references/ux.md`, `deep::depth`, `deep::at_depth` |
| Glyphs | The glyphs that Menlo draws in the round 1 PNGs, and 1 glyph that fails | `skill-draft/references/ux.md` |
| Animation | A draw rule: no draw on an idle tick. A spinner with no crate | `skill-draft/references/patterns.md` item 15 |

The Canvas finding. `shots/sketch-flow-canvas-80x14.txt` shows the Braille wire half a cell above or below the step marks. The offset is different for each lane. One chip covers the next mark. A Braille line is also thinner and has less contrast than `━`. The rail (`shots/sketch-flow-rail-80x14.txt`) aligns at 80 and at 110 columns:

```text
│      queued        plan          executor      reviewer      done            │
│P2    ●━━━━━━━━━━━━━●━━━━━━━━━━━━━●━━━━━━━━━━━━━[▲ F3]────────○               │
│      1m            6m            41m ╰─ rework x2 ╯                          │
│P5    ●━━━━━━━━━━━━━●━━━━━━━━━━━━━[▶ GH-E2E]────○─────────────○               │
│      3m            7m            18m ╰─ ◇ advisor 3m ╯                       │
```

## 4. Weak options in round 1, and the stronger option

Evidence: `runs/loop/t_8e902dea/A-flow-130x40.png`, `B-health-130x40.png`, `mock/src/main.rs`.

| # | Round 1 item | Why it is weak | Stronger widget or pattern | Sketch |
|---|---|---|---|---|
| 1 | Flow wire: one text row per lane (`wire_rows`) | It shows only where a card is now. It does not show the time in each step, a rework loop or the advisor detour. The table already gives the position, so the wire adds nothing new. | A rail with 2 rows per lane. Row 2 has the time in each step, the rework loop and the advisor detour. | `flow_rail` |
| 2 | Lane chart: `BarChart` of open, held and done cards in the free rows (`lane_chart`) | It repeats the counts line. It is fill. | Remove it. Give the rows to the selected-card pane (item 8). A grouped `BarChart` works but uses 16 rows for 12 numbers. | `grouped_bars` (as the proof) |
| 3 | 5 `LineGauge` rows on Health (`gauges`) | A gauge shows a value, not its limit. "acked done 95%" is red, but its bar is almost full, so the bar tells the owner the opposite. | A bullet row: value bar, a tick at the limit, and the state word. | `bullet` |
| 4 | Fail causes and escalation ladder: 2 vertical `BarChart` boxes (`causes_chart`, `tiers_chart`) | 3 or 4 numbers use a box of about 12 rows. The labels are cut (`exec`, `orch`, `advi`), and so is one title. | One sorted list: full label, count, horizontal bar. One row for each cause. oha uses bar charts only for histograms (`shots/oha.png`). | `tokens_stacked` (same row form), draft `w4_barchart` |
| 5 | Tokens: one `Sparkline` in a box of about 14 rows (`tokens_spark`) | It has no axis, no scale and no limit. The owner cannot read a value from it. | Either a `Chart` with axes and a limit line, or 1-row sparklines where a bar over the limit is red. Add one stacked bar per model (in, out). | `health_chart`, `spark_rows`, `stacked` |
| 6 | Health has no time axis | Each widget is a snapshot. The owner cannot see if a metric gets better or worse. bottom and oxker put a trend first (`shots/bottom.png`, `shots/oxker.png`). | A `Chart` of the selected metric over the last 20 cards, with the limit as a second dataset and the current value in the border. | `health_chart` |
| 7 | Metric table and gauges show the same metrics in 2 places | The eye must join the left column and the right table. | One table. Each row: metric, value, state word, bullet bar, history sparkline. The trend chart shows the selected row. | `spark_rows`, `bullet` |
| 8 | Selected-card pane: 4 static text lines (`pane_lines`) | It repeats the table row. It has no events and no way to see more. | The pane shows the last events of the card. Enter opens a popup with the full path and its own key line (gitui, television). | `popup` |
| 9 | Cards table: lines built by hand (`table_lines`, `row_line`) | It has no real selection, no scroll and no scrollbar. It folds rows when the space is small. | `Table` with `TableState` and a `Scrollbar`. This is a build item, not a design choice. | `scroll_table` |
| 10 | Header: 5 text rows before the first widget, and `┄` in bold chips | 5 of 24 rows are status text at 80x24. `┄` in bold draws as an empty box in the PNG (`[┄ 2 held]`). | `Tabs` with counts (kdash). Panels that share a border save 1 column per joint. Replace `┄` with the word or `·`. | `merged_panels` |

Size notes for the round 2 mocks:
- At 200x50 the round 1 wire is very long (round1.md says so). The rail must have a maximum step width. Put the selected-card pane at the right of the rail when the width is above about 150 columns.
- At 80x24 the Health page cuts 3 of 5 gauges in A. One table with bullet rows (item 7) needs 1 row for each metric, so it fits.

Data that the round 2 mocks need, checked against `runs/loop/t_8e902dea/snapshot/`:
- `latest-live.json` has values for each card: `first_pass`, `tries`, `tokens_in`, `tokens_out`, `total_tokens`, `wall_minutes`, `fail_causes`, `escalations`. Trend charts over the last 20 cards are possible from this file.
- `jobhunter.json` has `minutes_in_stage` and `round` for each card. It has no time for a step that a card left. The rail can show the time in the current step and the round number now. The time in each earlier step needs a new field. Until then, the mock must use invented times and say so.

## 5. Round 2 design directions

The layout stays as the owner picked: A for Flow, B for Health. Each direction changes what the page encodes, not where the items are. Each one is a named choice with 2 sides, so one mock pair can test it.

| # | Name | Page | Side 1 (my recommendation) | Side 2 | Sketch |
|---|---|---|---|---|---|
| 1 | **Rail or line** | Flow | Rail: 2 rows per lane with the time in each step, the rework loop and the advisor detour. | Line: the round 1 wire with one row per lane. | `flow_rail` |
| 2 | **Trend or snapshot** | Health, left column | Trend: a `Chart` of the selected metric over the last 20 cards with its limit line, and 2 small trend charts under it. | Snapshot: the round 1 gauges and bar charts. | `health_chart` |
| 3 | **One table or two zones** | Health, right column | One table: each metric row has the value, the state word, a bullet bar with the limit tick and a 16-card sparkline. | Two zones: gauges at the left and a text table at the right, as in round 1. | `bullet`, `spark_rows` |
| 4 | **Open or flat** | Flow, selected card | Open: the pane shows the last events, and Enter opens a detail popup with the full path. | Flat: the round 1 pane with 4 text lines. | `popup` |
| 5 | **Ranked rows or boxes** | Health and Tokens | Ranked rows: each cause or model is one row with a full label, a count and a horizontal bar. The tokens bar is stacked (in, out). | Boxes: one vertical `BarChart` box for each group. | `stacked`, `tokens_stacked` |

Order: do directions 1 and 2 first. They answer the owner's 2 points (the wire and the basic bar charts). Direction 3 depends on 2, because the trend chart shows the selected table row.

## 6. Not checked

- No sketch was rendered to a PNG. The frames are text. Colours and the Braille look of the `Chart` in Menlo are not checked by eye.
- SF Mono glyphs and the font tables of Menlo. The reviewer profile cannot read the system font files. The `┃` limit tick is not checked in Menlo.
- A yazi interface image. `shots/yazi-page.png` is the repository page only.
- Each third-party crate against ratatui 0.30.2.
- These statements in the skill draft stay marked "unverified": `COLORTERM` as the truecolor signal, Terminal.app and `COLORTERM`, `EnableFocusChange`, the buffer resize in `Terminal::draw`, and the panic hook of `ratatui::init()`.
- The impeccable context launcher did not run (permission denied). I read `PRODUCT.md` and `docs/design/loopview-flow.md` directly. `PRODUCT.md` and `DESIGN.md` describe the desktop app, not loopview.
- The round 1 scores. No second tester scored round 1, and this review did not score it again.
- The app GIF images are single frames. A frame can miss a view that the app has.
