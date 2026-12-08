#!/usr/bin/env python3
"""Build the "Where to look" map for a worker or reviewer brief from graphify, base and grep, not from memory.

  python3 brief_map.py --repo-dir ~/Desktop/personal_coding/loopview \\
      --sym src/ui.rs::cards --sym src/claude.rs::local_zone --topic ratelimit \\
      --out ~/.hermes/cache/scratch/map-<ticket>.md

Freshness first: when graphify-out/graph.json was not built at the repo HEAD, the map says
"stale graph: use grep" and runs no graphify command. Nothing is rebuilt here.
Per symbol, with a fresh graph:
  `graphify explain "<sym>"`: definition, callers and callees. Exit 3 (ambiguous) lists the paths,
  exit 4 (no match) means grep only.
  `graphify query "what calls <name>?" --context call`: call sites as file:line.
Always: `base ast query --calls <name>` and `grep -rn "<name>("` (base misses Rust `module::fn(...)` calls).
A bare generic name (`main`, `new`, `run`) is refused: give `path::name`.
Per topic: `base decision search --keyword <topic>` (the why behind earlier rulings).
The map is locations only, deduplicated by file:line, at most 15 lines (#63), a short "Start here"
block per symbol and at most 3 decisions per topic. It never copies source lines.
A tool that fails, times out or finds nothing counts as empty. Exits 1 when every source is empty.
Run it as a plain terminal command (no execute_code).
"""

import argparse
import json
import os
import re
import subprocess

MAX_LOCATIONS = 15
MAX_DECISIONS = 3
MAX_CONNECTIONS = 4
EXIT_AMBIGUOUS = 3
EXIT_NO_MATCH = 4
# Bare names that match too many sites. Refused unless given as path::name.
GENERIC = frozenset(
    {
        "main",
        "new",
        "run",
        "init",
        "build",
        "default",
        "get",
        "set",
        "open",
        "read",
        "write",
        "update",
        "parse",
        "load",
        "save",
        "start",
        "stop",
        "close",
        "drop",
        "clone",
        "from",
        "into",
        "next",
        "test",
        "name",
        "id",
        "value",
        "data",
        "state",
        "len",
    }
)
EDGE_RE = re.compile(r"EDGE (\S+?) --calls \[[^\]]*\]--> (\S+) at=(\S+?):L?(\d+)$")


def run_rc(cmd, cwd):
    """(exit code, output lines). Code is None when the tool is missing, fails to start or times out."""
    try:
        r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=60)
    except (subprocess.TimeoutExpired, FileNotFoundError, OSError):
        return None, []
    return r.returncode, [ln for ln in r.stdout.splitlines() if ln.strip()]


def run(cmd, cwd):
    """Tool output lines, or [] when the tool is missing, fails or times out."""
    rc, lines = run_rc(cmd, cwd)
    return lines if rc == 0 else []


def graph_state(repo):
    """(fresh, note). Fresh only when graphify-out/graph.json was built at the repo HEAD."""
    try:
        with open(os.path.join(repo, "graphify-out", "graph.json")) as f:
            built = json.load(f).get("built_at_commit", "")
    except (OSError, ValueError, AttributeError):
        return False, "stale graph: use grep (no graphify-out/graph.json)"
    head = next(iter(run(["git", "rev-parse", "HEAD"], repo)), "")
    if not built or not head:
        return False, "stale graph: use grep (cannot compare the graph commit with HEAD)"
    if built != head:
        return False, f"stale graph: use grep (built at {built[:7]}, HEAD is {head[:7]})"
    return True, f"fresh (built at {built[:7]})"


def explain_facts(lines):
    """From `graphify explain`: the definition (path, line) and the call connections.

    A connection is (direction, name, path, line): `<--` is a caller, `-->` is a callee.
    """
    defn, conns = None, []
    for ln in lines:
        m = re.match(r"\s*Source:\s+(\S+)\s+L(\d+)", ln)
        if m and defn is None:
            defn = (m.group(1), m.group(2))
        m = re.match(r"\s*(<--|-->)\s+(\S+)\s+\[calls\].*?\s(\S+):L(\d+)\s*$", ln)
        if m:
            conns.append((m.group(1), m.group(2).lstrip(".").removesuffix("()"), m.group(3), m.group(4)))
    return defn, conns


