# App architecture

## Three patterns from the ratatui docs

Source: https://ratatui.rs/concepts/application-patterns/ (pages: the-elm-architecture, component-architecture); https://ratatui.rs/concepts/event-handling/

1. **Elm Architecture (TEA).** Model (state), Update (message to new state), View (state to widgets).
   - Pro: one place for state changes. Easy to test the update function alone.
   - Use for: loopview style apps with many panels reading the same data.
2. **Component architecture.** Each component owns its state, init, event handlers and render. Source: https://github.com/ratatui/templates/tree/main/component (linked from the component page).
   - Pro: each page is one file. Con: more code and more traits.
3. **Event handling styles** (from the event-handling page):
   - Centralised matching on `event::read()`. Simple. Does not scale.
   - Centralised catching with message passing. Event loop sends messages to sub-functions. Good for growth.
   - Async: a tokio task (or thread) sends events and ticks over a channel. Example: https://ratatui.rs/examples/apps/async-github/ (page fetched, details not read).

## Event loop skeleton (crossterm backend)

```rust
// one thread owns the terminal. Other threads send messages.
enum Msg { Key(KeyEvent), Tick, Data(Snapshot), Resize(u16, u16) }
fn main() -> color_eyre::Result<()> {
    color_eyre::install()?;                 // error reports
    init_panic_hook();                      // restore terminal on panic (see below)
    let mut terminal = ratatui::init();     // raw mode + alternate screen
    let result = run(&mut terminal);
    ratatui::restore();                     // always restore, even on Err
    result
}
```
- `ratatui::init()` and `ratatui::restore()` are the 0.30 helpers. [compiled against 0.30.2: `draft::a1_main`]
- Shortest correct panic hook: `let old = std::panic::take_hook(); std::panic::set_hook(Box::new(move |info| { ratatui::restore(); old(info); }));` [compiled: `deep::install_panic_hook`]. [unverified] `ratatui::init()` installs a hook of this type itself. Add your own hook only if you do not call `init()`.
- Keep the draw call and the state update separate. Draw reads state only.

## Redraw strategy
- Ratatui diffs the buffer and writes only changed cells. Source: https://ratatui.rs/concepts/rendering/under-the-hood/ ("double buffer ... calculates a diff").
- So: draw on every message, and on a timer tick when something animates. A redraw with no change costs little.
- Cap the tick rate. The ratatui sparkline example uses 60 FPS. Source: https://ratatui.rs/examples/widgets/sparkline/. Lower (5 to 10 Hz) is enough for a dashboard. [unverified: advice, not a source rule]
- Pitfall: a blocking read in the draw path freezes the UI. Read files on a worker thread and send `Data`.

## Resize and focus
- Crossterm emits `Event::Resize(w, h)`. On resize, redraw at once with the new size. Do not cache layout sizes. [compiled: `needs_draw`]
- [unverified] `Terminal::draw` resizes its buffers to the new size before the draw, so a manual clear is not necessary.
- Focus: crossterm has `Event::FocusGained` and `Event::FocusLost`. Source: https://ratatui.rs/recipes/apps/terminal-and-event-handler/ (the event enum has `FocusGained`). Redraw on focus gain. [compiled: `needs_draw`]
- [unverified] The terminal sends focus events only after the app executes crossterm `EnableFocusChange`.
- Small terminal: each draw function checks its area and returns a short message or the table only (`flow_rail` returns when a step is under 8 columns).

## Panic hook (restore the terminal)
- Source: https://ratatui.rs/recipes/apps/panic-hooks/ [verified]
- Save the old hook. Install a new hook that disables raw mode and leaves the alternate screen, then calls the old hook.
- "It's important to avoid panicking while restoring the terminal state, otherwise the original panic reason might be lost." [verified in that page]
- Better reports: https://ratatui.rs/recipes/apps/better-panic/ (color_eyre hook builder).

## Logging
- Source: https://ratatui.rs/recipes/apps/log-with-tracing/ [verified]
- Log to a file (path from `directories::ProjectDirs`). Use `tracing` and `tracing-subscriber` with `env-filter`. Add `tracing-error` `ErrorLayer`.
- Never write to stdout or stderr while the TUI runs. Output lands on the screen and breaks the frame.
- For CLI errors before the TUI starts, use stderr (see ux.md, clig.dev).

## Terminal backends
- Source: https://ratatui.rs/concepts/backends/comparison/ [verified]. Crossterm is the default choice. Termion, Termwiz and Termina are the other backends.

## State
- Keep one state struct per page or one App struct with sub-structs. Read from files or channels, never from the draw code.
- Keep selection, scroll offset and focus in state. Widgets like Table take a state object each frame.
