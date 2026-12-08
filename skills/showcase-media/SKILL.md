---
name: showcase-media
description: Use when making shareable media, logos or a portfolio repo.
---

# Showcase media (report, slides, demo video)

For material the owner shows to other people. Static text frames, default-font images and markdown-to-PDF dumps are failures: the owner rejects them. Design tokens: use the project's own (`DESIGN.md`, `PRODUCT.md`) and skills `impeccable` / `claude-design` for taste; this skill is the build and check pipeline.

## Portfolio repositories

For a resume showcase, ship a usable project, not only polished media. Follow [repository readiness](references/repository-readiness.md) before upload.

- Keep the destination private until the owner approves public release. Ask for the license before adding one. A private repo burns GitHub Actions minutes fast (macOS counts 10x) and CI stops at the free quota, so once the history scan is clean, recommend going public: it frees CI, enables branch protection, and a showcase repo must be public anyway. Details: the GitHub repo-ops reference of skill `pr-review-gate`.
- Check source, fixtures, media and reachable Git history for secrets and public/private key material. With owner approval, scrub personal commit emails and internal task references before the first push. State the scan coverage and limits; a regex scan does not prove absence of secrets.
- Set the new repo's `git config user.email` to the owner's GitHub noreply address before the first commit: a history rewrite fixes old commits only, and the next commit takes the global email. Agents cannot force push (guard), so a wrong email on a pushed commit needs the owner.
- A first push with media can fail with HTTP 400: `git config http.postBuffer 52428800`, then push again.
- Make the first run independent of the original project: provide a documented demo with clearly labelled invented data and no credentials. Include machine-specific setup instructions. Distinguish cross-platform CI results from interactive checks on real machines.
- Lead with what the tool does and footage of it doing that. Include use cases, architecture, data flow, trade-offs, known limits and future work. Apply `de-slop` to prose. Do not invent impact figures or hide agent-assisted authorship.
- A prose pass (de-slop, plain-English rewrite) on README and docs ends with `python3 ~/.hermes/skills/creative/asd-ste100/scripts/ste-lint.py <file>` at 0 hard findings for EVERY file in scope; report before -> after counts per file. Never skip a file as "already plain" by eye: one judged plain had 4 hard findings. Lint prose only, never code blocks, commands or field-name tables. Future-work and limits sections change as features ship; a headline claim ("read-only") is reworded by the ticket that ships the feature, not ahead of it.
- Role split (owner rule): the showcase chat owns content: brand, README, demo footage, screenshots, diagrams, docs. It does not build code or features. It names the features the product needs (from defects the footage shows: clipped text, empty areas, missing quit keys; plus distribution such as release binaries) as a short table with the why, and the owner sends them to a code worker.
- README top for a branded repo: `<h1 align="center"><img src="docs/brand/logo.png" width="720" alt="<name>"></h1>`, a centred two-line pitch, centred badges, then the demo GIF. The logo replaces the plain `# name` heading. Show pages as a 2x2 HTML `<table>` (`<td width="50%">` with `<a href=img><img alt=...></a><br><b>Name</b>: caption`), not one lone screenshot; a markdown table needs a header row and leaves an empty strip above the images. Screens and the architecture PNG are unreadable at README width (about 880 px), so link each to its full size and add a "Click for full size" line under it.
- Preview the README before the PR: render it through GitHub (`gh api markdown -f mode=gfm -f context=O/R -F text=@README.md`), wrap it in `github-markdown-dark` CSS at 880 px with `<base href="file://<worktree>/">` so local images load, screenshot in 1200 px slices and vision-check (broken images, orphan words, empty strips). A CI badge shows broken while the repo is private; say so instead of fixing it.
- Docs/media PRs (no code) skip the five-role gate: one docs reviewer in a fresh clone checks every README claim against the code (test count from `cargo test`, keys against the handlers), private data in screens, GIF frames and diagrams, slop (`flag_slop.py`), and that every relative link exists. On-screen text that proves the data is invented (a demo note) must fit the page; shorten the demo-data string rather than leave it clipped.
- Agent-built work is a selling point, not a footnote: in "How it was built", list the real change path (issue, worker model on a branch, CI matrix, reviewer roles, merge rule) and point to the PRs and review comments as evidence.

## Logos

For a terminal-style wordmark (block letters, line art, gradients, shine), follow [terminal logo](references/terminal-logo.md): numbered contact sheets of ten options per round, the owner picks by number, and the product's own motifs and palette lead. Never redraw letters of a font the owner picked unless asked. A size request is a small step from the current mark ("bigger" meant 125% max, not 3x); measure it in the render. When the owner asks to restyle icons ("make them look like gems"), keep the symbols they already have (▷ ▶ ◆ ◀) and restyle those; do not invent new shapes. Change a symbol's shape only when the owner asks, and then offer font-safe candidates on one sheet. Effects (glow, tint, shine) stay subtle: the metal and the word must still read as themselves; overdone glow is the most common rejection. A change to one element must not restyle an approved one: keep a list of what the owner has approved (word colouring, line, icon shape, glow level) and re-check each after every round, because a silently changed word colour gets sent back. A terminal cell cannot scale, so faceted or enlarged icons live in the image versions only and the banner keeps one-cell symbols. The logo must also print in the terminal at app start, so build it as per-cell colours from the first round. For every image-only effect (glow, joined nodes, enlarged gems) tell the owner in the reply what the terminal banner will show instead.

