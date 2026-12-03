"""Store one keyed answer (pattern = apply_kit.pkey(label)) in career/answers.json extra unless present, then print
what apply_kit._stored returns for the label. Run from the job-hunter repo root:
  env -u PYTHONPATH .venv-career/bin/python <skill>/scripts/add_answer.py "<exact label>" "<answer>"   (answer "-" = test only)
Back up career/answers.json first."""

import json
import sys

sys.path.insert(0, "tools")
import apply_kit  # noqa: E402

label, answer = sys.argv[1], sys.argv[2]
path = "career/answers.json"
store = json.load(open(path, encoding="utf-8"))
key = apply_kit.pkey(label)
if answer != "-" and key not in {p.get("pattern") for p in store["extra"]}:
    store["extra"].append({"pattern": key, "answer": answer})
    json.dump(store, open(path, "w", encoding="utf-8"), indent=2, ensure_ascii=False)
print(repr(key), "->", repr(apply_kit._stored(label, json.load(open(path, encoding="utf-8")))))
