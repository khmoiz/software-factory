# Review checklist

Each item is pass, fail, or not applicable. A fail blocks the merge or the owner pick until it is fixed or explained. Load only the section for your mode.

## Dev review (DEV and BOTH, build step)

### Build and API
- [ ] ratatui 0.30.x; crossterm matches the backend; no second ratatui version (`cargo tree -d`).
- [ ] No `tui` or `tui-rs` crate.
- [ ] Built-in widgets used where they fit.
- [ ] Third-party crates: recent release, licence and size noted.

### Terminal safety
- [ ] Panic hook restores the terminal before the original hook.
- [ ] `ratatui::restore()` (or equivalent) runs on every exit path.
- [ ] Logs go to a file, never to the screen.
- [ ] No blocking read in the draw call. Reads run on a worker and send a message.

### Layout and state
- [ ] Constraints, not fixed widths, for the main split.
- [ ] No panic at 80x24. Key hint and status line visible.
- [ ] No empty or stretched panels at 200x50 and 240x60.
- [ ] Resize redraws at once.
- [ ] Charts have fixed bounds or a stated scale.

### Chart data correctness (read the NUMBERS in the PNG, not only the layout)
Reviewers pass layout and miss charts that draw the wrong value. Check each with invented values in a render test (bar end column, tick row) and in the live PNG:
- [ ] Every y tick sits at its true row (0, 1, 2, 3 on a 0-3 axis). A limit label never replaces a tick.
- [ ] A value bar and its limit tick use the same scale in one row: limit 0.6 falls inside a 0.737 bar.
- [ ] An overflow mark (`»`) shows only when the value is above the row's scale max, never below a limit.
- [ ] Different values look different: counts that span 0 to hundreds use a log or value/limit scale with an overflow mark, so 17 and 145 are not both full.
- [ ] Zero and small values have their own glyph, not the same one as the limit mark.
- [ ] Limit labels say `limit 0.6`, not `–0.6` (a leading dash reads as a negative number).
- [ ] Every colour in a chart has a legend entry; the shared legend has its own row, not a chart's footer row.
- [ ] A bar series is ordered oldest -> now left to right, and the axis says so.
- [ ] Animation runs only while something is running.

### Tests
- [ ] Buffer or snapshot test for each changed page at 80x24 and 200x50.
- [ ] Empty and error states tested.
- [ ] NO_COLOR state tested.

### CLI (clig.dev)
- [ ] `--help` and `-h` work, with an example.
- [ ] Errors go to stderr and say what to do.
- [ ] Non-TTY run gives plain output, no colour.
- [ ] Slow start shows a message within 100 ms.

## UX review (UX and BOTH, design step)

### Round setup
- [ ] Frozen snapshot of the current state is named and committed before the variants.
- [ ] Exactly two variants. They differ in one named choice only.
- [ ] PNGs made at 80x24, 130x40 and 200x50 for each variant.
- [ ] Vision pass done on every PNG. Findings listed per size.

### Hierarchy and content
- [ ] One clear focal point per screen.
- [ ] Panel count kept low. Borders only where they group things.
- [ ] Titles name the panel. Key hints sit on the bottom border.

### Colour and signal
- [ ] Every state has a symbol and a word, not only a colour.
- [ ] NO_COLOR version still shows all state words.
- [ ] Contrast readable on the dark theme used by the app.
- [ ] No emoji in aligned grids. Braille and box characters checked in a real terminal.

### Keys and focus
- [ ] Focus visible (border or marker). Tab moves it.
- [ ] Help key (`?`) listed on the bottom border or in the overlay.
- [ ] `q` quits; Ctrl-C quits.

### Live state
- [ ] Stale data marked with age.
- [ ] Animation shows only for running items.

### Owner handoff
- [ ] Side-by-side image of the two variants supplied.
- [ ] Each variant's named choice written in one sentence.
- [ ] Owner pick recorded before any build card opens.

## Verdict
- Pass / Fail / Pass with notes. List each fail with the file and line (dev) or the PNG and size (UX).
