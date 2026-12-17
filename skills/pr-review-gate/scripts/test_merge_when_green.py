import base64
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parent))
from merge_when_green import guard_input, required_names, run_bytes_as_text, settings_contexts  # noqa: E402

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


def fail(msg):
    print(msg, file=sys.stderr)
    sys.exit(1)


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
    if d.get("protection_err"):
        fail(d["protection_err"])
    if d["protection"] is None:
        fail("gh: Branch not protected (HTTP 404)")
    print("\\n".join(d["protection"]))
elif a[0] == "api" and "/contents/.github/settings.yml" in a[1]:
    if d.get("settings_err"):
        fail(d["settings_err"])
    if d["settings"] is None:
        fail("gh: Not Found (HTTP 404)")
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
    # Each test writes its own fake data and runs the script's entry point, the same way the older tests do.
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
        self.data = self.dir / "data.json"
        self.gh_log = self.dir / "gh.log"
        self.gate_log = self.dir / "gate.log"
        self.env = dict(os.environ, PATH=f"{self.dir / 'bin'}{os.pathsep}{os.environ['PATH']}")
        self.env.pop("PYTHONPATH", None)
        self.env.update(FAKE_GH_DATA=str(self.data), FAKE_GH_LOG=str(self.gh_log), FAKE_GATE_LOG=str(self.gate_log))
        self.cmd = [
            sys.executable,
            str(Path(__file__).with_name("merge_when_green.py")),
            "--minutes",
            "1",
            "--gate",
            str(self.gate),
            "--clone",
            f"o/r={self.dir}",
            "o/r#7=subject",
        ]

    def test_settings_contexts_both_named_in_source_line(self):
        # Parser through the entry point: a settings.yml with two contexts gives both names in the source line.
        self.data.write_text(
            json.dumps(
                {
                    "head": "abc123",
                    "protection": None,
                    "settings": SETTINGS_TEXT,
                    "statuses": [["local/checks", "success"], ["test", "success"]],
                }
            )
        )
        r = subprocess.run(self.cmd, env=self.env, capture_output=True, text=True, timeout=120)
        self.assertIn("required checks from .github/settings.yml: local/checks, test", r.stdout, r.stdout + r.stderr)

    def test_settings_context_missing_on_head_fails_without_merge(self):
        self.data.write_text(
            json.dumps(
                {"head": "abc123", "protection": None, "settings": SETTINGS_TEXT, "statuses": [["test", "success"]]}
            )
        )
        r = subprocess.run(self.cmd, env=self.env, capture_output=True, text=True, timeout=120)
        self.assertIn("o/r#7 fail: missing local/checks", r.stdout, r.stdout + r.stderr)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertNotIn('"merge"', self.gh_log.read_text() if self.gh_log.exists() else "")

    def test_settings_context_success_merges_with_gate_flag(self):
        self.data.write_text(
            json.dumps(
                {
                    "head": "abc123",
                    "protection": None,
                    "settings": SETTINGS_TEXT,
                    "statuses": [["local/checks", "success"], ["test", "success"]],
                }
            )
        )
        r = subprocess.run(self.cmd, env=self.env, capture_output=True, text=True, timeout=120)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("o/r#7 MERGED", r.stdout, r.stdout + r.stderr)
        self.assertIn("local/checks,test", json.loads(self.gate_log.read_text().splitlines()[0]))

    def test_branch_protection_still_decides(self):
        self.data.write_text(
            json.dumps(
                {"head": "abc123", "protection": ["test"], "settings": SETTINGS_TEXT, "statuses": [["test", "success"]]}
            )
        )
        r = subprocess.run(self.cmd, env=self.env, capture_output=True, text=True, timeout=120)
        self.assertIn("required checks from branch protection: test", r.stdout, r.stdout + r.stderr)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("o/r#7 MERGED", r.stdout, r.stdout + r.stderr)
        self.assertNotIn("--require-status", json.loads(self.gate_log.read_text().splitlines()[0]))

    def run_with(self, **data):
        base = {
            "head": "abc123",
            "protection": None,
            "settings": SETTINGS_TEXT,
            "statuses": [["local/checks", "success"], ["test", "success"]],
        }
        base.update(data)
        self.data.write_text(json.dumps(base))
        return subprocess.run(self.cmd, env=self.env, capture_output=True, text=True, timeout=120)

    def assertNoMerge(self, r):
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertNotIn("MERGED", r.stdout, r.stdout + r.stderr)
        self.assertNotIn('"merge"', self.gh_log.read_text() if self.gh_log.exists() else "")

    def test_protection_404_and_settings_403_fails_without_merge(self):
        r = self.run_with(settings_err="gh: Forbidden (HTTP 403)")
        self.assertIn("o/r#7 fail: cannot read .github/settings.yml", r.stdout, r.stdout + r.stderr)
        self.assertNoMerge(r)

    def test_protection_error_fails_without_merge(self):
        for err in ("gh: Server Error (HTTP 500)", "Get https://api.github.com/repos: dial tcp: i/o timeout"):
            with self.subTest(err=err):
                r = self.run_with(protection_err=err)
                self.assertIn("o/r#7 fail: cannot read branch protection", r.stdout, r.stdout + r.stderr)
                self.assertNoMerge(r)

    def test_protection_404_and_settings_404_merges_on_roles(self):
        r = self.run_with(settings=None, statuses=[])
        self.assertIn("o/r#7 required checks from none: none", r.stdout, r.stdout + r.stderr)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("o/r#7 MERGED", r.stdout, r.stdout + r.stderr)
        self.assertNotIn("--require-status", json.loads(self.gate_log.read_text().splitlines()[0]))

    def test_contexts_outside_required_status_checks_are_not_required(self):
        # a contexts: list under another key is not a required check: source none, merge on roles
        text = "\n".join(
            [
                "repository:",
                "  contexts:",
                '    - "local/checks"',
                "branches:",
                "  - name: main",
                "    protection:",
                "      required_status_checks:",
                "        contexts: []",
            ]
        )
        r = self.run_with(settings=text, statuses=[])
        self.assertIn("o/r#7 required checks from none: none", r.stdout, r.stdout + r.stderr)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_flow_list_gives_its_names(self):
        text = 'branches:\n  - name: main\n    protection:\n      required_status_checks:\n        contexts: ["test"]\n'
        r = self.run_with(settings=text)
        self.assertIn("o/r#7 required checks from .github/settings.yml: test", r.stdout, r.stdout + r.stderr)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_tab_indented_block_list_fails_without_merge(self):
        text = 'branches:\n  - name: main\n    protection:\n      required_status_checks:\n        contexts:\n\t\t- "test"\n'
        r = self.run_with(settings=text)
        self.assertIn("o/r#7 fail: cannot parse .github/settings.yml", r.stdout, r.stdout + r.stderr)
        self.assertNoMerge(r)

    def test_required_status_checks_without_contexts_fails_without_merge(self):
        text = "branches:\n  - name: main\n    protection:\n      required_status_checks:\n        strict: true\n"
        r = self.run_with(settings=text)
        self.assertIn("o/r#7 fail: cannot parse .github/settings.yml", r.stdout, r.stdout + r.stderr)
        self.assertNoMerge(r)

    def test_duplicate_required_status_checks_key_fails_without_merge(self):
        text = (
            "branches:\n  - name: main\n    protection:\n      required_status_checks:\n        contexts: [test]\n"
            "      required_status_checks:\n        contexts: []\n"
        )
        r = self.run_with(settings=text)
        self.assertIn("o/r#7 fail: cannot parse .github/settings.yml", r.stdout, r.stdout + r.stderr)
        self.assertNoMerge(r)

    def test_duplicate_contexts_key_fails_without_merge(self):
        text = "branches:\n  - name: main\n    protection:\n      required_status_checks:\n        contexts: [test]\n        contexts: []\n"
        r = self.run_with(settings=text)
        self.assertIn("o/r#7 fail: cannot parse .github/settings.yml", r.stdout, r.stdout + r.stderr)
        self.assertNoMerge(r)

    def test_duplicate_key_far_from_the_block_fails_without_merge(self):
        text = "branches:\n  - name: main\n    name: dev\n    protection:\n      required_status_checks:\n        contexts: [test]\n"
        r = self.run_with(settings=text)
        self.assertIn("o/r#7 fail: cannot parse .github/settings.yml", r.stdout, r.stdout + r.stderr)
        self.assertNoMerge(r)

    def test_merge_key_that_carries_the_block_gives_its_names(self):
        text = (
            "defaults: &blk\n  required_status_checks:\n    contexts: [test]\nbranches:\n  - name: main\n    <<: *blk\n"
        )
        r = self.run_with(settings=text)
        self.assertIn("o/r#7 required checks from .github/settings.yml: test", r.stdout, r.stdout + r.stderr)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_repo_settings_file_still_gives_its_names(self):
        text = (Path(__file__).resolve().parents[3] / ".github" / "settings.yml").read_text()
        self.assertEqual(
            settings_contexts(text)[0],
            ["test", "gitleaks", "trufflehog", "drift / drift", "dependency-review / dependency-review"]
            + ["review-gate", "pr-body / pr-body"],
        )

    def test_checks_form_fails_without_merge(self):
        text = "branches:\n  - name: main\n    protection:\n      required_status_checks:\n        strict: true\n        checks:\n          - context: ci\n"
        r = self.run_with(settings=text, statuses=[["ci", "success"]])
        self.assertIn("o/r#7 fail: cannot parse .github/settings.yml", r.stdout, r.stdout + r.stderr)
        self.assertNoMerge(r)

    def test_required_status_checks_shapes(self):
        cases = {
            "checks without contexts": ("required_status_checks:\n  checks: [{context: ci}]\n", ([], False)),
            "checks beside contexts": (
                "required_status_checks:\n  contexts: [a]\n  checks: [{context: ci}]\n",
                ([], False),
            ),
            "null": ("required_status_checks: null\n", ([], True)),
            "strict and contexts": ("required_status_checks:\n  strict: true\n  contexts: [a]\n", (["a"], True)),
            "only strict": ("required_status_checks:\n  strict: true\n", ([], False)),
        }
        for name, (text, want) in cases.items():
            with self.subTest(name):
                self.assertEqual(settings_contexts(text), want)

    def test_empty_contexts_list_is_no_requirement(self):
        text = "branches:\n  - name: main\n    protection:\n      required_status_checks:\n        contexts: []\n"
        r = self.run_with(settings=text, statuses=[])
        self.assertIn("o/r#7 required checks from none: none", r.stdout, r.stdout + r.stderr)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_file_without_either_key_is_no_requirement(self):
        r = self.run_with(settings="branches:\n  - name: main\n", statuses=[])
        self.assertIn("o/r#7 required checks from none: none", r.stdout, r.stdout + r.stderr)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_escaped_key_is_read_and_its_name_missing_blocks(self):
        text = 'branches:\n  - name: main\n    protection:\n      "required_status_\\x63hecks":\n        "\\x63ontexts":\n          - "ci"\n'
        r = self.run_with(settings=text, statuses=[])
        self.assertIn("o/r#7 fail: missing ci", r.stdout, r.stdout + r.stderr)
        self.assertNoMerge(r)

    def test_alias_that_carries_the_block_gives_its_names(self):
        text = "defaults: &blk {required_status_checks: {contexts: [test]}}\nbranches:\n  - name: main\n    protection: *blk\n"
        r = self.run_with(settings=text)
        self.assertIn("o/r#7 required checks from .github/settings.yml: test", r.stdout, r.stdout + r.stderr)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_repo_settings_file_gives_its_names(self):
        text = (Path(__file__).resolve().parents[3] / ".github" / "settings.yml").read_text()
        names = ["test", "gitleaks", "trufflehog", "drift / drift", "dependency-review / dependency-review"]
        names += ["review-gate", "pr-body / pr-body"]
        r = self.run_with(settings=text, statuses=[[n, "success"] for n in names])
        self.assertIn(f"required checks from .github/settings.yml: {', '.join(names)}", r.stdout, r.stdout + r.stderr)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_comment_line_naming_contexts_is_no_requirement(self):
        r = self.run_with(settings="# contexts: lists the checks\nbranches:\n  - name: main\n", statuses=[])
        self.assertIn("o/r#7 required checks from none: none", r.stdout, r.stdout + r.stderr)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_flow_list_and_flow_mapping_give_their_names(self):
        self.assertEqual(settings_contexts('required_status_checks:\n  contexts: ["test"]\n'), (["test"], True))
        self.assertEqual(settings_contexts("{required_status_checks: {contexts: [test]}}\n"), (["test"], True))

    def test_two_documents_and_tab_indent_fail(self):
        self.assertEqual(settings_contexts("required_status_checks:\n  contexts: [a]\n---\nx: 1\n"), ([], False))
        self.assertEqual(settings_contexts("required_status_checks:\n\tcontexts:\n\t\t- test\n"), ([], False))

    def test_contexts_string_fails(self):
        self.assertEqual(settings_contexts('required_status_checks:\n  contexts: "test"\n'), ([], False))

    def test_no_key_or_empty_file_is_no_requirement(self):
        self.assertEqual(settings_contexts("branches:\n  - name: main\n"), ([], True))
        self.assertEqual(settings_contexts(""), ([], True))
        self.assertEqual(settings_contexts("repository:\n  contexts:\n    - x\n"), ([], True))

    def test_names_keep_order_and_drop_repeats(self):
        self.assertEqual(settings_contexts("required_status_checks:\n  contexts: [b, a, b]\n"), (["b", "a"], True))

    def test_missing_pyyaml_fails_and_names_the_cause(self):
        with patch.dict(sys.modules, {"yaml": None}):
            self.assertEqual(settings_contexts("required_status_checks:\n  contexts: [a]\n"), ([], False))

            def fake(*args):
                if "/protection" in args[1]:
                    return 1, "gh: Not Found (HTTP 404)"
                return 0, base64.b64encode(SETTINGS_TEXT.encode()).decode()

            with patch("merge_when_green.gh", side_effect=fake):
                self.assertEqual(required_names("o/r", "main"), ([], "none", "PyYAML is not installed"))


if __name__ == "__main__":
    unittest.main()
