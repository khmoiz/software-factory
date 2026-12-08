# Widgets (ratatui 0.30)

Each sketch in this file compiles against ratatui 0.30.2 (Fable review, 2026-11-19). The check crate is `sketch-check/` next to this skill folder: `src/draft.rs` holds these sketches, and `src/deep.rs` holds the round 2 sketches at the end of this file. Source for each widget is the examples page named in the heading.

## Built-in widgets

### Block (borders, titles)
- Use for every panel. Source: https://ratatui.rs/showcase/widgets/
```rust
let b = Block::bordered().border_type(BorderType::Rounded)
    .title("Health")
    .title_bottom(Line::from("q quit  ? help").right_aligned());
```
- Pitfall: a bordered block takes 1 cell per side. Compute inner area with `block.inner(area)`.

### Paragraph, Text, Line, Span
- Use for text, detail panes, help text. Source: https://ratatui.rs/showcase/widgets/
```rust
Paragraph::new(vec![Line::from(vec![Span::raw("card "), Span::styled("P2-014", Style::new().bold())])])
    .wrap(Wrap { trim: true });
```
- Pitfall: wrapped text does not scroll. Use Scrollbar plus an offset, or a list.

### Chart (Dataset, Axis, Marker, GraphType)
- Use for time series. Source: https://ratatui.rs/examples/widgets/chart/
```rust
let ds = Dataset::default().name("tok/min").marker(Marker::Braille)
    .graph_type(GraphType::Line).style(Color::Blue).data(&points); // &[(f64,f64)]
let filled = Dataset::default().marker(Marker::Braille).graph_type(GraphType::Area)
    .fill_to_y(0.0).style(Color::Red).data(&other);               // filled area [verified in example]
let chart = Chart::new(vec![ds])
    .x_axis(Axis::default().bounds([0.0, 60.0]).labels(["-60m", "-30m", "now"]))
    .y_axis(Axis::default().title("tok").bounds([0.0, max]).labels(["0", "max"]));
```
- Markers: Braille gives the most detail. HalfBlock is also in the example list. [verified in chart example source]
- Pitfall: set the bounds yourself. Auto bounds change each frame and make the chart jump.

### BarChart, Bar, BarGroup
- Use for counts per category. Source: https://ratatui.rs/examples/widgets/barchart/
```rust
let bars = vec![Bar::with_label("Red", 30).red(), Bar::with_label("Blue", 20).blue()];
frame.render_widget(BarChart::horizontal(bars).bar_width(3), area);  // horizontal [verified]
```
- Pitfall: long labels need horizontal bars.

### Sparkline
- Use for a small history in one row. Source: https://ratatui.rs/examples/widgets/sparkline/
```rust
Sparkline::default().data(&history_u64).max(100)
    .direction(RenderDirection::RightToLeft)   // newest at right [verified]
    .style(Color::Cyan)
    .absent_value_style(Color::Red).absent_value_symbol(symbols::bar::FULL);
```
- Pitfall: `data` takes u64. Scale values first.
- Pitfall: `data(&v)` compiles for `v: Vec<u64>` or an array. It fails for `v: &[u64]` (`&&[u64]` is not an iterator). Pass the slice without `&`. [compiled]
- One colour per bar: `data(Vec<SparklineBar>)` with `SparklineBar::from(n).style(Style::new().fg(c))`. Use it to make a bar red when it is over a limit. [compiled, `deep::spark_rows`]

### Gauge and LineGauge
- Use for one value against a limit. Source: https://ratatui.rs/examples/widgets/gauge/
```rust
frame.render_widget(Gauge::default().gauge_style(Style::new().green().on_black())
    .label("cost 61%").percent(61), area);
frame.render_widget(LineGauge::default().filled_symbol(symbols::line::THICK_HORIZONTAL)
    .ratio(0.61).label("budget"), line_area);
```
- Pitfall: `percent` takes 0 to 100. `ratio` takes 0.0 to 1.0.

