#!/usr/bin/env python3
"""Count first_reject_cause and model_served per repo from a verdict file. Read-only.

Usage: python3 agent-review-gate/scripts/verdict_count.py [FILE]   (default: the FACTORY_VERDICTS file)
"""

import json
import sys
from collections import Counter

import gate


def summarise(recs):
    """Per repo: Counter of causes and of served models (`null` for no value)."""
    out = {}
    for rec in recs:
        repo = out.setdefault(rec["repo"], {"causes": Counter(), "models": Counter()})
        repo["causes"][rec.get("first_reject_cause") or "null"] += 1
        for model in (rec.get("model_served") or {}).values():
            repo["models"][model or "null"] += 1
    return {k: {"causes": dict(v["causes"]), "models": dict(v["models"])} for k, v in sorted(out.items())}


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    path = argv[0] if argv else gate.verdict_path()
    with open(path, encoding="utf-8") as fh:
        recs = [json.loads(ln) for ln in fh.read().splitlines() if ln.strip()]
    for repo, data in summarise(recs).items():
        causes = " ".join(f"{k}={v}" for k, v in sorted(data["causes"].items()))
        models = " ".join(f"{k}={v}" for k, v in sorted(data["models"].items()))
        print(f"{repo}: records={sum(data['causes'].values())} causes: {causes} models: {models}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
