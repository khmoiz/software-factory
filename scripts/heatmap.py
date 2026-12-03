#!/usr/bin/env python3
"""Code heat map for one PR: which files a reviewer should read first, and why.

Run in a clone checked out at the PR head (graphify-out/graph.json is built here if missing):
    heatmap.py --base origin/dev [--out HEATMAP.md] [--top 12]

Heat per file = changed lines + callers of changed code (call graph from `graphify update`, no LLM)
+ tests that exercise changed code + callees the change now relies on.
"""

import argparse
import bisect
import collections
import json
import os
import re
import subprocess
import sys

TEST = re.compile(r"(^|/)(tests?|spec)(/|$)|_test\.|test_")


def sh(*cmd):
    return subprocess.run(cmd, capture_output=True, text=True, check=True).stdout


def changed_lines(base):
    """{file: set(new-side line numbers)} from a zero-context diff of base...HEAD."""
    out, f = collections.defaultdict(set), None
    for line in sh("git", "diff", "--unified=0", "--no-color", f"{base}...HEAD").splitlines():
        if line.startswith("+++ "):
            f = None if line.endswith("/dev/null") else line[6:]
        elif line.startswith("@@") and f:
            m = re.search(r"\+(\d+)(?:,(\d+))?", line)
            start, n = int(m.group(1)), int(m.group(2) or 1)
            out[f].update(range(start, start + max(n, 1)))  # n=0 = pure deletion: mark the line it sat on
    return out


def load_graph():
    if not os.path.exists("graphify-out/graph.json"):
        sh("graphify", "update", ".")
    g = json.load(open("graphify-out/graph.json"))
    nodes = {n["id"]: n for n in g["nodes"] if n.get("file_type") == "code" and n.get("source_file")}
    calls = [(e["source"], e["target"]) for e in g["links"] if e["relation"] in ("calls", "references", "method")]
    return nodes, calls


def line_of(n):
    m = re.match(r"L(\d+)", n.get("source_location") or "")
    return int(m.group(1)) if m else 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", required=True)
    ap.add_argument("--out")
    ap.add_argument("--top", type=int, default=12)
    a = ap.parse_args()

    diff = changed_lines(a.base)
    nodes, calls = load_graph()

    # shortcut: graphify gives start lines only, so a changed line belongs to the nearest definition above it.
    # Upgrade if graphify adds end lines.
    by_file = collections.defaultdict(list)
    for nid, n in nodes.items():
        by_file[n["source_file"]].append((line_of(n), nid))
    hit = collections.Counter()  # node -> changed lines inside it
    for f, lines in diff.items():
        defs = sorted(by_file.get(f, []))
        starts = [s for s, _ in defs]
        for ln in lines:
            i = bisect.bisect_right(starts, ln) - 1
            if i >= 0:
                hit[defs[i][1]] += 1
    changed = set(hit)

    callers, callees = collections.defaultdict(set), collections.defaultdict(set)
    for s, t in calls:
        if s in nodes and t in nodes and s != t:
            if t in changed and s not in changed:
                callers[s].add(t)
            if s in changed and t not in changed:
                callees[t].add(s)

    files = collections.defaultdict(
        lambda: {"lines": 0, "fns": set(), "callers": set(), "tests": set(), "callees": set()}
    )
    for f, lines in diff.items():
        files[f]["lines"] = len(lines)
    for nid in changed:
        files[nodes[nid]["source_file"]]["fns"].add(nodes[nid]["label"])
    for nid, targets in callers.items():
        f = nodes[nid]["source_file"]
        key = "tests" if TEST.search(f) else "callers"
        files[f][key].add(f"{nodes[nid]['label']} -> {', '.join(sorted(nodes[t]['label'] for t in targets))}")
    for nid in callees:
        files[nodes[nid]["source_file"]]["callees"].add(nodes[nid]["label"])

    def heat(v):
        return min(v["lines"], 60) // 3 + 4 * len(v["callers"]) + 2 * len(v["tests"]) + len(v["callees"])

    ranked = sorted(files.items(), key=lambda kv: -heat(kv[1]))
    top = max((heat(v) for _, v in ranked), default=1) or 1
    out = [
        f"# Code heat map (base `{a.base}`, head `{sh('git', 'rev-parse', '--short', 'HEAD').strip()}`)",
        "",
        "Read the hottest files first. Heat = changed lines + callers of changed code (x4) + tests that call it (x2) + code the change now calls.",
        "",
        "| Heat | File | Changed lines | Why |",
        "|---|---|---|---|",
    ]
    for f, v in ranked[: a.top]:
        why = []
        if v["fns"]:
            why.append("changed: " + ", ".join(sorted(v["fns"])[:6]))
        if v["callers"]:
            why.append(f"{len(v['callers'])} caller(s) of changed code")
        if v["tests"]:
            why.append(f"{len(v['tests'])} test(s) call changed code")
        if v["callees"]:
            why.append("called by changed code: " + ", ".join(sorted(v["callees"])[:4]))
        bar = "█" * max(1, round(10 * heat(v) / top))
        out.append(f"| {bar} | `{f}` | {v['lines']} | {'; '.join(why) or '-'} |")
    untested = sorted(
        nodes[n]["label"]
        for n in changed
        if not TEST.search(nodes[n]["source_file"])
        and not any(n in targets for c, targets in callers.items() if TEST.search(nodes[c]["source_file"]))
    )
    out += [
        "",
        "## Changed code with no direct test caller",
        "",
        "Integration tests often reach code through the binary or a caller, so this is a list to check, not a gap by itself.",
        "",
        ", ".join(f"`{x}`" for x in untested) or "None found.",
        "",
        "## Callers of changed code (check these still hold)",
        "",
    ]
    for f, v in ranked:
        for c in sorted(v["callers"]):
            out.append(f"- `{f}`: {c}")
    out += [
        "",
        f"_Graph: graphify AST, {len(nodes)} code nodes. A changed line is mapped to the nearest definition above it. Callers are one hop; a missing edge means graphify did not see the call (macros, trait dispatch)._",
    ]
    text = "\n".join(out) + "\n"
    if a.out:
        open(a.out, "w").write(text)
    sys.stdout.write(text)


if __name__ == "__main__":
    main()