### Table, Row, Cell, TableState
- Use for lists with columns and a highlighted row. Source: https://ratatui.rs/examples/widgets/table/ (page fetched, details not read)
```rust
let rows = items.iter().map(|c| Row::new([c.id.as_str(), c.state.as_str()]));
let t = Table::new(rows, [Constraint::Length(10), Constraint::Fill(1)])
    .row_highlight_style(Style::new().reversed());
frame.render_stateful_widget(t, area, &mut table_state);
```
- `TableState::default().with_selected(Some(i))`, `state.selected()`, `.header(Row)`, `.highlight_symbol("▌")` compile. The table scrolls to keep the selected row in view. [compiled and rendered, `deep::scroll_table`]
- Pitfall: `render_stateful_widget` takes `&mut state`. Keep the state in the app struct, not in the draw function.

### Scrollbar, ScrollbarState
- Use for long lists and logs. Source: https://ratatui.rs/examples/widgets/scrollbar/
```rust
let mut sb = ScrollbarState::new(row_count).position(table_state.selected().unwrap_or(0));
frame.render_stateful_widget(Scrollbar::new(ScrollbarOrientation::VerticalRight), area, &mut sb);
```
- Pitfall: give `ScrollbarState::new` the real row count, or the thumb is wrong. The scrollbar draws on the last column of `area`, so it can cover the last table column. [compiled and rendered, `deep::scroll_table`]

### Tabs
- Use for page switching. Source: https://ratatui.rs/showcase/widgets/

### Canvas (Line, Rectangle, Points, Map, layers)
- Use for free drawing with real coordinates. Source: https://ratatui.rs/examples/widgets/canvas/
```rust
let c = Canvas::default().x_bounds([0.0, 100.0]).y_bounds([0.0, 10.0])
    .marker(Marker::Braille)
    .paint(|ctx| {
        ctx.draw(&Rectangle { x: 5.0, y: 4.0, width: 15.0, height: 3.0, color: Color::Cyan });
        ctx.draw(&Line::new(20.0, 5.5, 60.0, 5.5, Color::Green));
        ctx.layer();                       // draw later items on top [verified]
        ctx.draw(&Points { coords: &[(62.0, 5.5)], color: Color::Red });
    });
```
- Text: `ctx.print(x, y, line)` puts text at canvas coordinates. Source: https://ratatui.rs/examples/apps/canvas/ (`ctx.print(self.x, -self.y, "You are here".yellow())`). [compiled, `deep::flow_canvas`]
- Pitfall: a Braille line is not on the text row. In the rendered frame the wire is half a cell above or below the text marks, and the offset changes with the size. Do not use Canvas for a straight wire between text labels. Use box-drawing cells (`deep::flow_rail`). Use Canvas for a plot with real coordinates.
- Map: `ctx.draw(&Map { resolution: MapResolution::High, color: Color::White })` (example for world map).

### Calendar
- Use for day grids. Source: https://ratatui.rs/showcase/widgets/

### Layout, Constraint, Flex
- Source: https://ratatui.rs/examples/layout/constraint-explorer/ (fetched, details not read); https://ratatui.rs/recipes/layout/grid/
```rust
let [top, body, status] = area.layout(&Layout::vertical([
    Constraint::Length(3), Constraint::Fill(1), Constraint::Length(1)]));
let [left, right] = body.layout(&Layout::horizontal([
    Constraint::Percentage(35), Constraint::Fill(1)]).flex(Flex::Start));
```
- Pitfall: Length or Percentage alone breaks at small sizes. Use Min or Fill with a Length floor.

### Popup (overwrite region)
- Pattern: `frame.render_widget(Clear, popup_area)`, then render the Block and body. Source: https://ratatui.rs/recipes/widgets/popup/
```rust
let pop = area.centered(Constraint::Percentage(70), Constraint::Length(8));
frame.render_widget(Clear, pop);
frame.render_widget(Paragraph::new(body).block(Block::bordered().title(" DESIGN-R2 ")), pop);
```
- `Rect::centered` is in 0.30.2. [compiled and rendered, `deep::popup`]

