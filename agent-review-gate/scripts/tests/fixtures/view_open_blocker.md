<!-- pr-report -->
### feat(view): PR view layout

> [!CAUTION]
> **Worker** fixes 1 blocker below, then ui/ux looks again.

**Why** · #18

| Risk | Read first |
|:--|:--|
| **S2** product code, set by `src/ui.rs`<br>Local review rules | `ui.rs` S2<br>`ui_test.rs` S1<br>`README.md` S0 |

**CI** · 1 of 1 checks pass

### Review

**2/3 required reviews pass** · 1 asked for changes

- [ ] [ui/ux](https://github.com/khmoiz/loopview/pull/1#issuecomment-1) · changes requested
  - **Blocker** · src/ui.rs:12 wrong colour.
- [x] [software dev](https://github.com/khmoiz/loopview/pull/1#issuecomment-3) · pass
- [x] [ticket alignment](https://github.com/khmoiz/loopview/pull/1#issuecomment-4) · pass

<details><summary>Blockers raised · 2 · 1 open · 1 not verified</summary>

- **ui/ux** round 1 · [Blocker 1](https://github.com/khmoiz/loopview/pull/1#issuecomment-1) · src/ui.rs:12 wrong colour. · open
- **ui/ux** round 1 · [Blocker 2](https://github.com/khmoiz/loopview/pull/1#issuecomment-1) · src/ui.rs:40 text wraps. · Reported fixed in `abc1234` ([comment](https://github.com/khmoiz/loopview/pull/1#issuecomment-2)) · not verified

</details>

<details><summary>Follow-ups · 0 nonblocking notes · 1 reply</summary>

**Discussion after the first review · reported updates, verification required**

- **author** · `Blocker 2 (src/ui.rs:40): fixed in abc1234` · [Source reply](https://github.com/khmoiz/loopview/pull/1#issuecomment-2)

</details>

### Changed files

3 files · 76 changed lines · +69 / −7 · 1 commit · open 3 h

- `src/ui.rs` · **Largest** · **Highest risk**<br>46 changed · 61% of PR · +40 / −6<br>🟩⁠🟩⁠🟩⁠🟩⁠🟩⁠🟥⁠⬜⁠⬜⁠⬜⁠⬜
- `tests/ui_test.rs` (new)<br>25 changed · 33% of PR · +25 / −0<br>🟩⁠🟩⁠🟩⁠⬜⁠⬜⁠⬜⁠⬜⁠⬜⁠⬜⁠⬜
- `README.md`<br>5 changed · 7% of PR · +4 / −1<br>🟩⁠⬜⁠⬜⁠⬜⁠⬜⁠⬜⁠⬜⁠⬜⁠⬜⁠⬜

🟩 added · 🟥 removed · ⬜ the rest of the PR

<sub>Changed lines = additions + deletions. Shares use the total changed lines in the PR.</sub>

<details><summary>Evidence</summary>

- [ci](https://github.com/khmoiz/loopview/actions/runs/1) · success

</details>

<sub>Regenerated · 2026-12-01 12:30 UTC · head `1234567`</sub>
