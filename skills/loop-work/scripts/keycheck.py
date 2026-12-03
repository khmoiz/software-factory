"""For each unfilled required field of applications/<job_id>/fill.json: label, pkey, and whether answers.json extra
holds that key. Run from the job-hunter repo root:
  env -u PYTHONPATH .venv-career/bin/python <skill>/scripts/keycheck.py <job_id>"""

import json
import sys

sys.path.insert(0, "tools")
import apply_kit  # noqa: E402

have = {p.get("pattern") for p in json.load(open("career/answers.json", encoding="utf-8"))["extra"]}
for f in json.load(open(f"applications/{sys.argv[1]}/fill.json", encoding="utf-8"))["fields"]:
    if f["status"] != "filled" and f["required"]:
        k = apply_kit.pkey(f["label"])
        print("STORED" if k in have else "MISSING", repr(f["label"][:90]), "->", repr(k[:90]))
