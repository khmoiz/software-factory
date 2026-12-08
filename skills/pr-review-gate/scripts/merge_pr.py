"""Wait for required checks (GitHub Actions degraded: PR events arrive late), then gate and merge."""

import os
import subprocess
import sys
import time

GATE = os.path.expanduser("~/Desktop/personal_coding/software-factory/agent-review-gate/scripts/gate.py")
# usage: merge_pr.py REPO PR "SUBJECT" [AFTER_PR]: wait for AFTER_PR (same repo) to merge, update-branch, then merge
REPO, PR, SUBJECT = sys.argv[1], int(sys.argv[2]), sys.argv[3]
AFTER = sys.argv[4] if len(sys.argv) > 4 else None
DIRS = {
    "khmoiz/loopview": "~/Desktop/personal_coding/loopview",
    "khmoiz/software-factory": "~/Desktop/personal_coding/software-factory",
}
PRS = [(REPO, PR, DIRS[REPO], SUBJECT, "")]


def sh(cmd, cwd=None):
    r = subprocess.run(cmd, shell=True, cwd=cwd, capture_output=True, text=True, executable="/bin/bash")
    return r.returncode, (r.stdout + r.stderr).strip()


def checks(repo, pr):
    """'pass', 'fail: ...' or 'wait'. Uses the branch protection's required names: gh only lists checks that exist."""
    _, need = sh(f"gh api repos/{repo}/branches/main/protection --jq '.required_status_checks.contexts[]'")
    need = set(need.split("\n"))
    _, head = sh(f"gh pr view {pr} -R {repo} --json headRefOid --jq .headRefOid")
    _, runs = sh(
        f"gh api 'repos/{repo}/commits/{head}/check-runs?per_page=100' --jq '.check_runs[]|[.name,(.conclusion//\"none\")]|@tsv'"
    )
    _, stats = sh(f"gh api repos/{repo}/commits/{head}/status --jq '.statuses[]|[.context,.state]|@tsv'")
    got = {}
    for line in (
        runs + "\n" + stats
    ).splitlines():  # GitHub lists newest first: keep the first result per check (a re-run replaces a failure)
        if "\t" in line:
            name, state = line.split("\t", 1)
            got.setdefault(name, state)
    bad = [n for n in need if got.get(n) in ("failure", "error", "cancelled", "timed_out", "action_required")]
    if bad:
        return "fail: " + ", ".join(sorted(bad))
    return "pass" if all(got.get(n) in ("success", "skipped", "neutral") for n in need) else "wait"


deadline = time.time() + 120 * 60
while AFTER and time.time() < deadline and sh(f"gh pr view {AFTER} -R {REPO} --json state --jq .state")[1] != "MERGED":
    time.sleep(30)
_, st = sh(f"gh pr view {PR} -R {REPO} --json mergeStateStatus --jq .mergeStateStatus")
if st == "BEHIND":
    print("update-branch:", sh(f"gh pr update-branch {PR} -R {REPO}")[1])
time.sleep(45)  # let checks for the current head start
todo = list(PRS)
while todo and time.time() < deadline:
    for item in list(todo):
        repo, pr, d, subject, after = item
        d = os.path.expanduser(d)
        if sh(f"gh pr view {pr} -R {repo} --json mergeStateStatus --jq .mergeStateStatus")[1] == "BEHIND":
            print("update-branch:", sh(f"gh pr update-branch {pr} -R {repo}")[1], flush=True)
            continue  # main moved while waiting: checks restart on the new head
        state = checks(repo, pr)
        if state == "wait":
            continue
        todo.remove(item)
        if state != "pass":
            print(f"{repo}#{pr} {state}")
            continue
        code, out = sh(f"python3 {GATE} {pr} --repo {repo} --rules .github/review-rules.toml --roles-only", d)
        if code:
            print(f"{repo}#{pr} gate: {out.splitlines()[-1]}")
            continue
        # carry `Decision:` / `Rationale:` lines from PR comments into the squash body, so the post-merge hook logs them
        _, lines = sh(f"gh pr view {pr} -R {repo} --json comments --jq '.comments[].body'")
        trailers = [ln.strip() for ln in lines.splitlines() if ln.strip().startswith(("Decision:", "Rationale:"))]
        # keep only the latest Decision (and its Rationale) per slug: a ruling can be restated in later comments
        pairs, last = {}, None
        for ln in trailers:
            if ln.startswith("Decision:"):
                last = ln.split(":", 2)[1].strip()
                pairs[last] = [ln]
            elif last:
                pairs[last].append(ln)
        trailers = [ln for p in pairs.values() for ln in p]
        body = os.path.expanduser(f"~/.hermes/cache/scratch/squash-{pr}.txt")
        with open(body, "w") as fh:
            fh.write("\n".join(trailers) + "\n" if trailers else "")
        code, out = sh(
            f'gh pr merge {pr} -R {repo} --squash --subject "{subject}" --body-file {body} --delete-branch', d
        )
        if trailers:
            print(f"{repo}#{pr} trailers: {len(trailers)}")
        _, state = sh(f"gh pr view {pr} -R {repo} --json state --jq .state")
        print(f"{repo}#{pr} {state}" + ("" if state == "MERGED" else f": {out.splitlines()[-1] if out else ''}"))
        if state == "MERGED" and after:
            print(sh(after, d)[1])
    time.sleep(30)
for repo, pr, *_ in todo:
    print(f"{repo}#{pr} timeout: required checks never reported in 120 min")
sys.exit(1 if todo else 0)
