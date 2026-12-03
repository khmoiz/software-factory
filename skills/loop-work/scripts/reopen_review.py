"""Move a jobhunter card from review back to ready for its implementer (Hermes reopen_review_task).
Use after a reviewer fail verdict when block/release keeps returning the card to review.
Usage: ~/.hermes/tools/python-3.14.9+*/bin/python3 reopen_review.py <task_id>   (reclaim a running review first)"""

import sys

sys.path.insert(0, "~/.hermes/hermes-agent")
from hermes_cli.kanban_db import reopen_review_task  # noqa: E402
from hermes_cli.kanban_db_connect import connect  # noqa: E402

print("reopened" if reopen_review_task(connect(board="jobhunter"), sys.argv[1]) else "not in review")
