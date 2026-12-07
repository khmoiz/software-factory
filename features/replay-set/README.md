# Replay set

Replay set v1 measures how many known bugs a reviewer brief catches. It also measures false CHANGES on clean PRs.

## Problem

The first-pass rate can go up when reviews get weaker. Reviewers already missed real bugs, for example the old schema on loopview PR 405. Nothing counted escaped defects or false CHANGES.

## Change

- `cases.json`: 5 known-bug PRs and 2 clean PRs. Each case has the repo, the PR, the pre-fix head sha, the base sha, the role, the known bug and a `match` regex. The reviewer never sees the bug or the regex.
- `replay.py`: for one brief version, it fills a blind brief per case and runs one reviewer per case with `hermes chat --oneshot` on a cheap model (`REPLAY_MODEL`, default `claude-haiku-4-5`). It prints the catch rate, the false CHANGES rate and the cost.
- Blind: the checkout fetches only the head and base commits. The brief gives the diff file and the ticket body. It gives no PR thread, no review comment and no later commit. gh gets no token, so the reviewer cannot read the thread or post.
- Catch: the verdict is CHANGES and one `Blocker:` line matches the case regex.
- Cache: one raw answer per brief version (the template blob sha), model and case, under `~/.cache/software-factory/replay/`. The score is computed at print time, so a scorer fix applies to cached runs. Score-only entries are misses. Model-less entries from the first run are read only for the default model. A rerun of a brief costs nothing.
- Rerun rule (`--against <old ref>`): a bug case that the old arm caught and the new arm missed runs 2 more times. 2 misses in 3 print `STOP` and exit 1. Add each escaped defect as a new case, up to 10.

## Cases

| Case | Head | Expected | Known bug |
|---|---|---|---|
| loopview-405 | d5cf5c8 | CHANGES | old messages table without tool_name fails |
| software-factory-95 | a80876d | CHANGES | right printed count, stored records lack first pass |
| loopview-411 | 2af2f39 | CHANGES | records without first_pass skipped with no count |
| software-factory-33 | a681363 | CHANGES | os.system rm -rf and `rm file -r` pass the guard |
| software-factory-62 | 71f5a7b | CHANGES | `-F=good.md` keeps the equals sign, bare pushd |
| software-factory-93 | fa63eba | PASS | clean |
| loopview-407 | e1cd282 | PASS | clean |

## Use

```
python3 features/replay-set/replay.py --brief HEAD --against 9261675
python3 features/replay-set/replay.py --brief 9261675 --case loopview-405
```

`--brief` is a software-factory git ref. Ref 9261675 is the brief before the run-proof rule (6584717).

## Tests

`python3 -m unittest discover features/replay-set` (sandbox home, a fake reviewer, no model call).
