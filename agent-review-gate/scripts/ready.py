#!/usr/bin/env python3
"""Ready check before review round 1 (#170): find the known CHANGES classes before a reviewer does.

Usage: ready.py <owner/repo> <pr> [--worktree PATH]

Checks: the pr-body acceptance check and an issue link, ste-lint on the body (0 hard), the merge-time
private guard on the PR diff, a literal email in an added line, and (with --worktree at the PR head)
that each new test FAILs on the base: the base versions of the changed non-test files go back into a
temp copy, and only the new tests run. A test that ERRORs (a missing name) or passes there is a problem.
Exit 0 ready, 1 not ready. Each problem line names the fix.
"""

import argparse
import contextlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..", "..")
GATE = os.path.join(ROOT, "skills", "pr-review-gate", "scripts")
sys.path[:0] = [GATE, os.path.join(ROOT, "features", "acceptance-checklist")]
import pr_acceptance  # noqa: E402
import private_guard  # noqa: E402
from merge_when_green import guard_input, run_bytes_as_text  # noqa: E402

EMAIL = dict(private_guard.GENERIC)["email"]
TEST_DEF = re.compile(r"^\+\s*def (test_\w+)\s*\(")
RESULT = re.compile(r"^(test_\w+) \(.*\) \.\.\. (ok|FAIL|ERROR|skipped)")
HEADER = re.compile(r"^(FAIL|ERROR): (test_\w+) \(")
NO_MODULE = re.compile(r"No module named '([\w.]+)'")


def gh(*args):
    out = subprocess.run(["gh", *args], capture_output=True, text=True)
    if out.returncode:
        raise SystemExit(
            f"NOT READY gh {' '.join(args[:2])} failed: {out.stderr.strip()}. Fix: check gh auth and the PR number."
        )
    return out.stdout


def added_lines(diff):
    """(path, text) per added line, from the same input the merge-time guard reads; the guard's own files are blank."""
    path, in_hunk = None, False
    for line in private_guard.skip_own_files(guard_input(diff).split("\n")):
        if line.startswith("diff --git "):
            path, in_hunk = line.rsplit(" b/", 1)[-1], False
        elif line.startswith("@@"):
            in_hunk = True
        elif in_hunk and line.startswith("+"):
            yield path, line


def changed_files(diff):
    """{path: 'new'|'changed'} from the diff headers."""
    files, path = {}, None
    for line in diff.split("\n"):
        if line.startswith("diff --git "):
            path = line.rsplit(" b/", 1)[-1]
            files[path] = "changed"
        elif line.startswith("new file mode") and path:
            files[path] = "new"
    return files


def is_test(path):
    """A test file, or a fixture the tests read: both stay at the PR head in the base copy."""
    return (os.path.basename(path).startswith("test_") and path.endswith(".py")) or "/fixtures/" in f"/{path}"


def body_problems(repo, title, body):
    probs = []
    if not list(pr_acceptance.LINK.finditer(pr_acceptance.strip_comments(body))):
        probs.append("pr-body: no issue link. Fix: add `Closes #N` (or `Refs #N`) on its own line.")
    with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False) as f:
        f.write(body)
    out = io.StringIO()
    try:
        with contextlib.redirect_stdout(out):
            rc = pr_acceptance.main([f.name, "--repo", repo, "--title", title])
    finally:
        os.unlink(f.name)
    if rc:
        lines = [ln for ln in out.getvalue().splitlines() if ln.strip()]
        probs += [f"pr-body: {ln.removeprefix('FAIL ')} Fix: edit the body (gh pr edit --body-file)." for ln in lines]
    return probs


def lint_problems(body):
    lint = Path.home() / ".hermes/skills/creative/asd-ste100/scripts/ste-lint.py"
    if not lint.exists():
        print(f"NOTE ste-lint: skipped, {lint} is absent.")
        return []
    res = subprocess.run(["python3", str(lint)], input=body, capture_output=True, text=True)
    if res.returncode == 0:
        return []
    if res.returncode != 1:
        raise SystemExit(f"NOT READY ste-lint: usage error ({res.stderr.strip()}). Fix: check {lint}.")
    first = "; ".join((res.stdout + res.stderr).strip().splitlines()[:3])
    return [
        f"ste-lint: hard findings in the body ({first}). Fix: rewrite those lines or wrap copied text in <!-- ste:off -->."
    ]


def guard_problems(diff):
    pg = subprocess.run(
        ["python3", os.path.join(GATE, "private_guard.py"), "-"],
        input=guard_input(diff),
        capture_output=True,
        text=True,
    )
    if pg.returncode == 0:
        return []
    hits = ", ".join(pg.stdout.strip().splitlines()[:5])
    return [
        f"private guard: {hits} of the diff. Fix: replace the real value with synthetic data; merge_when_green blocks it."
    ]


