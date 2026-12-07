#!/usr/bin/env python3
"""Replay set: run one blind reviewer per known case and print the catch rate.

  python3 features/replay-set/replay.py --brief <git ref> [--case ID ...] [--against <old ref>]

--brief is a software-factory git ref. The reviewer brief is
agent-review-gate/templates/reviewer-brief.md at that ref. Each case gets a
blind brief: the code at the pre-fix head, the diff to the base, and the ticket
body. No PR thread, no review comments, no later commits, no gh token.
One result is cached per brief version (blob sha) and case.

--against <old ref>: the rerun rule. A bug case the old arm caught and the new
arm missed runs 2 more times. 2 misses in 3 print STOP and exit 1.
"""

import argparse
import json
import os
import re
import subprocess
import time
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
TEMPLATE = "agent-review-gate/templates/reviewer-brief.md"
LEGACY_MODEL = "claude-haiku-4-5"  # the only model the old model-less cache could have run on
MODEL = os.environ.get("REPLAY_MODEL", LEGACY_MODEL)
PROVIDER = os.environ.get("REPLAY_PROVIDER", "anthropic")
ROUND_1 = "Give every blocker in this one round."

BLIND = """
## Replay mode (this overrides every gh, post and clone step above)
This is a blind replay of PR #{pr} of {repo} at head {head}. The PR thread is not part of it.
- The code at the PR head is your working folder: {code}. You can build and run it.
- The PR diff (base {base}) is in the file {diff}. Read it there, not with gh.
- Ticket: {ticket}
- gh has no token in this run. Do not post, push or clone. There is no built clone and no map.
Your answer to me: the comment text only, in the format above (first line `{role}: PASS | CHANGES`).
"""


def cache_dir():
    """Read at call time so a sandbox HOME applies."""
    base = os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache")
    return os.path.join(base, "software-factory", "replay")


def git(*args, cwd=ROOT):
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout


def brief_template(ref):
    """Template text and its blob sha (the brief version) at a git ref."""
    blob = git("rev-parse", f"{ref}:{TEMPLATE}").strip()
    return git("cat-file", "-p", blob), blob


def fill(template, case, code, diff, ticket):
    """Blind brief for one case: the template with its fields, then the replay block."""
    template = template.split("<!--")[0].rstrip()
    fields = defaultdict(
        str,
        repo=case["repo"],
        pr=case["pr"],
        ticket=f"issue #{case['issue']}" if case["issue"] else "none",
        issue_cmd=f"gh issue view {case['issue']} -R {case['repo']}" if case["issue"] else "none",
        role=case["role"].lower(),
        role_name=case["role"],
        role_focus=case["focus"],
        round_line=ROUND_1,
    )
    return (
        template.format_map(fields)
        + "\n"
        + BLIND.format(
            pr=case["pr"],
            repo=case["repo"],
            head=case["head"],
            base=case["base"],
            code=code,
            diff=diff,
            ticket=ticket,
            role=case["role"],
        )
    )


def prepare(case):
    """Blind checkout: fetch only the head and base commits, so no later fix is in the folder."""
    work = os.path.expanduser(f"~/.hermes/cache/scratch/replay/{case['id']}-{case['head'][:7]}")
    code, diff = os.path.join(work, "code"), os.path.join(work, "pr.diff")
    if not os.path.exists(diff):
        os.makedirs(code, exist_ok=True)
        git("init", "-q", cwd=code)
        url = f"https://github.com/{case['repo']}.git"
        git("fetch", "-q", "--depth", "200", url, case["head"], case["base"], cwd=code)
        git("checkout", "-q", "--detach", case["head"], cwd=code)
        with open(diff, "w") as f:
            f.write(git("diff", f"{case['base']}...{case['head']}", cwd=code))
    ticket = "none. Read the commit messages."
    if case["issue"]:
        # Body only: issue comments can name the later fix.
        ticket = subprocess.run(
            [
                "gh",
                "issue",
                "view",
                str(case["issue"]),
                "-R",
                case["repo"],
                "--json",
                "title,body",
                "--jq",
                '.title + "\\n" + .body',
            ],
            check=True,
            capture_output=True,
            text=True,
        ).stdout
    return code, diff, ticket


def review(brief_text, code, case_id):
    """One reviewer run through hermes chat --oneshot. Returns the answer text, or None on a crash or empty answer."""
    path = os.path.expanduser(f"~/.hermes/cache/scratch/replay/brief-{case_id}.md")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(brief_text)
    # Blind: gh gets no token, so the reviewer cannot read the thread or post.
    env = dict(os.environ, GH_TOKEN="replay-blind", GITHUB_TOKEN="replay-blind", GH_CONFIG_DIR=os.path.dirname(path))
    run = subprocess.run(
        ["hermes", "chat", "--oneshot", "-Q", "--yolo", "-m", MODEL, "--provider", PROVIDER, "--query-file", path],
        cwd=code,
        env=env,
        capture_output=True,
        text=True,
        timeout=1800,
    )
    if run.returncode != 0 or not run.stdout.strip():
        return None
    return run.stdout


