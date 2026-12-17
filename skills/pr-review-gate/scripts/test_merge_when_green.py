import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from merge_when_green import guard_input, run_bytes_as_text, settings_contexts  # noqa: E402

GUARD = Path(__file__).with_name("private_guard.py")
EMAIL = "write to me" + "@corp.io"  # built at run time: a literal email here is (rightly) blocked at merge


def diff(path, *lines):
    return "\n".join([f"diff --git a/{path} b/{path}", f"--- a/{path}", f"+++ b/{path}", "@@ -1 +1 @@", *lines])


def guard_exit(text):
    return subprocess.run([sys.executable, str(GUARD), "-"], input=text, capture_output=True, text=True).returncode


class GuardFeedTest(unittest.TestCase):
    def test_bare_cr_is_kept(self):
        # review of #161: text mode turned a bare CR in file content into a newline, which faked a guard header
        out = run_bytes_as_text([sys.executable, "-c", "import sys; sys.stdout.buffer.write(b'a\\rb')"])
        self.assertEqual(out, "a\rb")

    def test_added_email_blocked(self):
        self.assertEqual(guard_exit(guard_input(diff("docs/a.md", "+" + EMAIL))), 1)

    def test_own_fixture_email_allowed(self):
        d = diff("skills/pr-review-gate/scripts/test_private_guard.py", "+" + EMAIL)
        self.assertEqual(guard_exit(guard_input(d)), 0)

    def test_removed_email_allowed(self):
        self.assertEqual(guard_exit(guard_input(diff("docs/a.md", "-" + EMAIL))), 0)


FAKE_GH = """import base64, json, os, sys
d = json.load(open(os.environ["FAKE_GH_DATA"]))
a = sys.argv[1:]
with open(os.environ["FAKE_GH_LOG"], "a") as f:
    f.write(json.dumps(a) + "\\n")
j = " ".join(a)
if a[:2] == ["pr", "view"]:
    if "headRefOid" in j:
        print(json.dumps({"headRefOid": d["head"], "baseRefName": "main"}))
    elif "mergeStateStatus" in j:
        print("CLEAN")
    elif "comments" in j:
        print("")
    else:
        print("MERGED")
elif a[:2] == ["pr", "diff"]:
    print("")
elif a[:2] == ["pr", "merge"]:
    print("merged")
elif a[0] == "api" and "/protection" in a[1]:
    if d["protection"] is None:
        print("gh: Branch not protected (HTTP 404)", file=sys.stderr)
        sys.exit(1)
    print("\\n".join(d["protection"]))
elif a[0] == "api" and "/contents/.github/settings.yml" in a[1]:
    print(base64.b64encode(d["settings"].encode()).decode())
elif a[0] == "api" and a[1].endswith("/status"):
    for name, state in d["statuses"]:
        print(f"{name}\\t{state}")
elif a[0] == "api" and "/check-runs" in a[1]:
    pass
else:
    print(f"fake gh: unhandled {a}", file=sys.stderr)
    sys.exit(2)
"""

FAKE_GATE = """import json, os, sys
with open(os.environ["FAKE_GATE_LOG"], "a") as f:
    f.write(json.dumps(sys.argv[1:]) + "\\n")
"""

SETTINGS_TEXT = """branches:
  - name: main
    protection:
      required_status_checks:
        strict: true
        contexts:
          - "local/checks"
          - "test"
      enforce_admins: true
"""


class RequiredChecksTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        (self.dir / "bin").mkdir()
        gh = self.dir / "bin" / "gh"
        gh.write_text(f"#!{sys.executable}\n" + FAKE_GH)
        gh.chmod(0o755)
        self.gate = self.dir / "gate.py"
        self.gate.write_text(FAKE_GATE)

    def run_merge(self, protection, settings, statuses):
        data = self.dir / "data.json"
        data.write_text(
            json.dumps({"head": "abc123", "protection": protection, "settings": settings, "statuses": statuses})
        )
        env = dict(os.environ, PATH=f"{self.dir / 'bin'}{os.pathsep}{os.environ['PATH']}")
        env.pop("PYTHONPATH", None)
        env.update(
            FAKE_GH_DATA=str(data), FAKE_GH_LOG=str(self.dir / "gh.log"), FAKE_GATE_LOG=str(self.dir / "gate.log")
        )
        r = subprocess.run(
            [
                sys.executable,
                str(Path(__file__).with_name("merge_when_green.py")),
                "--minutes",
                "1",
                "--gate",
                str(self.gate),
                "--clone",
                f"o/r={self.dir}",
                "o/r#7=subject",
            ],
            env=env,
            capture_output=True,
            text=True,
            timeout=120,
        )
        gh_log = self.dir / "gh.log"
        calls = [json.loads(x) for x in gh_log.read_text().splitlines()] if gh_log.exists() else []
        merges = [c for c in calls if c[:2] == ["pr", "merge"]]
        gate_log = self.dir / "gate.log"
        gate_args = json.loads(gate_log.read_text().splitlines()[0]) if gate_log.exists() else []
        return r, merges, gate_args

    def test_settings_contexts_parsed(self):
        self.assertEqual(settings_contexts(SETTINGS_TEXT), ["local/checks", "test"])

    def test_settings_context_missing_on_head_fails_without_merge(self):
        r, merges, _ = self.run_merge(None, SETTINGS_TEXT, [["test", "success"]])
        self.assertIn("required checks from .github/settings.yml: local/checks, test", r.stdout)
        self.assertIn("o/r#7 fail: missing local/checks", r.stdout)
        self.assertEqual(merges, [])
        self.assertEqual(r.returncode, 1)

    def test_settings_context_success_merges_with_gate_flag(self):
        r, merges, gate_args = self.run_merge(None, SETTINGS_TEXT, [["local/checks", "success"], ["test", "success"]])
        self.assertEqual(len(merges), 1, r.stdout + r.stderr)
        self.assertEqual(r.returncode, 0)
        self.assertIn("local/checks,test", gate_args)

    def test_branch_protection_still_decides(self):
        r, merges, gate_args = self.run_merge(["test"], SETTINGS_TEXT, [["test", "success"]])
        self.assertIn("required checks from branch protection: test", r.stdout)
        self.assertEqual(len(merges), 1, r.stdout + r.stderr)
        self.assertNotIn("--require-status", gate_args)


if __name__ == "__main__":
    unittest.main()
