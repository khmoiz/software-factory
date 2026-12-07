#!/usr/bin/env python3
"""Fill templates/reviewer-brief.md once per role and write rb-<role>-<pr><suffix>.md files.

Run as a plain terminal command (no execute_code, no heredoc, no python -c), so it needs no
approval prompt while the owner is away:

  python3 fill_briefs.py --repo O/R --pr 189 --issue 174 --round "Round 1 (head abc1234). ..." \
      --role "security=Security=<focus>" --role "software-dev=Software dev=<focus>" [--suffix r2] \
      --map-file <brief_map.py output> | --no-map "<reason>"  [--append-file notes.md]

Prints each written path and its first line, so the dispatch call can follow in the next turn.
"""

import argparse
import os
import re
import subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
TEMPLATE = os.path.join(HERE, "..", "templates", "reviewer-brief.md")


def out_dir():
    """Scratch folder for briefs. Read at call time so HOME changes apply."""
    return os.path.expanduser("~/.hermes/cache/scratch")


CODE_EXT = (".rs", ".py", ".sh", ".bash", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".go")
# Usage card under every map: agents read it, so they never run `graphify --help`. Max 8 lines.
USAGE_CARD = """## Graphify: when to use it (do not run --help)
- Structure and neighbours: `graphify explain "<file>::<sym>"`.
- Callers: `graphify query "what calls <sym>?" --context call`, then grep to cross-check.
- Calls written `module::fn(` and consts: use grep only. Graphify misses them.
- Exit 3: the name is ambiguous. Retry with `<file>::<sym>` from the list.
- Exit 4: no graph match. Use grep only.
- `stale graph: use grep` in the map: the graph is older than HEAD. Trust grep only."""


def code_files(paths: list[str]) -> list[str]:
    """Return the paths that are code, by file extension only (any directory)."""
    return [p for p in paths if p.endswith(CODE_EXT)]


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--repo", required=True)
    p.add_argument("--pr", required=True)
    p.add_argument("--issue", required=True)
    p.add_argument("--round", required=True, help="round line: head sha, rulings, posting rule")
    p.add_argument("--role", action="append", required=True, help="key=Display name=focus")
    p.add_argument("--suffix", default="", help="per-round name part, e.g. r2")
    p.add_argument("--append-file", help="text appended to every brief (draft release notes)")
    p.add_argument("--map-file", help="brief_map.py output: graphify + base 'Where to look' map (required)")
    p.add_argument("--no-map", help="reason this brief needs no code map (docs/pin-only PR)")
    a = p.parse_args()
    # The owner rule is to READ graphify and base, not only keep them fresh: no map, no brief.
    if not a.map_file and not a.no_map:
        p.error("run brief_map.py first and pass --map-file, or pass --no-map '<reason>'")
    if a.no_map:
        # --no-map was used on every code PR of a whole release. Refuse it when the PR changes code.
        try:
            r = subprocess.run(
                ["gh", "pr", "diff", a.pr, "-R", a.repo, "--name-only"],
                capture_output=True,
                text=True,
                check=True,
            )
        except (OSError, subprocess.CalledProcessError) as e:
            # gh's stderr (first line) says why: not logged in, no such repo, network.
            err = (getattr(e, "stderr", None) or str(e)).strip()
            first = err.splitlines()[0] if err else "no output"
            p.error(f"--no-map needs the PR file list, and gh failed: {first}")
        code = code_files(r.stdout.split())
        if code:
            p.error(f"--no-map refused: PR touches code ({', '.join(code[:5])}). Run brief_map.py and pass --map-file")
    body = open(TEMPLATE).read().split("<!--")[0]
    extra = open(a.append_file).read() if a.append_file else ""
    cmap = open(a.map_file).read() if a.map_file else f"No code map: {a.no_map}\n"
    for spec in a.role:
        key, name, focus = spec.split("=", 2)
        s = body.format(
            repo=a.repo, pr=a.pr, issue=a.issue, role=key, role_name=name, role_focus=focus, round_line=a.round
        )
        s = re.sub(r"Built clone: .*?Do not edit it\. ", "", s)
        s += "\n\n" + cmap.rstrip("\n") + "\n\n" + USAGE_CARD + "\n"
        if extra:
            s += "\n\n## Appended for review\n\n" + extra
        path = os.path.join(out_dir(), f"rb-{key}-{a.pr}{a.suffix}.md")
        with open(path, "w") as f:
            f.write(s)
        print(path, "|", s.splitlines()[0][:80])


if __name__ == "__main__":
    main()
