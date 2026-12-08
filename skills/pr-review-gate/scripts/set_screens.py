import os
import re
import subprocess
import sys

repo, pr, shots = sys.argv[1], sys.argv[2], open(sys.argv[3]).read().strip()
body = subprocess.run(
    ["gh", "pr", "view", pr, "-R", repo, "--json", "body", "--jq", ".body"], capture_output=True, text=True, check=True
).stdout
# replace the Screens section text (up to the next ## heading), keep any hidden HTML comment
m = re.search(r"(^## Screen[^\n]*\n)(.*?)(?=^## |\Z)", body, re.S | re.M)
assert m, "no Screens section"
comments = "".join(re.findall(r"<!--.*?-->\n?", m.group(2), re.S))
new = body[: m.start(2)] + comments + shots + "\n\n" + body[m.end(2) :]
OUT = os.path.expanduser("~/.hermes/cache/scratch/body-new.md")
open(OUT, "w").write(new)
subprocess.run(["gh", "pr", "edit", pr, "-R", repo, "--body-file", OUT], check=True)
print("ok")