def query_edges(lines, name):
    """From `graphify query "what calls <name>?" --context call`: (callers, callees) of <name>.

    A caller calls <name> at path:line. A callee is called by <name> at path:line.
    Each item is (name, path, line).
    """
    callers, callees = [], []
    for ln in lines:
        m = EDGE_RE.match(ln)
        if not m:
            continue
        src = m.group(1).lstrip(".").removesuffix("()")
        dst = m.group(2).lstrip(".").removesuffix("()")
        path, line = m.group(3), m.group(4)
        if dst == name:
            callers.append((src, path, line))
        elif src == name:
            callees.append((dst, path, line))
    return callers, callees


def ambiguous_paths(lines):
    """Paths in graphify exit 3 output: `  src/ui.rs` lines, not the indented `    id:` rows."""
    return [m.group(1) for m in (re.match(r"^  (\S+)$", ln) for ln in lines) if m]


BODY_END = re.compile(r"^\}|^(def |class |fn |pub |impl |struct |enum |#)")


def base_callers(lines, repo, name):
    """`    path → caller()` lines under `called_by:` -> (caller, path, line) that grep confirms.

    base matches names loosely: `cards_list_width` shows up as a caller of `cards`. So a caller is
    kept only when its body holds `name(` as a whole identifier (`claude::name(` counts, `my_name(` does not).
    base gives no line number, so the line is where the caller is defined. A caller whose
    definition cannot be found is dropped too: every map entry is file:line (#63).
    """
    out = []
    call = re.compile(rf"(?<!\w){re.escape(name)}\s*\(")
    for ln in lines:
        m = re.match(r"\s+(\S+)\s+→\s+(\S+)", ln)
        if not m:
            continue
        path, caller = m.group(1), m.group(2)
        fname = caller.lstrip(".").removesuffix("()")
        want = re.compile(rf"\b(fn|def)\s+{re.escape(fname)}\b")
        try:
            with open(os.path.join(repo, path), errors="replace") as f:
                src = f.read().splitlines()
        except OSError:
            continue
        i = next((i for i, text in enumerate(src) if want.search(text)), None)
        if i is None:
            continue
        end = next((j for j in range(i + 1, len(src)) if BODY_END.match(src[j])), len(src))
        if any(call.search(text) for text in src[i + 1 : end]):
            out.append((caller, path, str(i + 1)))
    return out


def call_sites(lines, name):
    """grep hits `path:line:text` -> (name, path, line) when the text calls `name(` as a whole identifier.

    grep finds `name(`, `name::` and `.name(`. The Python check then keeps only a whole-identifier call,
    so `cards_list_width(` is not a call of `cards`. The source text is dropped on purpose.
    """
    call = re.compile(rf"(?<![A-Za-z0-9_]){re.escape(name)}\s*\(")
    out = []
    for ln in lines:
        m = re.match(r"([^:]+):(\d+):(.*)", ln)
        if m and call.search(m.group(3)) and not re.search(rf"\b(fn|def)\s+{re.escape(name)}\b", m.group(3)):
            out.append((name, m.group(1), m.group(2)))
    return out


def grouped(rows, label_of):
    """(caller, path, line) rows -> one entry per (path, caller): (path, [lines in order], label)."""
    groups = {}
    for c, p, n in rows:
        ns = groups.setdefault((p, c), [])
        if n not in ns:
            ns.append(n)
    return [(p, ns, label_of(c)) for (p, c), ns in groups.items()]


def decisions(lines):
    rows = []
    for ln in lines:
        if not ln.startswith("|") or re.match(r"\|\s*-+", ln) or re.match(r"\|\s*decision\s*\|", ln):
            continue
        rows.append(ln.split("|")[1].strip()[:300])
    return rows[:MAX_DECISIONS]


