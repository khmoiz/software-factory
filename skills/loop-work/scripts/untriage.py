"""Move a jobhunter card out of triage to todo WITHOUT a model rewrite of its title or body.
Usage: ~/.hermes/tools/python-3.14.9+*/bin/python3 untriage.py <task_id>
(The CLI `hermes kanban specify` rewrites title and body with a model; this calls specify_triage_task with neither.)"""

import sys

sys.path.insert(0, "~/.hermes/hermes-agent")  # set here, not via PYTHONPATH (that breaks the ruamel import)
from hermes_cli.kanban_db import specify_triage_task  # noqa: E402
from hermes_cli.kanban_db_connect import connect  # noqa: E402

print("moved" if specify_triage_task(connect(board="jobhunter"), sys.argv[1], author="default") else "not in triage")
