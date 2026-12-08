# Terminal UX rules

Sources are named per rule. [unverified] marks advice that is not from a source read in this round.

## Hierarchy
- One clear focal point per screen. Show the most important state first. (general UX advice) [unverified]
- Use box borders for panels, not for every line. Round 1 mock added panels; keep the count low.
- Titles on the top border name the panel. Key hints go on the bottom border. Source for border and title API: https://ratatui.rs/showcase/widgets/ [verified: Block listed]

## Colour, contrast and NO_COLOR
- Colour must not be the only signal. Every state has a symbol and a word. Loopview `src/theme.rs` already does this. [verified in loopview source comment]
- NO_COLOR: when set and not empty, disable ANSI colour. Source: https://no-color.org/ [verified: "present and not an empty string (regardless of its value)"]
- clig.dev: disable colour when stdout or stderr is not a TTY, when TERM is `dumb`, or when `--no-color` is passed. Source: https://clig.dev/ (Output section) [verified]
- Colour depth: ratatui does not detect it. Read the environment in this order. (1) `NO_COLOR` set and not empty, or `TERM=dumb`: no colour. (2) `COLORTERM` is `truecolor` or `24bit`: use `Color::Rgb`. (3) `TERM` contains `256color`: use `Color::Indexed`. (4) Otherwise use the 16 named colours. Code with asserts: `depth()` and `at_depth()` in `sketch-check/src/deep.rs`. [compiled and asserted. The `COLORTERM` convention is not from a source read in this round: unverified]
- Pitfall: macOS Terminal.app does not set `COLORTERM`. [unverified] An RGB theme then needs the 256-colour map. Test the loopview theme with `COLORTERM` not set.
- Pitfall: a background fill can hide text in a low-colour terminal. Test in 16 colours. [unverified]

## Glyphs (font safety)
- Glyphs that Menlo draws in the round 1 PNGs (Pillow with Menlo, `runs/loop/t_8e902dea/*.png`): `─ │ ━ ╭ ╮ ╰ ╯ █ ▁ ▂ ▃ ▄ ▅ ▆ ▇ ▌ · … ✓ ✕ ○ ● ◦ ◆ ▶ ▲ ↑ ↓`. [seen in A-flow-130x40.png and B-health-130x40.png. `┃`, which the bullet sketch uses, is not checked]
- Glyph that fails: `┄` (U+2504) in bold text draws as an empty box in `A-flow-130x40.png` (`[┄ 2 held]`). The regular weight draws it. Do not use `┄` in bold. Use `·` or the word.
- Not checked: SF Mono, and the font file tables. The reviewer profile cannot read the system font files. A real terminal can use a fallback font, so a PNG result can differ from the terminal. [unverified]
- Avoid emoji in grid layouts. Emoji width differs between terminals. [unverified]
- Braille (U+2800 block) is used by ratatui Chart and Canvas. The round 1 PNGs have no Braille cell, so Menlo Braille is not checked. Render one Chart frame to PNG before the owner sees a Chart. [unverified]
- Keep a symbol fallback: `ok`, `warn`, `fail` words next to any icon.

## Sizes
- Test at 80x24 (minimum), 130x40 (common), 200x50 (wide), 240x60 (widest). The owner's round 1 sizes are 80x24, 130x40, 200x50.
- At 80x24: one column. Hide charts or show a one-line sparkline. Keep the status line and the key hint.
- Show a clear message when the terminal is smaller than the minimum (for example "need 80x24"). [unverified: general advice]

## Keyboard model
- Source (general, ratatui example apps): `q` quits, Tab moves focus, arrows and `j`/`k` move in lists, Enter opens, Esc cancels. [verified in ratatui examples on the showcase pages (apps list); exact keys per app not read]
- `?` opens help. Source: gitui context help (https://github.com/extrawurst/gitui). [verified README]
- Show the 3 most useful keys in the bottom border.
- Avoid keys that need modifiers only. Terminals send Ctrl and Alt in different ways. [unverified]

## clig.dev rules for a CLI or TUI
Source: https://clig.dev/ [verified]
- Human-readable output by default. Use a TTY check for the default. Machine output with `--json` or `--plain`.
- Errors go to stderr. Rewrite errors for people, and say what to do next.
- `-h` and `--help` show help. Concise help by default. Lead help with examples.
- Respond within 100 ms. If work takes longer, show progress.
- Ctrl-C must still quit. Say how to quit if it does not.
- Confirm before dangerous actions. Use `--force` for scripts.
- Suggest the next command after a workflow step.
- Colour: use it with intention. Disable it per the NO_COLOR and TTY rules above.

## Live state
- Show time since last update, not only a timestamp. [unverified: general advice]
- Mark stale data. Show "last update 42 s ago" in red when the source stops updating. [unverified]
- Animation: only for running items. A spinner stops when the item stops. Source for spinner widget: https://ratatui.rs/showcase/third-party-widgets/ (throbber-widgets-tui) [verified listing]