### Panels that share a border
- Source: https://ratatui.rs/recipes/layout/collapse-borders/
```rust
let [a, b, c] = body.layout(&Layout::horizontal([Constraint::Fill(1); 3]).spacing(Spacing::Overlap(1)));
frame.render_widget(Block::bordered().merge_borders(MergeStrategy::Exact).title("Trend"), a);
```
- Imports: `ratatui::layout::Spacing`, `ratatui::symbols::merge::MergeStrategy`. Result: `┬` and `┴` joints, and 1 column saved per joint. [compiled and rendered, `deep::merged_panels`]

## Round 2 sketches (compiled, with text frames)

Code: `sketch-check/src/deep.rs`. Frames: `shots/sketch-*.txt`. Data is invented.

| Sketch | What it is | Built from | Finding |
|---|---|---|---|
| `flow_rail` | Flow wire, 2 rows per lane: path, then time in each step, rework loop, advisor detour | `Buffer::set_string` with box-drawing cells | Aligns at 80 and 110 columns. Use this for the wire. |
| `flow_canvas` | The same wire on a Braille Canvas | `Canvas`, `canvas::Line`, `ctx.print`, `ctx.layer` | Wire and text do not align. A chip covers the next mark at 80 columns. Do not use. |
| `health_chart` | A value over the last 20 cards, with its limit | `Chart`, 2 `Dataset`s (`Marker::Braille` and `Marker::Dot`), `LegendPosition` | The limit line and the low point show in 14 rows. The legend did not draw at 60x14. |
| `bullet` | A value bar with a limit tick | `Span`s | `LineGauge` has no limit mark. Build the row from Spans. |
| `spark_rows` | Label, value, state word, history | `Sparkline` with `SparklineBar` styles | 1 row per metric. A zero value draws as an empty cell. |
| `stacked` | Parts of a total in one bar | `Span`s | `BarChart` has no stacked mode. |
| `grouped_bars` | Groups of bars with a label and a count | `BarChart`, `BarGroup`, `Bar::text_value`, `Direction::Horizontal` | Works, but 12 numbers use 16 rows. A table row with a bar is denser. |
| `popup`, `scroll_table`, `merged_panels` | See the sections above | | |
| `depth`, `at_depth` | Colour depth from `NO_COLOR`, `COLORTERM`, `TERM` | std only | ratatui does not detect the depth. See ux.md. |
| `install_panic_hook`, `needs_draw` | Panic hook, draw only when necessary | `ratatui::restore`, crossterm `Event` | See architecture.md. |

## Third-party widgets (from https://ratatui.rs/showcase/third-party-widgets/)

| Crate | Use | Version (crates.io, 2026-11-19) | Licence | Notes |
|---|---|---|---|---|
| tui-tree-widget | tree views | 0.24.1, updated 2026-08-09 | MIT | 2.3 M downloads |
| tui-popup | popups | 0.7.7, updated 2026-09-24 | MIT OR Apache-2.0 | ratatui-org repo |
| tui-scrollview | scrollable views | 0.6.8, updated 2026-09-24 | MIT OR Apache-2.0 | ratatui-org repo |
| tui-big-text | big numbers | 0.8.10, updated 2026-09-24 | MIT OR Apache-2.0 | ratatui-org repo |
| throbber-widgets-tui | spinners | 0.11.1, updated 2026-06-19 | Zlib | |
| tui-logger | log pane | 0.18.3, updated 2026-07-04 | MIT | crate about 6.7 MB, cause unverified |
| tui-nodes | node graph | 0.10.0, updated 2026-01-07 | MIT | repo on sourcehut; low use |
| tui-piechart | pie chart | 1.4.4, updated 2026-11-12 | MIT | low use |
| ratatui-textarea | text input | 0.9.4, updated 2026-10-31 | MIT | ratatui-org |
| tui-term | pseudo-terminal | 0.3.4, updated 2026-04-07 | MIT | |
| ratatui-image | images | 11.1.0, updated 2026-10-18 | MIT | crate about 6 MB |
| tui-widget-list | list of widgets | 0.15.4, updated 2026-11-15 | MIT | crate about 3.5 MB |

Pitfall for all third-party crates: check that the crate's ratatui version matches 0.30. Otherwise you get two ratatui versions in one build.

No third-party crate was compiled in the Fable review. Each row of this table is unverified for ratatui 0.30.2. The round 2 sketches need none of them.
