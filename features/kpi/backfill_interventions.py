"""Backfill intervention comments from DECISIONS-AWAY.md. Dry run by default; --post runs intervene.sh.

Usage: backfill_interventions.py [DECISIONS.md] [--post]
A line counts when it names exactly one PR number. Repo: the known repo word before `#N`, else software-factory.
"""

import os
import re
import subprocess
import sys

DEFAULT = os.path.expanduser("~/hermes-outputs/DECISIONS-AWAY.md")
OWNER = "khmoiz"
KNOWN_REPOS = {"software-factory", "loopview", "monk", "job-hunter"}
PR_RE = re.compile(r"(?:\b([a-z][\w-]*)\s+)?#(\d+)\b")
# Checked in this order: the first matching kind wins for one line. A negated word ("not override") does not count.
KIND_RES = [
    ("fix", re.compile(r"\borchestrator (fix|fixed)\b|\bfixed by (the )?orchestrator\b", re.I)),
    ("rereview", re.compile(r"(?<!no )(?<!not )\bre-?review|\bfinal\b[^.|]{0,40}\bcheck\b", re.I)),
    ("hand-merge", re.compile(r"\bby hand\b|\bhand[- ]merge", re.I)),
    ("override", re.compile(r"(?<!not )\boverride", re.I)),
]
INTERVENE = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "..", "agent-review-gate", "scripts", "intervene.sh"
)


def plan(text):
    """(repo, pr, kind, reason) for each line that names one PR and one intervention kind."""
    out = []
    for line in text.splitlines():
        refs = PR_RE.findall(line)
        if len({num for _, num in refs}) != 1:
            continue
        kind = next((k for k, rx in KIND_RES if rx.search(line)), None)
        if not kind:
            continue
        word, pr = refs[0]
        repo = word if word in KNOWN_REPOS else "software-factory"
        reason = " ".join(line.split("|")[1:2]).strip() or line.strip()
        out.append((f"{OWNER}/{repo}", pr, kind, reason[:200]))
    return out


def main(argv):
    post = "--post" in argv
    paths = [a for a in argv if a != "--post"]
    with open(paths[0] if paths else DEFAULT, encoding="utf-8") as fh:
        rows = plan(fh.read())
    for repo, pr, kind, reason in rows:
        print(f"{repo} #{pr}: Orchestrator: intervention {kind}: {reason}")
        if post:
            subprocess.run(["bash", INTERVENE, repo, pr, kind, reason], check=True)
    print(f"{'posted' if post else 'dry run'}: {len(rows)} intervention line(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
