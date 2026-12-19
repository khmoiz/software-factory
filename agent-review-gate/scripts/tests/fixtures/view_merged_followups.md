<!-- pr-report -->
### feat(view): PR view layout

> [!NOTE]
> Merged 2026-12-02. Latest reviews contain 2 nonblocking notes. **Orchestrator** checks outcomes before filing tickets.

**Why** · #18

| Risk | Read first |
|:--|:--|
| **S2** product code, set by `src/ui.rs`<br>Local review rules | `ui.rs` S2<br>`ui_test.rs` S1<br>`README.md` S0 |

**CI** · 1 of 1 checks pass

### Review

**3/3 required reviews pass** · Complete

- [x] [ui/ux](https://github.com/khmoiz/loopview/pull/1#issuecomment-1) · pass
- [x] [software dev](https://github.com/khmoiz/loopview/pull/1#issuecomment-2) · pass
- [x] [ticket alignment](https://github.com/khmoiz/loopview/pull/1#issuecomment-3) · pass

<details><summary>Follow-ups · 2 nonblocking notes · 0 replies</summary>

**Latest review notes**

- **software dev** · Split render() in two. · [Source review](https://github.com/khmoiz/loopview/pull/1#issuecomment-2)
- **ui/ux** · Trim the bar legend on 80 columns. · [Source review](https://github.com/khmoiz/loopview/pull/1#issuecomment-1)

</details>

### Changed files

3 files · 76 changed lines · +69 / −7 · 1 commit · merged after 25 h

- `src/ui.rs` · **Largest** · **Highest risk**<br>46 changed · 61% of PR · +40 / −6<br>🟩⁠🟩⁠🟩⁠🟩⁠🟩⁠🟥⁠⬜⁠⬜⁠⬜⁠⬜
- `tests/ui_test.rs` (new)<br>25 changed · 33% of PR · +25 / −0<br>🟩⁠🟩⁠🟩⁠⬜⁠⬜⁠⬜⁠⬜⁠⬜⁠⬜⁠⬜
- `README.md`<br>5 changed · 7% of PR · +4 / −1<br>🟩⁠⬜⁠⬜⁠⬜⁠⬜⁠⬜⁠⬜⁠⬜⁠⬜⁠⬜

🟩 added · 🟥 removed · ⬜ the rest of the PR

<sub>Changed lines = additions + deletions. Shares use the total changed lines in the PR.</sub>

<details><summary>Evidence</summary>

- [ci](https://github.com/khmoiz/loopview/actions/runs/1) · success

</details>

<sub>Regenerated · 2026-12-01 12:30 UTC · head `1234567`</sub>
