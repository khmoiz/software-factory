#!/usr/bin/env python3
"""Merge PRs in order once their REQUIRED checks pass and the review gate passes.

Usage:
  merge_when_green.py [--minutes 120] [--gate <factory>/agent-review-gate/scripts/gate.py]
                      owner/repo#N=<squash subject> [owner/repo#M=<subject> ...]

Run it from the repo's main worktree parent or anywhere: it reads `.github/review-rules.toml`
from the local clone given by --clone owner/repo=<path> (default ~/Desktop/personal_coding/<repo>).
PRs are handled in the order given: a PR is merged only after every earlier PR in the list
is merged; a BEHIND PR gets `gh pr update-branch` first. Prints one line per PR. Exit 1 if any
PR did not merge.

Why the protection lookup: `gh pr checks --required` lists only checks that EXIST on the head.
When workflows never start (GitHub Actions incident, dropped PR events), it shows just the
status contexts that did report, all green, while the merge stays BLOCKED.
"""

import argparse
import base64
import importlib.util
import json
import os
import re
import subprocess
import sys
import time

# cancelled is not here: a workflow concurrency group cancels the older run when a new comment or push starts one,
# so a cancelled run means superseded, not failed. A required check left only cancelled stays `wait` (not in GOOD).
BAD = {"failure", "error", "timed_out", "action_required"}
GOOD = {"success", "skipped", "neutral"}
SETTINGS = ".github/settings.yml"


def gh(*args):
    r = subprocess.run(["gh", *args], capture_output=True, text=True)
    return r.returncode, (r.stdout + r.stderr).strip()


def settings_contexts(text):
    """(names, ok): the `contexts:` names under every required_status_checks key of a settings.yml, read with PyYAML.

    Fails closed: no PyYAML, a text that yaml.safe_load refuses (bad YAML, two documents, a tag), or a
    required_status_checks that is not null or a mapping of only `strict` and a `contexts` list of strings (a `checks`
    form, or no `contexts`, gives ok False). No such key, or a null value, gives ([], True).
    shortcut: one safe_load walk of every mapping and list, no GitHub-specific rules: upgrade if settings.yml needs one.
    """
    try:
        import yaml  # PyYAML: pinned in ci.yml, installed locally for this script
    except ImportError:
        return [], False

    class NoDuplicateKeys(yaml.SafeLoader):
        # shortcut: refuses a repeated key in any mapping, as js-yaml (the Settings app) does; PyYAML keeps the last one.
        def construct_mapping(self, node, deep=False):
            keys = [k.value for k, _ in node.value if k.tag != "tag:yaml.org,2002:merge"]
            if len(keys) != len(set(keys)):
                raise yaml.constructor.ConstructorError(None, None, "duplicate key", node.start_mark)
            return super().construct_mapping(node, deep)

    try:
        data = yaml.load(text, Loader=NoDuplicateKeys)  # a SafeLoader subclass: no python/object tags are built
    except Exception:  # any load error is a failure: never a file read as having no checks
        return [], False
    names, seen, stack = [], set(), [data]
    while stack:
        node = stack.pop()
        if not isinstance(node, (dict, list)) or id(node) in seen:  # seen: a YAML alias can make a cycle
            continue
        seen.add(id(node))
        if isinstance(node, list):
            stack.extend(node)
            continue
        for k, v in node.items():
            if k == "required_status_checks" and v is not None:  # null: this block requires nothing
                if not isinstance(v, dict) or not set(v) <= {"strict", "contexts"} or "contexts" not in v:
                    return [], False
                ctx = v["contexts"]
                if not isinstance(ctx, list) or not all(isinstance(n, str) for n in ctx):
                    return [], False
                for n in ctx:
                    if n not in names:
                        names.append(n)
            stack.append(v)
    return names, True


def http_status(text):
    """The HTTP status that gh prints for a failed API call (`HTTP 404`); 0 when there is none (network error)."""
    m = re.search(r"HTTP (\d{3})", text)
    return int(m.group(1)) if m else 0