def look(sym, repo, fresh):
    """Locations, the Start here lines and whether any source found something, for one --sym.

    A location is (key, text). The key is file:line, used to drop duplicates across sources.
    """
    name = sym.split("::")[-1].removesuffix("()")
    if "::" not in sym and name in GENERIC:
        return [], [f"refused: `{name}` is a generic name, give path::{name}"], False
    start, locs, callers, callees = [], [], [], []
    nexts = [f'graphify explain "{sym}"', f'graphify query "what calls {name}?" --context call']
    if fresh:
        rc, lines = run_rc(["graphify", "explain", sym], repo)
        if rc == EXIT_AMBIGUOUS:
            opts = ", ".join(f"{p}::{name}" for p in ambiguous_paths(lines)) or f"<file>::{name}"
            start.append(f"ambiguous `{name}`: retry with {opts}")
        elif rc == EXIT_NO_MATCH:
            start.append(f"no graph match for `{sym}`: use grep")
        elif rc == 0:
            defn, conns = explain_facts(lines)
            if defn:
                locs.append((defn[0], [defn[1]], f"{name}()"))
            callers += [(c, p, n) for d, c, p, n in conns if d == "<--"]
            # Method calls on std types (`.ok()`) are not this code's callees: skip them.
            callees += [(c, p, n) for d, c, p, n in conns if d == "-->" and not c.startswith(".")]
            start.append(f"explain (trimmed): {lines[0] if lines else 'no output'}")
            start += [f"  <- {c}() at {p}:{n}" for c, p, n in callers[:MAX_CONNECTIONS]]
            if len(callers) > MAX_CONNECTIONS:
                start.append(f"  (+{len(callers) - MAX_CONNECTIONS} more callers: run the explain command)")
        else:
            start.append(f"graphify explain failed: use grep for `{sym}`")
        rc2, qlines = run_rc(["graphify", "query", f"what calls {name}?", "--context", "call"], repo)
        if rc2 == 0:
            q_callers, q_callees = query_edges(qlines, name)
            callers += q_callers
            callees += q_callees
        start.append("next: " + " | ".join(nexts) + f' | grep -rn "{name}("')
    else:
        start.append("stale graph: use grep only (no graphify command runs for this symbol)")
        start.append(f'next: grep -rn "{name}(" src tests')
    # Only existing folders: GNU grep exits 2 on a missing one, even when it found matches.
    roots = [r for r in ("src", "tests", "scripts") if os.path.isdir(os.path.join(repo, r))]
    # A whole-identifier call: `name(`, `name::` or `.name(`. The Python check in call_sites keeps
    # only calls with a `(`, so `claude::name(2)` and `x.name(1)` count and `cards_list_width(` does not.
    pat = rf"(^|[^A-Za-z0-9_]){re.escape(name)}[[:space:]]*(\(|::)"
    greps = run(["grep", "-rnE", "--include=*.rs", "--include=*.py", pat, *roots], repo) if roots else []
    # Standard-library calls with the same name (`fs::read_dir(`) are not this symbol.
    gr = call_sites([ln for ln in greps if f"fs::{name}(" not in ln and f"os.{name}(" not in ln], name)
    base = [
        (c.lstrip(".").removesuffix("()"), p, n)
        for c, p, n in base_callers(run(["base", "ast", "query", "--calls", name], repo), repo, name)
    ]
    # Relevance order: definition, graphify callers, graphify callees, base callers grep confirms
    # (only when graphify did not already name the caller: base gives a definition line, not a call line),
    # then call sites only grep found. Each caller function is one entry with its line numbers.
    graph_callers = {(p, c) for c, p, _ in callers}
    base = [row for row in base if (row[1], row[0]) not in graph_callers]
    locs += grouped(callers, lambda c: f"{c}() calls it")
    locs += grouped(callees, lambda c: f"{name}() calls {c}()")
    locs += grouped(base, lambda c: f"{c}() calls it")
    locs += grouped(gr, lambda _c: f"{name}( call")
    return locs, start, bool(locs)


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--repo-dir", required=True)
    p.add_argument("--sym", action="append", default=[], help="path::name or one name, e.g. src/ui.rs::cards")
    p.add_argument("--topic", action="append", default=[], help="decision keyword: one plain word")
    p.add_argument("--out", required=True)
    a = p.parse_args()
    d = os.path.expanduser(a.repo_dir)
    if not a.sym and not a.topic:
        p.error("give at least one --sym or --topic")
    fresh, graph_note = graph_state(d)
    locs, starts, seen, hits, dropped = [], [], set(), 0, 0
    # Each symbol gets its own share of the cap, so one busy name cannot crowd out the rest.
    share = max(3, MAX_LOCATIONS // max(1, len(a.sym)))
    for s in a.sym:
        sym_locs, sym_start, found = look(s, d, fresh)
        if found:
            hits += 1
        starts.append(f"### Start here: `{s}`\n" + "\n".join(x if x.startswith("  ") else f"- {x}" for x in sym_start))
        taken = 0
        for path, lns, label in sym_locs:
            # A line another source already listed is dropped; the rest of the caller entry stays.
            fresh_lns = [x for x in lns if f"{path}:{x}" not in seen]
            if not fresh_lns:
                continue
            seen.update(f"{path}:{x}" for x in fresh_lns)
            if taken < share:
                locs.append(f"{path}:{','.join(fresh_lns)} {label}")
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
    parts = ["## Where to look (brief_map.py: graphify, base and a grep cross-check)", f"Graph: {graph_note}"]
    if locs:
        more = f"\n({cut} more locations cut)" if cut > 0 else ""
        parts.append("```\n" + "\n".join(locs[:MAX_LOCATIONS]) + "\n```" + more)
    parts += starts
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
