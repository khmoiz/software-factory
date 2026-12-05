#!/usr/bin/env python3
"""Build the "Where to look" map for a worker or reviewer brief from graphify and base, not from memory.

  python3 brief_map.py --repo-dir ~/Desktop/personal_coding/loopview \
      --sym RateLimits --sym watch::run --topic ratelimit --out ~/.hermes/cache/scratch/map-<ticket>.md

Per symbol: `graphify query "<sym>"` (definitions), `base ast query --calls <sym>` (callers), and a
`grep -n "<name>("` cross-check, because base misses Rust calls written `module::fn(...)` inside closures.
Per topic: `base decision search --keyword <topic>` (the why behind earlier rulings).
The map is locations only, deduplicated, at most 15 lines (#63), plus at most 3 decisions per topic.
It never copies source lines, so no string from the code reaches a brief. A tool that fails, times out
or finds nothing counts as empty. Exits 1 when every source is empty, so no brief ships without a map.
Run it as a plain terminal command (no execute_code).
"""

import argparse
import os
import re
import subprocess

MAX_LOCATIONS = 15
MAX_DECISIONS = 3


def run(cmd, cwd):
    """Tool output lines, or [] when the tool is missing, fails or times out."""
    try:
        r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=60)
    except (subprocess.TimeoutExpired, FileNotFoundError, OSError):
        return []
    if r.returncode != 0:
        return []
    return [ln for ln in r.stdout.splitlines() if ln.strip()]


def graphify_locations(lines):
    """`NODE name [src=path loc=L12 ...]` -> `path:12 name`."""
    out = []
    for ln in lines:
        m = re.match(r"NODE (.+?) \[src=(\S+) loc=L(\d+)", ln)
        if m:
            out.append(f"{m.group(2)}:{m.group(3)} {m.group(1)}")
    return out


def base_callers(lines, repo):
    """`    path → caller()` lines under `called_by:` -> `path:line caller() calls it`.

    base gives no line number, so take the line where the caller is defined in that file.
    A caller whose definition cannot be found is dropped: every map entry is file:line (#63).
    """
    out = []
    for ln in lines:
        m = re.match(r"\s+(\S+)\s+→\s+(\S+)", ln)
        if not m:
            continue
        path, caller = m.group(1), m.group(2)
        fname = caller.lstrip(".").removesuffix("()")
        want = re.compile(rf"\b(fn|def)\s+{re.escape(fname)}\b")
        try:
            with open(os.path.join(repo, path), errors="replace") as f:
                line = next((i for i, text in enumerate(f, 1) if want.search(text)), None)
        except OSError:
            line = None
        if line:
            out.append(f"{path}:{line} {caller} calls it")
    return out


def grep_sites(lines, name):
    """`path:line:text` -> `path:line <name>( call` (the source text is dropped on purpose)."""
    out = []
    for ln in lines:
        m = re.match(r"([^:]+):(\d+):", ln)
        if m:
            out.append(f"{m.group(1)}:{m.group(2)} {name}( call")
    return out


def decisions(lines):
    rows = []
    for ln in lines:
        if not ln.startswith("|") or re.match(r"\|\s*-+", ln) or re.match(r"\|\s*decision\s*\|", ln):
            continue
        rows.append(ln.split("|")[1].strip()[:300])
    return rows[:MAX_DECISIONS]


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--repo-dir", required=True)
    p.add_argument("--sym", action="append", default=[], help="symbol or file, e.g. RateLimits or src/watch.rs")
    p.add_argument("--topic", action="append", default=[], help="decision keyword: one plain word")
    p.add_argument("--out", required=True)
    p.add_argument("--budget", default="900", help="graphify token budget per symbol")
    a = p.parse_args()
    d = os.path.expanduser(a.repo_dir)
    if not a.sym and not a.topic:
        p.error("give at least one --sym or --topic")
    locs, seen, hits, dropped = [], set(), 0, 0
    # Each symbol gets its own share of the cap, so one busy name cannot crowd out the rest.
    share = max(3, MAX_LOCATIONS // max(1, len(a.sym)))
    for s in a.sym:
        name = s.split("::")[-1].removesuffix("()")
        g = graphify_locations(run(["graphify", "query", s, "--budget", a.budget], d))
        c = base_callers(run(["base", "ast", "query", "--calls", name], d), d)
        # Only existing folders: GNU grep exits 2 on a missing one, even when it found matches.
        roots = [r for r in ("src", "tests", "scripts") if os.path.isdir(os.path.join(d, r))]
        greps = run(["grep", "-rn", "--include=*.rs", "--include=*.py", f"{name}(", *roots], d) if roots else []
        # Standard-library calls with the same name (`fs::read_dir(`) are not this symbol.
        gr = grep_sites([ln for ln in greps if f"fs::{name}(" not in ln and f"os.{name}(" not in ln], name)
        if g or c or gr:
            hits += 1
        # Definitions first, then callers base found, then call sites only grep found.
        taken = 0
        for loc in g[:3] + c + gr:
            if loc in seen:
                continue
            seen.add(loc)
            if taken < share:
                locs.append(loc)
                taken += 1
            else:
                dropped += 1
    dec_parts = []
    for t in a.topic:
        rows = decisions(run(["base", "decision", "search", "--keyword", t], d))
        if rows:
            hits += 1
            dec_parts.append(f"Decisions on `{t}`:\n" + "\n".join(f"- {r}" for r in rows))
    cut = len(locs) - MAX_LOCATIONS + dropped
    parts = ["## Where to look (brief_map.py: graphify, base and a grep cross-check)"]
    if locs:
        more = f"\n({cut} more locations cut)" if cut > 0 else ""
        parts.append("```\n" + "\n".join(locs[:MAX_LOCATIONS]) + "\n```" + more)
    parts += dec_parts
    parts.append(
        "Before you change or review a shared function, run `base ast query --calls <name>` and "
        '`grep -rn "<name>(" src tests`, and name the callers you checked in your report or comment.\n'
        "Report one line: did this map save you searching (yes/no, why)?"
    )
    out = os.path.expanduser(a.out)
    with open(out, "w") as f:
        f.write("\n\n".join(parts) + "\n")
    shown = min(len(locs), MAX_LOCATIONS)
    print(out, "|", shown, "locations |", hits, "of", len(a.sym) + len(a.topic), "sources found")
    if hits == 0:
        raise SystemExit("brief_map: every source came back empty; fix the symbols or topics before briefing")


if __name__ == "__main__":
    main()
