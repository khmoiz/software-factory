#!/usr/bin/env python3
"""Publish PR screenshots to the repo's `qa-screens` branch and print a markdown Screens section.

    publish_screens.py OWNER/REPO PR PNG [PNG ...] [--title "Head, fixtures"]

The branch is an orphan (no shared history with main), so it never enters a release.
Only fixture or demo screenshots: never a PNG rendered from the owner's private data.
Uses the GitHub API only (gh), so no local checkout and no git hooks.
raw.githubusercontent links render only for a PUBLIC repo; a private repo needs another host.
Then: set_screens.py OWNER/REPO PR <printed markdown file> replaces the PR's Screens section.
Verify once in a browser that GitHub shows the images, not broken links.
"""

import argparse
import base64
import json
import subprocess
import sys
from pathlib import Path

BRANCH = "qa-screens"


def gh(*args, data=None):
    cmd = ["gh", "api", *args]
    if data is not None:
        cmd += ["--input", "-"]
    r = subprocess.run(cmd, input=json.dumps(data) if data is not None else None, capture_output=True, text=True)
    return r.returncode, r.stdout


def ensure_branch(repo):
    code, _ = gh(f"repos/{repo}/git/refs/heads/{BRANCH}")
    if code == 0:
        return
    readme = "Screenshots for PR bodies (visual QA). Not code. Never merged.\n"
    _, out = gh(f"repos/{repo}/git/blobs", data={"content": readme, "encoding": "utf-8"})
    blob = json.loads(out)["sha"]
    _, out = gh(
        f"repos/{repo}/git/trees", data={"tree": [{"path": "README.md", "mode": "100644", "type": "blob", "sha": blob}]}
    )
    tree = json.loads(out)["sha"]
    _, out = gh(
        f"repos/{repo}/git/commits", data={"message": "chore: start qa-screens branch", "tree": tree, "parents": []}
    )
    commit = json.loads(out)["sha"]
    code, out = gh(f"repos/{repo}/git/refs", data={"ref": f"refs/heads/{BRANCH}", "sha": commit})
    if code != 0:
        sys.exit(f"could not create {BRANCH}: {out}")


def put(repo, path, png):
    code, out = gh(f"repos/{repo}/contents/{path}?ref={BRANCH}")
    data = {
        "message": f"chore: screenshot {path}",
        "branch": BRANCH,
        "content": base64.b64encode(png.read_bytes()).decode(),
    }
    if code == 0:
        data["sha"] = json.loads(out)["sha"]  # replace the old shot for this PR
    code, out = gh("-X", "PUT", f"repos/{repo}/contents/{path}", data=data)
    if code != 0:
        sys.exit(f"upload failed for {path}: {out}")


def name_for(png):
    # .../head/80x24/S.png -> 80x24-S.png ; keeps size and page in the name
    p = Path(png)
    return f"{p.parent.name}-{p.name}" if "x" in p.parent.name else p.name


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("repo")
    ap.add_argument("pr", type=int)
    ap.add_argument("pngs", nargs="+")
    ap.add_argument("--title", default="Screens")
    a = ap.parse_args(argv)
    ensure_branch(a.repo)
    lines = [f"**{a.title}**", ""]
    for png in a.pngs:
        path = f"pr-{a.pr}/{name_for(png)}"
        put(a.repo, path, Path(png))
        url = f"https://raw.githubusercontent.com/{a.repo}/{BRANCH}/{path}"
        lines += [f"`{name_for(png)}`", "", f"![{name_for(png)}]({url})", ""]
    print("\n".join(lines))


if __name__ == "__main__":
    main()
