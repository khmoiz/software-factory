# Layout and UI patterns

Each pattern names the real app or source it comes from. Layout claims marked [README] come from the app README text. The section "Seen in screenshots" at the end comes from images that the Fable review opened (`shots/*.png`, 2026-11-19).

## 1. Dashboard with time graphs (bottom)
- Source: https://github.com/ClementTsang/bottom (README: CPU graph per core and average; RAM and swap graph over time). Docs: https://bottom.pages.dev/nightly/usage/widgets/cpu-graph/ [README]
- Use: one Chart per metric over the last N samples. Current value in the block title. A threshold as a second Dataset.
- Pitfall: keep the x-axis fixed (for example last 60 samples), or the line jumps.

## 2. Sparkline row beside a number
- Source: bottom and bandwhich (https://github.com/imsnif/bandwhich) [README: per-process view]
- Use: a dense table row: label, value, Sparkline (last 60 samples). Good for many lanes.
- Pitfall: sparkline `data` is u64. Scale floats first.

## 3. Live run footer with counts and rate
- Source: oha (https://github.com/hatoo/oha) [README: realtime TUI, flag to disable it].
- Use: during a run, footer shows done, failing, running and a rate. Stop the live view on finish.

## 4. Context help (`?` overlay)
- Source: gitui (https://github.com/extrawurst/gitui) [README: "Context based help, no need to memorize hot-keys"].
- Use: `?` opens a popup with keys for the current tab. Bottom title shows the 3 most useful keys.

## 5. Focus panels: Tab moves focus, focus is visible
- Source: oxker (https://github.com/mrjackwills/oxker) [README key table: tab/shift+tab change panel; mouse click also changes panel].
- Use: focused panel gets a bright border. Unfocused panels get a dim border. Focus is shown by border, not only by colour (see ux.md).

## 6. Toggle and resize a bottom log pane
- Source: oxker [README: `\` toggles logs; `-` and `=` change height].
- Use: a log pane under the main view. One key hides it. Two keys resize it.

## 7. Background task with progress and cancel
- Source: yazi (https://github.com/sxyazi/yazi) [README: async task scheduling, real-time progress, task cancellation].
- Use: a LineGauge per running task. A key cancels the task.

## 8. Fuzzy filter with preview
- Source: television (https://github.com/alexpasmantier/television) [README: real-time search, keybindings in config].
- Use: `/` opens a search line. The right pane updates as the filter changes.

## 9. Stat tiles
- Use: a top row of 3 to 5 boxes. Each box: label, large value (tui-big-text, optional), Sparkline, threshold colour plus symbol. Source for big text: https://ratatui.rs/showcase/third-party-widgets/
- Pitfall: tiles need a minimum width. Drop to a list below 100 columns.

## 10. Size-aware layout
- Source: ratatui constraint explorer and Flex (https://ratatui.rs/examples/layout/constraint-explorer/).
- Use: at narrow width, one column. At wide width, two columns. Use `Constraint::Min` and `Flex`.

## 11. Pipeline / graph view
- Options: a rail of box-drawing cells written with `Buffer::set_string` (no new crate). Or a Canvas for the wires. Or tui-nodes (node graph, low use, not compiled, unverified for 0.30.2). Source: https://ratatui.rs/showcase/third-party-widgets/
- Use the rail: 2 rows per lane. Row 1 has the step marks, the lit wire and the card chip. Row 2 has the time in each step, the rework loop (`╰─ rework x2 ─╯`) and the advisor detour. Frame: `shots/sketch-flow-rail-110x14.txt`.
- Pitfall: the Canvas wire does not align with text marks (`shots/sketch-flow-canvas-80x14.txt`). Keep Canvas for plots.

## 12. Detail pane for a selected item
- Source: pattern used across the showcase apps (ratatui.rs/showcase/apps/). [unverified per app]
- Use: right pane shows the selected item: fields, last events, a short log. Updates on selection change, not on every frame.

## 13. Popups and confirm boxes
- Source: https://ratatui.rs/recipes/widgets/popup/ (`Clear`, then the widget). Seen in gitui (`shots/gitui.png`) and television (`shots/television-page.png`).
- Use: `Clear` on the popup area, then Block and text. Confirm with Enter, cancel with Esc.
- Pitfall: a popup over a Canvas or a chart leaves stray cells unless you `Clear` first.

## 14. Status line
- Use: bottom row. Left: mode and tab name. Centre: last message. Right: health symbol, time, count. Keep it one row.
- Source: owner round 1 design (`runs/loop/t_8e902dea/round1.md`) uses this layout. [verified in that file]

## 15. Animation of live state
- Source: ratatui sparkline example runs at 60 FPS with `event::poll(Duration::from_secs_f64(1.0/60.0))` (https://ratatui.rs/examples/widgets/sparkline/).
- Use: a spinner (throbber-widgets-tui) for running cards. Redraw on a timer tick, not on every key.
- Pitfall: animation costs CPU. Stop animation when nothing is running.
- Rule: draw on a key, a resize, a focus gain or new data. Draw on a timer tick only while an item animates (`needs_draw` in `sketch-check/src/deep.rs`). A 1-cell spinner needs no crate: step through `⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏` with the tick count. throbber-widgets-tui was not compiled. [unverified for 0.30.2]
- clig.dev: "If stdout is not an interactive terminal, don't display any animations." Source: https://clig.dev/ (Output).

## Seen in screenshots (Fable review)

Each row is from an image in `shots/`. The GIF frames are single frames, not the full recording.

| App | Image | Layout | Widget technique | Use in loopview |
|---|---|---|---|---|
| bottom | `bottom.png` | One large graph, a narrow legend table on the right | Braille line chart with fixed axes (`100%`, `0%`, `60s`, `0s`). The legend is a table with one selected row. The current values are in the top border. | Health: a trend chart with a metric list beside it. The selected metric is the one on the chart. |
| oxker | `oxker.png` | Table on top, command list at the right, a large log pane, a bottom row of 3 small charts | Each small chart has the current value in its title and the maximum as the y label. State column has a symbol and a word (`✓ running`, `‖ paused`, `✕ exited`). | Health: 3 small trend charts in a row. Flow: the state column pattern. |
| oha | `oha.png` | Progress gauge on top, 2 text boxes, 2 bar charts | `Gauge` with text in the bar. `BarChart` where x is time or a value bin, with the count in each bar. | A bar chart is correct for a histogram. It is weak for 3 category counts. |
| trippy | `trippy.png` | Header box, tabs, a table, a full-width sample chart, a small frequency chart, a status row | The table header is a reversed row. The status is a coloured mark at the end of each row. The sample history is a dense bar strip under the table. | Flow or Health: one history strip under the table for the selected row. |
| kdash | `kdash-page.png` (crop near y 1900) | Title bar with keys, tabs, 3 info boxes, a tab row with counts, a table | 2 `Gauge`s with the percent at the right. Tabs show a count (`Pods [14]`). Each panel title shows its keys. A failed row has a red background. | Tabs with counts. Key hints in the panel title. |
| gitui | `gitui.png` | Tabs, a 2-column split, a centred popup, a command bar | Popup over a cleared region. The bottom bar shows only the keys for the popup (`Confirm [enter]`, `Close [esc]`). | The detail popup for the selected card, with its own key line. |
| bandwhich | `bandwhich.png` | A total line, 2 tables on top, 1 wide table under them | Only tables. Titles are in the border. A pause hint is at the bottom. | No chart is necessary when the numbers are exact. |
| television | `television-page.png` (crop near y 2100) | Input on top, result list, a popup with a list and a description, a status row | Popup with 2 panes. The status row shows the mode at the left and help keys in the centre. | Filter line and a 2-pane popup. |
| ratatui demo2 | `demo2-b.png` | Tabs at the top right, a list with a scrollbar, a detail pane under it | List with `>>` mark and `Scrollbar`. The detail pane shows the selected row. | The selected-card pane under the table. |
| ratatui widgets | `widget-*.png` | One widget per image | Chart, BarChart, Canvas, LineGauge, Sparkline as drawn by the ratatui docs. | Reference only. |

Not found: a yazi interface image. `yazi-page.png` is the repository page, and the README part in view has no terminal image. Yazi layout claims stay [README].
