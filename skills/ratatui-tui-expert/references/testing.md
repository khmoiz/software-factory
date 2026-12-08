# Testing ratatui UIs

## 1. Buffer asserts with TestBackend (unit level)
- Source: https://ratatui.rs/recipes/testing/snapshots/ (TestBackend use in the test example) [verified]
```rust
use ratatui::{backend::TestBackend, Terminal};
let mut terminal = Terminal::new(TestBackend::new(80, 24)).unwrap();
terminal.draw(|frame| render(frame, &app)).unwrap();
let buf = terminal.backend().buffer().clone();
// check one cell or one row
assert_eq!(buf[(0, 0)].symbol(), "┌");
```
- Use for: a single cell, a border, a colour on one cell.
- Pitfall: `Buffer` indexing is `(x, y)`. Check the coordinate order in your ratatui version. [verified: `(x, y)` in ratatui buffer API; check exact form in `cargo doc`]

## 2. Snapshot tests with insta (page level)
- Source: https://ratatui.rs/recipes/testing/snapshots/ [verified]
- Setup: `cargo install cargo-insta` and `cargo add insta --dev`.
- The test renders to `TestBackend`, then `assert_snapshot!(terminal.backend())`.
- First run creates a `.snap` file. Review with `cargo insta review`. Commit the `.snap` files.
- Pitfall: snapshots break on any visual change. Keep one snapshot per page and size.
- Sizes to test: 80x24, 130x40, 200x50 (the round 1 sizes). Add 240x60 for the widest layout.

## 3. Process-level snapshot (end to end)
- Source: https://ratatui.rs/recipes/testing/ (page links to a terminal-driver test example; page fetched, details not read) [unverified]
- Idea: spawn the real binary in a fixed size PTY, send keys, snapshot the screen text. Use it for key flows (tab switch, help open, quit).

## 4. Rendering PNG evidence (for a design review)
- Use a text dump of the buffer. The loopview round 1 `render.py` does this. Keep the `txt/` and `.ansi` outputs next to the PNGs.
- Check the PNG by eye with a vision tool, and note the size in the report.
- Pitfall: a PNG from a terminal screenshot shows font glyphs. Missing glyphs show as boxes. Check glyph safety (ux.md).

## 5. Pure logic tests
- Keep parsing and state updates in functions with no terminal. Test them with normal `#[test]`.
- The update function (TEA) is the easiest to test. See architecture.md.

## 6. Narrow-width integrity test (no cut numbers)
Render every page at each width 30..=120 and compare with the same page at 120 AND 200 columns (one wide width alone gives false cuts: a wider screen can add a column and leave less room for another). For each line key or row key seen wide, the narrow render must either drop that line/row/column whole or show all of its numbers whole. Flag:
- a left cut (`48.2 k` where wide shows `148.2 k`): a right-aligned number cut on the left shows a smaller, WRONG value;
- a right cut with an ellipsis (`148…`) and a dropped trailing number (`3 of` for `3 of 38`), including text cut with `…` that hides some of a line's numbers (`Open cards: 7 = owner 1 + …`);
- a value column hidden while its label or threshold column stays;
- two rows cut to the same text (`claude-…`, `worker…`);
- a line clipped at the edge with no `…`.
Tokenizer pitfall: treat a space before a digit as joining one number only after a word, or `150.0 k 1.5 k` reads as one cut number. Prove the test fails on main before trusting it: a test written against the fixed branch passes everywhere and catches nothing. While pages are still unfixed, keep them in a short `PENDING` list with a `shortcut:` comment, and empty it in the follow-up PR.

## What a good test set covers
- Each page at 30..=120 columns: no panic, and the narrow-width integrity test above passes.
- Each page at 80x24 (no panic, key text visible, footer visible).
- Each page at 200x50 (full layout).
- Empty data (no cards, no runs) shows a message, not a blank page.
- Error data shows the error in the page and in the status line.
- NO_COLOR run: no colour in the buffer, but state words still show.
