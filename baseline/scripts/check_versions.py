#!/usr/bin/env python3
"""Fail when a caller workflow pins a tool to a version other than the repo's mise.toml.

Usage: check_versions.py [repo_root]   (default: current directory)
Checks <TOOL>_VERSION env keys (GITLEAKS_VERSION) and `version:` inputs of steps that use a tool action.
"""

import re
import sys
import tomllib
from pathlib import Path

ENV_RE = re.compile(r"^\s*([A-Z0-9]+)_VERSION:\s*['\"]?([^'\"\s#]+)")
USES_RE = re.compile(r"^\s*-?\s*uses:\s*(\S+)")
VERSION_RE = re.compile(r"^\s*version:\s*['\"]?([^'\"\s#]+)")


def mise_tools(root):
    """{'gitleaks': '8.30.1', ...} from [tools] keys like 'aqua:gitleaks/gitleaks'."""
    tools = tomllib.loads((root / "mise.toml").read_text())["tools"]
    return {key.split("/")[-1].lower(): str(value) for key, value in tools.items()}


def problems(root):
    tools = mise_tools(root)
    found = []
    for wf in sorted((root / ".github/workflows").glob("*.yml")):
        step_tool = None
        for number, line in enumerate(wf.read_text().splitlines(), 1):
            if re.match(r"^\s*-\s", line):
                step_tool = None  # a new step starts
            uses = USES_RE.match(line)
            if uses:
                step_tool = next((t for t in tools if t in uses.group(1).lower()), None)
            found_env = ENV_RE.match(line)
            found_version = VERSION_RE.match(line)
            if found_env:
                tool, value = found_env.group(1).lower(), found_env.group(2)
            elif found_version and step_tool:
                tool, value = step_tool, found_version.group(1)
            else:
                continue
            if tool in tools and "${{" not in value and value != tools[tool]:
                found.append(f"{wf.name}:{number}: {tool} {value} != mise.toml {tools[tool]}")
    return found


def main(argv):
    root = Path(argv[1]) if len(argv) > 1 else Path.cwd()
    if not (root / "mise.toml").exists():
        print("error: no mise.toml in", root, file=sys.stderr)
        return 1
    found = problems(root)
    print("\n".join(found) or "tool versions match mise.toml")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
