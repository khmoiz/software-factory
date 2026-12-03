"""Print a card's packets, receipts and verdicts (who, which model, result, cause, checks with exit codes).

Use when the owner asks why a card failed or passed review.
Usage (repo root):
  hermes kanban --board jobhunter show <id> --json > $TMPDIR/card.json
  PYTHONPATH=. .venv-career/bin/python <skill>/scripts/card_history.py $TMPDIR/card.json
"""

import json
import sys

from loop import ledger

show = json.load(open(sys.argv[1]))
for e in ledger.entries(show):
    if e["kind"] == "packet":
        print(f"PACKET rev {e.get('revision')}: acceptance = {e.get('acceptance')}")
    elif e["kind"] in ("verdict", "receipt"):
        checks = [(c.get("command", "")[:90], c.get("exit")) for c in e.get("checks", [])]
        print(
            f"{e['kind'].upper()} by {e['_author']} model={e.get('model')} result={e.get('result')} "
            f"cause={e.get('cause')} note={e.get('note')} checks={checks}"
        )