def required_names(repo, base):
    """(names, source, error): base branch protection's required contexts, else those in .github/settings.yml on base.

    A 404 (not protected) or 403 (plan gives no protection) falls through to settings.yml, where a 404 means no file.
    Any other failure is an error, so the merge stops. A readable settings.yml with no contexts gives source `none`.
    shortcut: settings.yml is read when protection is absent (404, or 403 on a free plan), upgrade if the two diverge."""
    rc, prot = gh("api", f"repos/{repo}/branches/{base}/protection", "--jq", ".required_status_checks.contexts[]")
    if rc == 0:
        names = [n for n in prot.splitlines() if n]
        if names:
            return names, "branch protection", ""
    elif http_status(prot) not in (403, 404):
        return [], "none", "cannot read branch protection"
    rc, enc = gh("api", f"repos/{repo}/contents/.github/settings.yml?ref={base}", "--jq", ".content")
    if rc:
        if http_status(enc) == 404:
            return [], "none", ""
        return [], "none", "cannot read .github/settings.yml"
    names, ok = settings_contexts(base64.b64decode(enc).decode("utf-8", errors="replace"))
    if not ok:
        if importlib.util.find_spec("yaml") is None:
            return [], "none", "PyYAML is not installed"
        return [], "none", "cannot parse .github/settings.yml"
    if names:
        return names, SETTINGS, ""
    return [], "none", ""


def required_state(repo, pr):
    """(state, source, names): state is 'pass', 'wait' or 'fail: <cause>' against the required names."""
    _, meta = gh("pr", "view", str(pr), "-R", repo, "--json", "headRefOid,baseRefName")
    meta = json.loads(meta)
    need, source, err = required_names(repo, meta["baseRefName"])
    if err:
        return f"fail: {err}", source, need  # an unreadable requirement never means "no checks required"
    head = meta["headRefOid"]
    _, runs = gh(
        "api",
        f"repos/{repo}/commits/{head}/check-runs?per_page=100",
        "--jq",
        '.check_runs[]|[.name,(.conclusion//"none")]|@tsv',
    )
    _, stats = gh("api", f"repos/{repo}/commits/{head}/status", "--jq", ".statuses[]|[.context,.state]|@tsv")
    got = {}
    for line in (runs + "\n" + stats).splitlines():
        if "\t" in line:
            name, st = line.split("\t", 1)
            got.setdefault(name, st)  # GitHub lists newest first: a re-run that passed replaces the older failure
    # Any reported check that failed blocks, not only required ones: the all-OS run is dispatched, not required,
    # and a red Windows build once merged unnoticed. A re-run that passed replaces the older failure above.
    bad = sorted(n for n in got if got[n] in BAD)
    if bad:
        return "fail: " + ", ".join(bad), source, need
    if source == SETTINGS:  # a settings context that never reported is a failure, not a wait
        missing = [n for n in need if n not in got]
        if missing:
            return "fail: missing " + ", ".join(missing), source, need
    return ("pass" if all(got.get(n) in GOOD for n in need) else "wait"), source, need


def run_bytes_as_text(cmd):
    """Run cmd and decode its stdout with no newline translation: text mode turns a bare CR into a newline,
    so file content could fake a diff header and hide a line from private_guard."""
    return subprocess.run(cmd, capture_output=True).stdout.decode("utf-8", errors="replace")


def guard_input(diff):
    """Keep diff headers and added lines so private_guard can skip its own files; blank everything else."""
    keep = ("diff --git ", "+++ ", "@@", "+")
    return "\n".join(line if line.startswith(keep) else "" for line in diff.split("\n"))


def latest_decisions(text):
    """Decision blocks from PR comments, keeping only the latest per slug (a ruling restated later replaces it)."""
    pairs, last = {}, None
    for line in (x.strip() for x in text.splitlines()):
        if line.startswith("Decision:"):
            last = line.split(":", 2)[1].strip()
            pairs[last] = [line]
        elif last and line.startswith(("Rationale:", "Supersedes:")):
            pairs[last].append(line)
    return [line for p in pairs.values() for line in p]


