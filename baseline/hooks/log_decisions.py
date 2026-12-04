#!/usr/bin/env python3
"""Log the `Decision:` trailers of commits to base. Run by the post-commit and post-merge refresh.

Usage: log_decisions.py <git log rev args>   e.g. HEAD   or   ORIG_HEAD..HEAD
Trailers: Decision: <domain>.<slug>: <decision>, Rationale: <why>, Supersedes: <domain>.<slug> (optional).
Each sha is logged once: a seen-list in the git common dir. Skips with one line when base is missing.
Stdlib only. Argv lists only: no shell.
"""

import os
import re
import shutil
import subprocess
import sys

SEEN = "decisions-logged"
TRAILER = re.compile(r"^(Decision|Rationale|Supersedes): (.+?)\s*$", re.M)


def parse_decision(body):
    """The decision in a commit message, or None. Decision '<domain>.<slug>: <text>' becomes domain + '<slug>: <text>' (base's --domain is not repeated). No Rationale: 'none given'."""
    found = dict(TRAILER.findall(body))
    value = found.get("Decision", "")
    head, sep, text = value.partition(": ")
    domain, dot, slug = head.partition(".")
    if not (sep and dot and domain and slug and text):
        return None
    out = {"domain": domain, "decision": f"{slug}: {text}", "rationale": found.get("Rationale", "none given")}
    if "Supersedes" in found:
        out["supersedes"] = found["Supersedes"]
    return out


def seen_path():
    proc = subprocess.run(
        ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"], capture_output=True, text=True, check=False
    )
    return os.path.join(proc.stdout.strip(), SEEN)


def main(rev_args):
    if shutil.which("base") is None:
        print("log_decisions: base not on PATH; skipped")
        return 0
    if not rev_args:
        print("log_decisions: usage: log_decisions.py <git log rev args>")
        return 0
    log = subprocess.run(
        ["git", "log", "--format=%H%x1f%B%x1e", *rev_args], capture_output=True, text=True, check=False
    )
    if log.returncode != 0:
        print(f"log_decisions: git log failed: {log.stderr.strip()}")
        return 0
    path = seen_path()
    seen = set()
    if os.path.isfile(path):
        with open(path) as fh:
            seen = set(fh.read().split())
    for record in log.stdout.split("\x1e"):
        sha, _, body = record.strip("\n").partition("\x1f")
        sha = sha.strip()
        decision = parse_decision(body) if sha and sha not in seen else None
        if decision is None:
            continue
        argv = ["base", "decision", "log", "--domain", decision["domain"], "--decision", decision["decision"]]
        argv += ["--rationale", decision["rationale"]]
        if "supersedes" in decision:
            argv += ["--supersedes", decision["supersedes"]]
        proc = subprocess.run(argv, capture_output=True, text=True, check=False)
        if proc.returncode != 0:
            print(f"log_decisions: {sha[:12]} not logged: {(proc.stderr or proc.stdout).strip()[-300:]}")
            continue
        with open(path, "a") as fh:
            fh.write(sha + "\n")
        seen.add(sha)
        print(f"log_decisions: {sha[:12]} logged to {decision['domain']}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
