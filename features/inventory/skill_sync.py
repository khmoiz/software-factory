"""Sync skills that exist in both places: per file, the newer side wins. Never deletes.

Live: ~/.hermes/skills/**/<name>/ (file mtime). Repo: skills/<name>/ (last commit time of the file).
A file on one side only is copied to the other side. Equal files are untouched.
"""

import argparse
import filecmp
import pathlib
import shutil
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]


class DuplicateSkill(Exception):
    pass


def _skill_dirs(base):
    if not base.is_dir():
        return {}
    out = {}
    for p in sorted(base.rglob("SKILL.md")):
        if "__pycache__" in p.parts:
            continue
        name = p.parent.name
        if name in out:
            raise DuplicateSkill(f"duplicate skill name {name!r}: {out[name]} and {p.parent}")
        out[name] = p.parent
    return out


def _files(d):
    return {
        p.relative_to(d) for p in d.rglob("*") if p.is_file() and not p.is_symlink() and "__pycache__" not in p.parts
    }


def _links(d):
    return {p.relative_to(d) for p in d.rglob("*") if p.is_symlink()}


def _repo_time(root, path):
    out = subprocess.run(
        ["git", "-C", str(root), "log", "-1", "--format=%ct", "--", str(path.relative_to(root))],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    return int(out or 0)


def sync(home, root, dry_run):
    live = _skill_dirs(home / ".hermes" / "skills")
    repo = _skill_dirs(root / "skills")
    lines = []
    for name in sorted(set(live) & set(repo)):
        for rel in sorted(_links(live[name]) | _links(repo[name])):
            lines.append(f"{name}/{rel.as_posix()}: skipped symlink")
        for rel in sorted(_files(live[name]) | _files(repo[name])):
            lf = live[name] / rel
            rf = repo[name] / rel
            if lf.is_file() and rf.is_file():
                if filecmp.cmp(lf, rf, shallow=False):
                    continue
                if _repo_time(root, rf) == int(lf.stat().st_mtime):
                    lines.append(f"{name}/{rel.as_posix()}: tie, untouched")
                    continue
                direction = "repo->live" if _repo_time(root, rf) > lf.stat().st_mtime else "live->repo"
            elif rf.is_file():
                direction = "repo->live"
            else:
                direction = "live->repo"
            src, dst = (rf, lf) if direction == "repo->live" else (lf, rf)
            lines.append(f"{name}/{rel.as_posix()}: {direction}")
            if not dry_run:
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(src, dst)
    return lines


def main(home=None, root=None, argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dry-run", action="store_true", help="print the copies, change nothing")
    args = ap.parse_args(argv)
    try:
        lines = sync(
            pathlib.Path(home) if home else pathlib.Path.home(),
            pathlib.Path(root) if root else ROOT,
            args.dry_run,
        )
    except DuplicateSkill as e:
        print(f"skill_sync: {e}", file=sys.stderr)
        return 1
    for line in lines:
        print(line)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
