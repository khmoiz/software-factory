# Verify skill

Each adopted repo has one skill, `skills/verify-<repo>/SKILL.md`. The skill tells an agent how to run the real product and capture proof. Issue #101. The idea comes from pstack `/create-verification-skill`.

## Why

Each agent found out alone how to launch the app, open a page and build fixtures. Evidence from 2026-12-06 and 07:

- loopview PR 405: 3 of 3 reviewers ran the binary, but on the wrong input shapes.
- loopview PR 410: a reviewer used its 2 runs on a setup that opened the wrong page.
- loopview PR 411: the worker unit-tested a TUI panel and did not render it.

## How it works

- `SKILL.md` is the template. It has five steps: launch, health test, drive, evidence, cleanup. Cleanup stops only what the run launched.
- The feature map has one row per feature. A row names how a user gets to it and the exact agent command. It also names the proof, the oldest input shape, the fixture and the source path.
- `verify_drift.py <repo>` reads the feature map of `<repo>/skills/verify-*/SKILL.md`. It exits 1 and prints the first source path that does not exist.
- Hook: `agent-review-gate/templates/reviewer-brief.md` has one line. It tells the reviewer to use the verify skill for the run proof when the repo has one.
- First instance: `skills/verify-loopview/` in the loopview repo.

## How to test

```sh
python3 -m unittest discover features/verify-skill
python3 features/verify-skill/verify_drift.py <loopview checkout>
```

The unit test makes a sandbox repo. A row with a missing path fails, and the error names that path. The second command must print `OK`.

End to end, in a loopview checkout:

```sh
python3 skills/verify-loopview/build_fixtures.py <scratch dir>
python3 skills/verify-loopview/verify.py <scratch dir>
```

## Review record

Review happens on the software-factory PR for #101 and on the loopview PR for the first instance.