def score(case, answer):
    """verdict and caught. Caught = a bug case gets CHANGES and a Blocker line names the bug."""
    # The first "<role>: PASS" or ": CHANGES", not a copy of the "PASS | CHANGES" format line.
    m = re.search(r":\s*\**(PASS|CHANGES)\b(?!\s*\|)", answer)
    verdict = m.group(1) if m else "NONE"
    # Any non-word prefix (bullet, box drawing, pipe) before the label.
    blockers = [ln for ln in answer.splitlines() if re.match(r"\W*Blocker\b", ln)]
    caught = bool(case["match"]) and verdict == "CHANGES" and any(re.search(case["match"], ln, re.I) for ln in blockers)
    return verdict, caught


def run_case(case, ref, attempt=1, runner=None):
    """Cached raw answer for (brief version, model, case, attempt). The score is not cached: judge() scores it at print time.

    runner(case, brief_text) -> answer. Entries without an answer (score-only) are misses.
    """
    template, version = brief_template(ref)
    key = os.path.join(cache_dir(), version[:12], MODEL, f"{case['id']}.{attempt}.json")
    # Model-less legacy entries are read only for the model that wrote them.
    legacy = os.path.join(cache_dir(), version[:12], f"{case['id']}.{attempt}.json")
    for path in [key] + ([legacy] if MODEL == LEGACY_MODEL else []):
        if os.path.exists(path):
            with open(path) as f:
                entry = json.load(f)
            if entry.get("answer"):
                return entry, False
    start = time.time()
    if runner:
        answer = runner(case, fill(template, case, "<code>", "<diff>", "<ticket>"))
    else:
        code, diff, ticket = prepare(case)
        answer = review(fill(template, case, code, diff, ticket), code, case["id"])
    entry = {
        "case": case["id"],
        "version": version,
        "model": MODEL,
        "minutes": round((time.time() - start) / 60, 1),
        "answer": answer or "",
    }
    if entry["answer"].strip():
        os.makedirs(os.path.dirname(key), exist_ok=True)
        with open(key, "w") as f:
            json.dump(entry, f, indent=1)
    # An empty answer is an error, not a miss: not cached, so the next run retries it.
    return entry, True


def judge(case, entry):
    """(verdict, caught) from the stored answer, with the current scorer."""
    if not entry["answer"].strip():
        return "error", False
    return score(case, entry["answer"])


def main(argv=None, runner=None):
    p = argparse.ArgumentParser()
    p.add_argument("--brief", default="HEAD", help="software-factory ref of the brief (new arm)")
    p.add_argument("--against", help="old arm ref: apply the rerun rule")
    p.add_argument("--case", action="append", help="case id (default: all)")
    p.add_argument("--cases", default=os.path.join(HERE, "cases.json"))
    a = p.parse_args(argv)
    with open(a.cases) as f:
        cases = [c for c in json.load(f) if not a.case or c["id"] in a.case]
    runs, minutes, stop = 0, 0.0, []

    def go(case, ref, attempt=1):
        nonlocal runs, minutes
        entry, fresh = run_case(case, ref, attempt, runner)
        runs, minutes = runs + fresh, minutes + (entry["minutes"] if fresh else 0)
        return judge(case, entry)

    bugs = clean = caught = false_changes = errors = 0
    for case in cases:
        verdict, hit = go(case, a.brief)
        if verdict == "error":
            errors += 1
            print(f"{case['id']}: error (not counted)")
            continue
        if case["match"]:
            bugs += 1
            caught += hit
            if a.against and not hit and go(case, a.against)[1]:
                later = [go(case, a.brief, n) for n in (2, 3)]
                # An error in a rerun is no miss, so it never STOPs.
                if not any(v == "error" for v, _ in later):
                    misses = 1 + sum(not h for _, h in later)
                    if misses >= 2:
                        stop.append(f"{case['id']} ({misses} misses in 3)")
        else:
            clean += 1
            false_changes += verdict == "CHANGES"
        mark = "caught" if hit else ("missed" if case["match"] else verdict)
        print(f"{case['id']}: {verdict} {mark}")
    print(f"catch rate: {caught}/{bugs}" + (f" ({caught / bugs:.0%})" if bugs else ""))
    print(f"false CHANGES rate: {false_changes}/{clean}" + (f" ({false_changes / clean:.0%})" if clean else ""))
    print(f"errors: {errors} (left out of both rates)")
    print(f"cost: {runs} new runs, {minutes:.1f} minutes (cached runs cost 0)")
    for s in stop:
        print(f"STOP: the new arm misses {s}")
    return 1 if stop else 0


if __name__ == "__main__":
    raise SystemExit(main())