- Red and green stones side by side on gold read as Christmas: use cool stones or change the metal (silver line, gold accents).
- Offer glow as a numbered scale (0 none to 7 = the rejected over-lit look) so the owner picks a level by number.
- To thicken terminal letters or lines use heavy line characters (`━ ┃ ┏`), never bold: bold breaks box-drawing glyphs, and Menlo Bold lacks `╲ ╱` (a fallback font shifts the row).
- A small app icon is its own design, not the logo shrunk: flat marks on a 16x16 pixel grid, silver plus one accent, no glow, gradient, faceting or dark tile (the owner rejected all of those as slop). Show each at 128/64/32/16 on dark plus a light swatch; 16 px decides. Recipe in [terminal logo](references/terminal-logo.md#small-app-icon).
- "Iterate on N" means small steps on N's exact geometry: keep its strokes, proportions, weight and accent position, and change only the named defect (one variant per fix, N itself as card 1 for comparison). Heavier strokes, joined letters, a new accent shape or a frame read as a different mark and get sent back as too far from N.

- When the owner declares the logo and icon official, write `docs/brand/README.md` in the repo: a table of files and uses (logo, social card, icon sizes, favicon, banner files), the colours read from the generator scripts (not from memory), and the rules (glyphs reserved by the app, approved glow level, terminal glyph limits). Show the icon in the README twice: centred above the logo (`<p align="center"><img src="docs/brand/icon-128.png" width="88"></p>`) and in a short Brand section before License (icon `align="left"` beside one paragraph, then `<br clear="left">`). Avatar and social preview uploads stay with the owner.

## Social preview card (1280x640)

- Examples first, from real repos: `gh api graphql -f query='{repository(owner:"O",name:"N"){usesCustomOpenGraphImage openGraphImageUrl}}'` for a few well-known TUI/CLI repos (custom ones are `repository-images.githubusercontent.com` URLs), `curl` them, and show a labelled PIL sheet with ours and one GitHub default card beside them.
- Build cards only from brand material: the name is always the brand mark (the banner's own coloured cells parsed from `banner.ansi`, the logo PNG or the icon), and all text is the brand's font (Menlo for a terminal brand). A name typed in Inter or another stock font gets rejected ("we have branding, do not resort to another font").
- Judge at feed size, not full size: also render a sheet of every card at about 420 px wide on white. Readability tracks how much width the name takes; cards that split the width with an icon, a legend, a prompt line or a screenshot fail at feed size, and screenshots turn to grey noise. Assert no card overflows 1280x640.
- Show the version the binary really prints (read `Cargo.toml`), never an unreleased one.
- The approved social card is the README logo PNG (gems, joined round nodes) with the tagline under it, not a re-render of the terminal banner: banner cells put `●` in its own cell, so the corners show gaps.
- A defect report on an approved element ("the nodes don't connect") means fix that defect and keep the element. Swapping round nodes for corner pieces got "fix it, don't recreate it, we had it right before". In images, join a round node by drawing line stubs under it (corner glyph clipped to its inward halves, dot on top). In a terminal it cannot join: Menlo `●` fills the cell width but only about half the height; say so with the measurement and keep the dot.
- Check every frame join with `~/.hermes/skills/software-development/pr-review-gate/scripts/corner_check.py <png>` (0 px gap per corner) before sending; vision alone missed a gap the owner saw.
- The upload is a GitHub Settings action with no API: Settings tab (or the `⋯` overflow) > General > Social preview > Edit > Upload an image (PNG/JPG/GIF, under 1 MB, at least 640x320). With no vault login, give the owner these steps; link previews on LinkedIn/X/Slack appear only once the repo is public.

## Pipeline (one artifact at a time)
1. Facts first. Pull every number and every tech-stack claim from the repo or data file (package.json, Cargo.toml, `hermes kanban boards list`, the log), never from memory. State how each number is counted (jobs vs events) in the artifact footer.
2. Write ONE generator script in `~/.hermes/cache/scratch/<name>.py` that writes the HTML and renders it. Never inline `python -c "..."`: the shell runs backticks inside double quotes, and long inline scripts hit the guard scan budget. Edit scripts with assert-on-match replacements or the patch tool; macOS `sed -i` needs `-i ''`, so use patch/python.
3. Render with Playwright from the project venv (`env -u PYTHONPATH .venv-career/bin/python`): report = `pg.pdf(width='1100px', height=<scrollHeight>px, print_background=True)` plus `screenshot(full_page=True)`; slides = one `<section>` per slide at 1600x900, `locator('#sN').screenshot()` each.
4. Vision-check every PNG (`vision_analyze`, ask for defects only: clipping, overlap, orphan words, dead space, baseline misalignment, text too small). Fix, re-render, re-check until only cosmetic findings remain. Never send an unchecked image.
5. Send as `MEDIA:` files, then list what was NOT verified or not done. Delete temp files and half-made artifacts you replaced.

## Slide rules (vision flags these every time)
- Body text 21-24 px at 1600x900, small labels not under 16 px; a first pass at 16-17 px always fails.
- `text-wrap: balance` on headings and paragraphs removes orphan words; widen headline/subtitle max-width to ~1400 px.
- No page-number overlay: it collides with cards. Size cards to content so the bottom margin is even (~80 px).
- Same font size and a shared baseline for a KPI row (flex, align to bottom); a bigger first number reads as a bug.
- Table-style slides get a header row; keep model/tool names in one style.

## Video
- For terminal demos, prefer a checked-in VHS `.tape` over a custom ANSI renderer. Build the real binary first, then run `vhs demo.tape`. Use `Hide`/`Show` around launch, a dark theme, about 1200 px width, readable text, and 2–4 seconds per meaningful state. Keep a short README clip focused on one use case, not every tab. Keep tmux capture as the inspection or fallback path.
- Re-record the README GIF and screens once per release whose features change the default screen (a state colour, a layout, a new header line): one media ticket before the release PR, not one per feature PR. The tape and its `docs/screens/` output must come from the release's own `dev` build.
- Check each selected page before recording. Pages with large empty regions make weak showcase footage even when they work. Extract and vision-check representative frames from the final encoding, not only separate screenshots. Do not claim motion such as a pulse unless the footage actually shows it.
- Pick footage with a scratch tape first: one `Screenshot` per page (Sleep 1s after each page key), then a labelled PIL contact sheet, vision-ranked. Keep the 3-4 fullest pages for the README tape and screens gallery; let the same tape write `docs/screens/*.png` so screenshots and GIF never drift.
- VHS `Screenshot` paths must be relative (a leading `/` fails to parse): write to a folder under the working directory and move the files after.
- In a tape, go back with `Backspace`, never `Escape`: Esc at the top level quits many TUIs, and every later key in the tape types into the shell, giving blank frames.
- To show a start splash, put a short delay in the hidden launch (`Type "clear && sleep 0.3 && ./bin --demo"`, `Enter`, `Sleep 400ms`, `Show`) so the recording begins inside the splash. Keep the first page dwell short (about 1.5 s); identical frames for 3 s read as a frozen demo.
- ffmpeg here has no `drawtext`: make captions as a transparent PNG (Playwright `screenshot(omit_background=True)`) and `overlay` it.
- Encode each segment with identical params (`libx264 yuv420p -r 30`), fade in/out 0.5 s, then concat demuxer `-c copy`.
- Real recordings: sped-up clip (`setpts=PTS/6`), scaled so it ends >=80 px above the caption. Extract frames with `ffmpeg -ss T -frames:v 1` and vision-check clip frames and a slide frame before sending.
- Open a real recording's frames first: they can show the owner's name, profile URLs or contact data. Say so before the owner shows it to others; do not blur or alter unasked.
- Live terminal apps (ratatui) need a TTY: run in `tmux -L <name> new-session -d -x 120 -y 34`, `send-keys` per page, `capture-pane -e -p` to a `.ansi` file, then render the ANSI to HTML in a generator (SGR parser; wrap non-ASCII glyphs in `display:inline-block;width:1ch` to keep box-drawing aligned) and screenshot with Playwright. No screen-recording permission needed. 120x34 at 18px/21px is legible; 150x42 at 14px is not. Use `box-sizing:border-box` on the terminal panel or its bottom border leaves the frame. Say when the data is an old snapshot (the header shows its timestamp).

## Pitfalls
- Do not `pip install` a renderer into the system/miniconda Python (it changed numpy/Pillow and broke other tools); Playwright + ffmpeg are enough. Manim is not needed for text demos.
- A caption claim must match what the footage shows, or be softened.
- When your last turn shipped a bad artifact, say so plainly, fix it, re-send; do not paper over it.
- When the owner asks for options, give the count they name (ten is usual) on one numbered sheet. Three options with a recommendation gets sent back for more.
- Check a review subagent's findings against the repo before you act on them: one claimed a tracked file that `git ls-files` did not list.
- Write any patch script that contains non-ASCII glyphs (ornaments, box characters) with the file-write tool, not a shell heredoc: the heredoc path mangled them into a SyntaxError.
- An `export` in one terminal call persists into later calls: an exported `HOME` broke Playwright's browser path three steps later. Set such variables inline for the one command (`HOME=x cmd`).
- Before you write what a related tool lacks, run it and search its code. Home pages undersell: a comparison made from them was wrong on three of six points. - In public text, name other tools only for what they do well.
- When the owner names several diagram skills for one architecture view, build one diagram with each (the extra ones can go to cheap subagents with a facts-only brief and "do not read the source") and show a comparison table: kind, check result, what is missing, open defects. Recommend one. GitHub does not render HTML, so the README gets a PNG with a link.
- Before each commit to the showcase repo, `git fetch` and read `git log`: a forked chat session can be committing to the same repo. On a commit or file you did not make, stop and ask the owner which session owns the repo.
