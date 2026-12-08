"""Sync skills that exist in both places. Never deletes.

Live: ~/.hermes/skills/**/<name>/. Repo: skills/<name>/.
Per file, the last-synced record (~/.local/state/software-factory/skill_sync.json, sha256 per
<skill>/<file>) decides: only live changed -> live->repo; only repo changed -> repo->live;
both changed and different -> CONFLICT, nothing copied. No record for a file -> newer mtime
vs repo commit time, once. A file on one side only is copied to the other side.
"""

import argparse
import hashlib
import json
import os
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
RECORD = pathlib.Path(".local/state/software-factory/skill_sync.json")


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


TMP_PREFIX = ".skill-sync-tmp-"  # a temp file left by a killed run is never synced as a skill file


def _files(d):
    return {
        p.relative_to(d)
        for p in d.rglob("*")
        if p.is_file() and not p.is_symlink() and "__pycache__" not in p.parts and not p.name.startswith(TMP_PREFIX)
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


def _sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _inside(path, base):
    """True when no folder from base down to path (path included) is a symlink, and it resolves under base."""
    cur = base
    for part in path.relative_to(base).parts:
        cur = cur / part
        if cur.is_symlink():
            return False
    return path.resolve().is_relative_to(base.resolve())


def sync(home, root, dry_run):
    """Return (printed lines, conflict count)."""
    state = home / RECORD
    known = json.loads(state.read_text()) if state.is_file() else {}
    live_base, repo_base = home / ".hermes" / "skills", root / "skills"
    live = _skill_dirs(live_base)
    repo = _skill_dirs(repo_base)
    lines, conflicts = [], 0
    for name in sorted(set(live) & set(repo)):
        for rel in sorted(_links(live[name]) | _links(repo[name])):
            lines.append(f"{name}/{rel.as_posix()}: skipped symlink")
        for rel in sorted(_files(live[name]) | _files(repo[name])):
            key = f"{name}/{rel.as_posix()}"
            lf = live[name] / rel
            rf = repo[name] / rel
            outside = [p for p, base in ((lf, live_base), (rf, repo_base)) if not _inside(p, base)]
            if outside:
                lines.append(f"SKIP {outside[0]}: outside the skill root")
                continue
            if lf.is_file() and rf.is_file():
                lh, rh = _sha(lf), _sha(rf)
                if lh == rh:
                    known[key] = lh
                    continue
                base = known.get(key)
                if base is None:
                    if _repo_time(root, rf) == int(lf.stat().st_mtime):
                        lines.append(f"{key}: tie, untouched")
                        continue
                    direction = "repo->live" if _repo_time(root, rf) > lf.stat().st_mtime else "live->repo"
                elif lh != base and rh != base:
                    lines.append(f"CONFLICT {key}: both changed since the last sync; merge by hand")
                    conflicts += 1
                    continue
                else:
                    direction = "live->repo" if lh != base else "repo->live"
            elif rf.is_file():
                direction = "repo->live"
            else:
                direction = "live->repo"
            src, dst = (rf, lf) if direction == "repo->live" else (lf, rf)
            lines.append(f"{key}: {direction}")
            if not dry_run:
                dst.parent.mkdir(parents=True, exist_ok=True)
                # temp file + replace: a write into dst would also change every hard link to it, even outside the roots
                # mkstemp: random name, O_EXCL create, so a planted symlink at the temp name can not take the write
                fd, tmp = tempfile.mkstemp(dir=dst.parent, prefix=TMP_PREFIX)
                try:
                    with os.fdopen(fd, "wb") as f:
                        f.write(src.read_bytes())
                    os.replace(tmp, dst)
                except BaseException:
                    pathlib.Path(tmp).unlink(missing_ok=True)
                    raise
                known[key] = _sha(src)
    if not dry_run:
        state.parent.mkdir(parents=True, exist_ok=True)
        state.write_text(json.dumps(known, indent=2, sort_keys=True) + "\n")
    return lines, conflicts


def main(home=None, root=None, argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dry-run", action="store_true", help="print the copies, change nothing")
    args = ap.parse_args(argv)
    try:
        lines, conflicts = sync(
            pathlib.Path(home) if home else pathlib.Path.home(),
            pathlib.Path(root) if root else ROOT,
            args.dry_run,
        )
    except DuplicateSkill as e:
        print(f"skill_sync: {e}", file=sys.stderr)
        return 1
    for line in lines:
        print(line)
    return 1 if conflicts else 0


if __name__ == "__main__":
    raise SystemExit(main())