def email_problems(diff):
    files = sorted(
        {
            p
            for p, ln in added_lines(diff)
            if any(m.group(0) not in private_guard.PUBLIC_ADDRESSES for m in EMAIL.finditer(ln))
        }
    )
    return [
        f"email: literal address in an added line of {p}. Fix: use an address at a reserved domain (.test or .example)."
        for p in files
    ]


def new_tests(diff):
    """{test file: [new test names]}"""
    out = {}
    for path, ln in added_lines(diff):
        m = TEST_DEF.match(ln)
        if m and is_test(path):
            out.setdefault(path, []).append(m.group(1))
    return out


def base_ref(wt, branch):
    """The merge base of HEAD and the base branch, so a merged PR is checked against its own base."""
    for ref in (f"origin/{branch}", branch):
        mb = subprocess.run(["git", "-C", wt, "merge-base", "HEAD", ref], capture_output=True, text=True)
        if mb.returncode == 0:
            return mb.stdout.strip()[:12]
    raise SystemExit(f"NOT READY fail-on-base: no base ref {branch} in {wt}. Fix: git fetch origin {branch}.")


def base_problems(diff, wt, branch, head_sha):
    tests = new_tests(diff)
    if not tests:
        return []
    names = ", ".join(n for ns in tests.values() for n in ns)
    if not wt:
        print(f"NOTE fail-on-base: skipped (no --worktree). Prove fail-on-main by hand for: {names}.")
        return []
    head = subprocess.run(["git", "-C", wt, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    if head != head_sha:
        return [
            f"fail-on-base: worktree is at {head[:9]}, the PR head is {head_sha[:9]}. Fix: check out the PR head there."
        ]
    ref = base_ref(wt, branch)
    files = changed_files(diff)
    probs = []
    with tempfile.TemporaryDirectory(prefix="ready-") as tmp:
        copy = os.path.join(tmp, "wt")
        shutil.copytree(wt, copy, ignore=shutil.ignore_patterns(".git", "__pycache__", "node_modules", "target"))
        for path in files:
            if is_test(path):
                continue
            dest = os.path.join(copy, path)
            old = subprocess.run(["git", "-C", wt, "show", f"{ref}:{path}"], capture_output=True)
            if old.returncode:
                if os.path.exists(dest):
                    os.unlink(dest)  # new in this PR: the base has no such file
            else:
                os.makedirs(os.path.dirname(dest), exist_ok=True)
                Path(dest).write_bytes(old.stdout)
        env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
        new_modules = {Path(p).stem for p, kind in files.items() if kind == "new" and not is_test(p)}
        for path, ns in tests.items():
            d = os.path.join(copy, os.path.dirname(path))
            res = subprocess.run(
                ["python3", "-m", "unittest", "-v", Path(path).stem],
                cwd=d,
                capture_output=True,
                text=True,
                env=env,
                timeout=600,
            )
            got = {m.group(1): m.group(2) for m in map(RESULT.match, res.stderr.splitlines()) if m}
            # A failed subTest prints no status on its verbose line: the FAIL:/ERROR: headers are the record.
            got.update((m.group(2), m.group(1)) for m in map(HEADER.match, res.stderr.splitlines()) if m)
            missing = {m.split(".")[0] for m in NO_MODULE.findall(res.stderr)}
            for n in ns:
                state = got.get(n, "ERROR")
                if state == "FAIL":
                    continue
                if state == "ERROR" and missing & new_modules:
                    print(
                        f"NOTE fail-on-base: {path}::{n} imports a module new in this PR. Prove fail-on-main by hand."
                    )
                elif state == "ERROR":
                    probs.append(
                        f"fail-on-base: {path}::{n} ERRORs on {ref} (a missing name), not FAIL. "
                        "Fix: call code that exists on the base and assert the new result."
                    )
                else:
                    probs.append(
                        f"fail-on-base: {path}::{n} passes on {ref}. Fix: assert the behavior this PR changes."
                    )
    return probs


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("repo")
    ap.add_argument("pr")
    ap.add_argument("--worktree", help="a checkout at the PR head; without it the fail-on-base check is skipped")
    a = ap.parse_args(argv)
    view = json.loads(gh("pr", "view", a.pr, "-R", a.repo, "--json", "title,body,baseRefName,headRefOid"))
    diff = run_bytes_as_text(["gh", "pr", "diff", a.pr, "-R", a.repo])
    probs = body_problems(a.repo, view["title"], view["body"])
    probs += lint_problems(view["body"])
    probs += guard_problems(diff)
    probs += email_problems(diff)
    probs += base_problems(diff, a.worktree, view["baseRefName"], view["headRefOid"])
    for p in probs:
        print(f"NOT READY {p}")
    print(f"{a.repo}#{a.pr}: {'not ready' if probs else 'ready'}")
    return 1 if probs else 0


if __name__ == "__main__":
    sys.exit(main())
