#!/usr/bin/env python3
"""Apply branch protection from a Settings-app style `.github/settings.yml` by API.

Use while the Settings app is not installed (owner-only browser step). Run from the repo root after the PR
that changes settings.yml merges; the drift check then compares live settings with the file.

Usage: python3 apply_settings.py OWNER/NAME .github/settings.yml
Prints one line per branch with the required contexts GitHub now holds.
"""

import json
import subprocess
import sys

import yaml  # PyYAML

repo, path = sys.argv[1], sys.argv[2]
cfg = yaml.safe_load(open(path))
for b in cfg.get("branches") or []:
    p = b["protection"]
    reviews = p.get("required_pull_request_reviews") or {}
    body = {
        "required_status_checks": {
            "strict": bool(p["required_status_checks"].get("strict")),
            "contexts": p["required_status_checks"]["contexts"],
        },
        "enforce_admins": bool(p.get("enforce_admins")),
        "required_pull_request_reviews": {
            "required_approving_review_count": reviews.get("required_approving_review_count", 0),
            "dismiss_stale_reviews": bool(reviews.get("dismiss_stale_reviews")),
        },
        "restrictions": None,
        "allow_force_pushes": bool(p.get("allow_force_pushes")),
        "allow_deletions": bool(p.get("allow_deletions")),
        "required_conversation_resolution": bool(p.get("required_conversation_resolution")),
        "required_linear_history": bool(p.get("required_linear_history")),
    }
    r = subprocess.run(
        [
            "gh",
            "api",
            "-X",
            "PUT",
            f"repos/{repo}/branches/{b['name']}/protection",
            "--input",
            "-",
            "--jq",
            '.required_status_checks.contexts|join(", ")',
        ],
        input=json.dumps(body),
        text=True,
        capture_output=True,
    )
    print(b["name"], "->", r.stdout.strip() or r.stderr.strip())
