"""Inventory: live Hermes setup vs this repo and manifest.toml. Names and SKILL.md only."""

import fnmatch
import json
import pathlib
import sys
import tomllib
from collections import Counter

ROOT = pathlib.Path(__file__).resolve().parents[2]
KINDS = ("profile", "skill", "plugin", "hook", "script", "cron")
STATES = ("repo", "manifest", "drift", "missing")
# Manifest section that fixes a missing item of each kind; profiles have none.
SECTION = {
    "skill": "third_party",
    "plugin": "third_party",
    "hook": "owner_only",
    "script": "job_hunter",
    "cron": "job_hunter",
}


def _dirs_or_files(p, want_dir):
    if not p.is_dir():
        return set()
    return {
        c.name for c in p.iterdir() if not c.name.startswith(".") and c.name != "__pycache__" and c.is_dir() == want_dir
    }


def live_items(home):
    h = home / ".hermes"
    items = {}
    for n in _dirs_or_files(h / "profiles", True):
        items[("profile", n)] = h / "profiles" / n
    bundled = (
        {p.parent.name for p in (h / "hermes-agent").rglob("SKILL.md")} if (h / "hermes-agent").is_dir() else set()
    )
    if (h / "skills").is_dir():
        for p in (h / "skills").rglob("SKILL.md"):
            if p.parent.name not in bundled:
                items[("skill", p.parent.name)] = p
    for n in _dirs_or_files(h / "plugins", True):
        items[("plugin", n)] = h / "plugins" / n
    for cfg in [h / "config.yaml", *sorted((h / "profiles").glob("*/config.yaml"))]:
        if not cfg.is_file():
            continue
        for line in cfg.read_text(errors="ignore").splitlines():
            s = line.strip()
            if s.startswith("command:") and "agent-hooks" in s:
                items[("hook", pathlib.Path(s.split("command:", 1)[1].strip().split()[0]).name)] = cfg
    if (h / "scripts").is_dir():
        for p in (h / "scripts").iterdir():
            if p.is_file() and not p.name.startswith(".") and not fnmatch.fnmatch(p.name, "*.bak-*"):
                items[("script", p.name)] = p
    cj = h / "cron" / "jobs.json"
    if cj.is_file():
        data = json.loads(cj.read_text())
        for j in data.get("jobs", data) if isinstance(data, dict) else data:
            items[("cron", str(j.get("name", j.get("id"))))] = cj
    return items


def _glob(root, sub, pattern):
    base = root / sub
    return list(base.glob(pattern)) if base.is_dir() else []


def repo_skills(root):
    skills = {}
    for p in _glob(root, "skills", "**/SKILL.md") + _glob(root, "features", "**/SKILL.md"):
        skills.setdefault(p.parent.name, p)
    return skills


def repo_cron_jobs(root):
    names = set()
    for p in _glob(root, "cron", "*.json"):
        data = json.loads(p.read_text())
        names |= {str(j.get("name")) for j in (data.get("jobs", data) if isinstance(data, dict) else data)}
    for p in _glob(root, "cron", "*.toml"):
        names |= {str(j.get("name")) for j in tomllib.loads(p.read_text()).get("jobs", [])}
    return names


def in_repo(root, kind, name):
    """One expected place per kind. A same-name file elsewhere does not count."""
    if kind == "profile":
        return (root / "profiles" / name / "config.yaml").is_file()
    if kind == "plugin":
        dirs = [root / "plugins" / name, *_glob(root, "features", name)]
        return any(d.is_dir() and any((d / f).is_file() for f in ("plugin.yaml", "__init__.py")) for d in dirs)
    if kind == "hook":
        return any(p.is_file() for p in [root / "baseline/hooks" / name, *_glob(root, "features", f"*/{name}")])
    if kind == "script":
        paths = [
            root / "scripts" / name,
            root / "agent-review-gate/scripts" / name,
            *_glob(root, "features", f"*/{name}"),
        ]
        return any(p.is_file() for p in paths)
    if kind == "cron":
        return name in repo_cron_jobs(root)
    return False


def manifest_names(path):
    if not path.is_file():
        return set()
    data = tomllib.loads(path.read_text())
    return {k for sec in ("third_party", "job_hunter", "owner_only") for k in data.get(sec, {})}


def check(home, root=ROOT):
    """Return (kind, name, state) rows. State: repo, manifest, drift or missing."""
    skills = repo_skills(root)
    listed = manifest_names(root / "features/inventory/manifest.toml")
    rows = []
    for (kind, name), live in sorted(live_items(home).items()):
        if kind == "skill" and name in skills:
            state = "repo" if live.read_bytes() == skills[name].read_bytes() else "drift"
        elif kind != "skill" and in_repo(root, kind, name):
            state = "repo"
        elif name in listed:
            state = "manifest"
        else:
            state = "missing"
        rows.append((kind, name, state))
    return rows


def main(home=None, root=ROOT):
    rows = check(home or pathlib.Path.home(), root)
    by = Counter((k, s) for k, _, s in rows)
    total = Counter(s for _, _, s in rows)
    print("states: " + " ".join(f"{s}={total[s]}" for s in STATES))
    for kind in KINDS:
        print(f"{kind}: " + " ".join(f"{s}={by[(kind, s)]}" for s in STATES))
    problems = [(k, n, s) for k, n, s in rows if s in ("missing", "drift")]
    for kind, name, state in problems:
        if state == "drift":
            print(f"drift {kind} {name}: repo SKILL.md differs from live; sync the newer side in the repo")
        else:
            sec = SECTION.get(kind)
            where = f"add to repo or to manifest.toml [{sec}]" if sec else "add to repo"
            print(f"missing {kind} {name}: {where}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
