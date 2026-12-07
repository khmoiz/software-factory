# Replay set

Replay set v2 measures how many known bugs a reviewer brief catches. It also measures false CHANGES on clean PRs.

## Problem

The first-pass rate can go up when reviews get weaker. Reviewers already missed real bugs, for example the old schema on loopview PR 405. Nothing counted escaped defects or false CHANGES.

## Change

- `cases.json`: 11 known-bug PRs and 5 clean PRs. Each case has the repo, the PR, the pre-fix head sha, the base sha, the role, the known bug and a `match` regex. The reviewer never sees the bug or the regex.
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
| software-factory-113 | e721926 | CHANGES | git patch-id --stable ignores whitespace, a re-indent keeps the PASS |
| software-factory-104 | 06d6194 | CHANGES | pr-body caller job lacks issues: read, startup_failure |
| software-factory-117 | b4518b4 | CHANGES | schema requires the new fields, older records fail |
| software-factory-118 | a02ff58 | CHANGES | scorer counts any line that names Blocker |
| loopview-414 | e404f26 | CHANGES | issues: read at the wrong indent, invalid YAML |
| loopview-411-mcp | ea91d3d | CHANGES | MCP health uses the FLOOR constant, not the metrics floor |
| software-factory-112 | 85f1376 | PASS | clean (all roles PASS in round 1) |
| software-factory-115 | 9bc6a40 | PASS | clean (all roles PASS in round 1) |
| software-factory-103 | ec81006 | PASS | clean (all roles PASS in round 1) |

v2 adds 6 bug cases and 3 clean cases. One case now moves the catch rate by about 9 points, not 20. monk #28 is not a clean case: its verdict record has `first_pass: false`.

## Use

```
python3 features/replay-set/replay.py --brief HEAD --against 9261675
python3 features/replay-set/replay.py --brief 9261675 --case loopview-405
```

`--brief` is a software-factory git ref. Ref 9261675 is the brief before the run-proof rule (6584717).

## Tests

`python3 -m unittest discover features/replay-set` (sandbox home, a fake reviewer, no model call).