assert latest_decisions("Decision: a.x: one\nRationale: r1\nDecision: a.x: two\nRationale: r2\nDecision: b.y: z") == [
    "Decision: a.x: two",
    "Rationale: r2",
    "Decision: b.y: z",
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("prs", nargs="+", help="owner/repo#N=subject")
    ap.add_argument("--minutes", type=int, default=120)
    ap.add_argument(
        "--gate",
        default=os.path.expanduser("~/Desktop/personal_coding/software-factory/agent-review-gate/scripts/gate.py"),
    )
    ap.add_argument("--clone", action="append", default=[], help="owner/repo=<local path>")
    a = ap.parse_args()
    clones = dict(c.split("=", 1) for c in a.clone)
    todo = []
    for spec in a.prs:
        ref, subject = spec.split("=", 1)
        repo, pr = ref.split("#")
        todo.append((repo, int(pr), subject))
    deadline = time.time() + a.minutes * 60
    while todo and time.time() < deadline:
        repo, pr, subject = todo[0]  # strict order: later PRs may depend on earlier merges
        _, mss = gh("pr", "view", str(pr), "-R", repo, "--json", "mergeStateStatus", "--jq", ".mergeStateStatus")
        if mss == "BEHIND":
            print(f"{repo}#{pr} update-branch: {gh('pr', 'update-branch', str(pr), '-R', repo)[1]}", flush=True)
            time.sleep(60)
            continue
        state, source, need = required_state(repo, pr)
        if state == "wait":
            time.sleep(30)
            continue
        print(f"{repo}#{pr} required checks from {source}: {', '.join(need) or 'none'}", flush=True)
        if state != "pass":
            print(f"{repo}#{pr} {state}", flush=True)
            break  # later PRs wait on this one
        cwd = os.path.expanduser(clones.get(repo, f"~/Desktop/personal_coding/{repo.split('/')[1]}"))
        # Real local data (session ids, titles, folders, user, host, emails) must never reach GitHub history.
        diff = run_bytes_as_text(["gh", "pr", "diff", str(pr), "-R", repo])
        pg = subprocess.run(
            ["python3", os.path.join(os.path.dirname(os.path.abspath(__file__)), "private_guard.py"), "-"],
            input=guard_input(diff),
            capture_output=True,
            text=True,
        )
        if pg.returncode:
            print(f"{repo}#{pr} private data: {pg.stdout.strip().splitlines()[:5]}", flush=True)
            break
        extra = ["--require-status", ",".join(need)] if source == SETTINGS else []  # the gate takes a comma list
        g = subprocess.run(
            [
                "python3",
                a.gate,
                str(pr),
                "--repo",
                repo,
                "--rules",
                ".github/review-rules.toml",
                "--roles-only",
                *extra,
            ],
            cwd=cwd,
            capture_output=True,
            text=True,
        )
        if g.returncode:
            print(f"{repo}#{pr} gate: {(g.stdout + g.stderr).strip().splitlines()[-1:]}", flush=True)
            break
        # A squash merge keeps only what we pass: carry `Decision:`/`Rationale:`/`Supersedes:` lines from the
        # PR comments into the body, so the post-merge log-decisions hook logs them to base.
        _, bodies = gh("pr", "view", str(pr), "-R", repo, "--json", "comments", "--jq", ".comments[].body")
        trailers = latest_decisions(bodies)
        _, out = gh(
            "pr",
            "merge",
            str(pr),
            "-R",
            repo,
            "--squash",
            "--subject",
            subject,
            "--body",
            "\n".join(trailers),
            "--delete-branch",
        )
        if trailers:
            print(f"{repo}#{pr} decision lines carried: {len(trailers)}", flush=True)
        _, st = gh("pr", "view", str(pr), "-R", repo, "--json", "state", "--jq", ".state")
        print(f"{repo}#{pr} {st}" + ("" if st == "MERGED" else f": {out.splitlines()[-1:]}"), flush=True)
        if st != "MERGED":
            break
        todo.pop(0)
    for repo, pr, _ in todo:
        print(f"{repo}#{pr} not merged (timeout or an earlier PR stopped the chain)")
    sys.exit(1 if todo else 0)


if __name__ == "__main__":
    main()
