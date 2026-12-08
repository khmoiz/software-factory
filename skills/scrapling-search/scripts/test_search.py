"""Offline tests for search.py. Run: python -m unittest discover -s skills/scrapling-search/scripts"""

import os
import pathlib
import re
import subprocess
import sys
import unittest
from unittest import mock

HERE = pathlib.Path(__file__).parent
sys.path.insert(0, str(HERE))
import search  # noqa: E402

FIXTURE = (HERE / "fixtures" / "brave.md").read_text()
GO_PAGE = (HERE / "fixtures" / "brave-go.md").read_text()
TARGET = "https://platform.claude.com/docs/en/agents-and-tools/agent-skills/best-practices"


def writes(text_by_url):
    """subprocess.run side effect like the real CLI: exit 0, log the status, save the page.

    text_by_url returns the page text (status 200) or an int status (a block page is saved)."""
    calls = []

    def run(cmd, **kw):
        calls.append((cmd, kw))
        url, out = cmd[3], cmd[4]
        text = text_by_url(url)
        status = text if isinstance(text, int) else 200
        pathlib.Path(out).write_text("captcha https://captcha.example/x" if status != 200 else text)
        return subprocess.CompletedProcess(cmd, 0, "", f"INFO: Fetched ({status}) <GET {url}>\nINFO: saved")

    return run, calls


def serp(url):
    return GO_PAGE if "/go/v1/" in url else FIXTURE


def main_with(argv):
    with mock.patch.object(sys, "argv", ["search.py"] + argv):
        search.main()


@mock.patch.dict(os.environ, {"SCRAPLING_BIN": "/bin/sc"})
class Fetch(unittest.TestCase):
    def test_env_bin_first(self):
        with mock.patch("shutil.which", return_value="/path/sc"):
            self.assertEqual(search.scrapling_bin(), "/bin/sc")

    def test_path_second(self):
        with mock.patch.dict(os.environ, {"SCRAPLING_BIN": ""}), mock.patch("shutil.which", return_value="/path/sc"):
            self.assertEqual(search.scrapling_bin(), "/path/sc")

    def test_not_found(self):
        with mock.patch.dict(os.environ, {"SCRAPLING_BIN": ""}), mock.patch("shutil.which", return_value=None):
            with self.assertRaises(SystemExit) as e:
                search.scrapling_bin()
        self.assertIn("SCRAPLING_BIN", str(e.exception.code))

    def test_no_pythonpath_in_child(self):
        run, calls = writes(lambda u: "x")
        with mock.patch.dict(os.environ, {"PYTHONPATH": "/foreign"}), mock.patch("subprocess.run", run):
            search.fetch("https://a.example/p")
        self.assertNotIn("PYTHONPATH", calls[0][1]["env"])

    def test_search_fixture(self):
        run, calls = writes(serp)
        with mock.patch("subprocess.run", run):
            urls = search.search("q", 8)
        self.assertEqual(urls[0], TARGET)  # redirect resolved to the full URL, in page order
        self.assertIn("https://fabwaseem.com/blog/agent-skills", urls)
        self.assertFalse([u for u in urls if "brave" in u])
        self.assertEqual(len(urls), len(set(urls)))
        self.assertTrue(all(u.startswith("http") and "(domain only)" not in u for u in urls))
        with mock.patch("subprocess.run", run):
            self.assertEqual(len(search.search("q", 2)), 2)

    def test_resolves_only_first_n(self):
        run, calls = writes(serp)
        with mock.patch("subprocess.run", run):
            self.assertEqual(search.search("q", 1), [TARGET])
        self.assertEqual(len(calls), 2)  # the search page and one redirect

    def test_redirect_failure_falls_back_to_domain(self):
        run, _ = writes(lambda u: 403 if "/go/v1/" in u else FIXTURE)
        with mock.patch("subprocess.run", run):
            urls = search.search("q", 2)
        self.assertEqual(urls, ["https://agentskills.io (domain only)", "https://platform.claude.com (domain only)"])

    def test_captcha_429(self):
        run, _ = writes(lambda u: 429)
        with mock.patch("subprocess.run", run), mock.patch("sys.stdout") as out, self.assertRaises(SystemExit) as e:
            main_with(["q"])
        self.assertEqual(e.exception.code, search.RATE)
        self.assertFalse(out.write.call_args_list)

    def test_read_rejects_non_http(self):
        for argv in (["--read", "file:///etc/passwd"], ["--read", "-o", "x"], ["--read", "ftp://h/x"]):
            run, calls = writes(lambda u: "x")
            with mock.patch("subprocess.run", run), mock.patch("sys.stderr"), self.assertRaises(SystemExit) as e:
                main_with(argv)
            self.assertEqual(e.exception.code, 2, argv)
            self.assertFalse(calls, argv)

    def test_query_encoded(self):
        run, calls = writes(lambda u: FIXTURE)
        with mock.patch("subprocess.run", run):
            search.search("a=b & c", 3)
        self.assertEqual(calls[0][0][3], search.ENGINE + "?q=a%3Db+%26+c")
        self.assertNotIn("-p", calls[0][0])

    def test_no_links(self):
        run, _ = writes(lambda u: "no links here")
        with mock.patch("subprocess.run", run), self.assertRaises(SystemExit) as e:
            main_with(["q"])
        self.assertIn("no result links", str(e.exception.code))

    def test_read_continues_after_failure(self):
        run, _ = writes(lambda u: 403 if "bad" in u else "second page text")
        with (
            mock.patch("subprocess.run", run),
            mock.patch("sys.stdout") as out,
            mock.patch("sys.stderr") as err,
            self.assertRaises(SystemExit) as e,
        ):
            main_with(["--read", "https://bad.example", "https://good.example"])
        self.assertEqual(e.exception.code, 1)
        printed = "".join(c.args[0] for c in out.write.call_args_list)
        self.assertIn("second page text", printed)
        self.assertNotIn("captcha", printed)
        self.assertIn("blocked-page-recovery", "".join(c.args[0] for c in err.write.call_args_list))

    def test_timeout(self):
        boom = mock.Mock(side_effect=subprocess.TimeoutExpired("sc", 90))
        with mock.patch("subprocess.run", boom), self.assertRaises(search.FetchError) as e:
            search.fetch("https://slow.example")
        self.assertEqual(str(e.exception), "timeout after 90 s for https://slow.example")


class SkillFile(unittest.TestCase):
    def test_frontmatter_and_paths(self):
        skill = (HERE.parent / "SKILL.md").read_text()
        fm = skill.split("---")[1]
        desc = re.search(r'^description: "?(.*?)"?$', fm, re.M).group(1)
        self.assertLessEqual(len(desc), 60)
        self.assertTrue(desc.endswith("."))
        self.assertRegex(fm, r"(?m)^platforms: \[")
        for text in (skill, (HERE / "search.py").read_text()):
            for bad in ("/Users", "~/", "Desktop"):
                self.assertNotIn(bad, text)


if __name__ == "__main__":
    unittest.main()
