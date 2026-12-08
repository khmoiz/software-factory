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
BING_PAGE = (HERE / "fixtures" / "bing.md").read_text()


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

    def test_bing_decodes_full_urls(self):
        run, calls = writes(lambda u: BING_PAGE)
        with mock.patch("subprocess.run", run):
            urls = search.search("q", 8)
        self.assertEqual(len(calls), 1)  # one request, no redirect GETs
        self.assertEqual(urls[0], "https://atlan.com/know/ai-agent/ai-agent-skills/agent-skill-best-practices/")
        self.assertIn("https://github.com/mgechev/skills-best-practices", urls)
        self.assertEqual(len(urls), len(set(urls)))
        self.assertFalse([u for u in urls if "bing.com" in u or "microsoft.com" in u or not u.startswith("https://")])
        with mock.patch("subprocess.run", run):
            self.assertEqual(len(search.search("q", 2)), 2)

    def test_bing_bad_base64_skipped(self):
        good = "aHR0cHM6Ly9hLmV4YW1wbGUvcA"  # https://a.example/p
        page = "".join(
            f"[x](https://www.bing.com/ck/a?!&&p=0&u=a1{u}&ntb=1)\n" for u in ("%25%25notbase64", "_w", good)
        )
        self.assertEqual(list(search.bing_urls(page)), ["https://a.example/p"])
        self.assertNotIn("notbase64", " ".join(search.bing_urls(BING_PAGE)))  # the fixture's bad link

    def test_bing_429_falls_back_to_brave(self):
        run, calls = writes(lambda u: 429 if "bing.com" in u else FIXTURE)
        with mock.patch("subprocess.run", run):
            urls = search.search("q", 8)
        self.assertEqual([c[0][3].split("?")[0] for c in calls], [search.BING, search.ENGINE])
        self.assertIn("https://fabwaseem.com/blog/agent-skills", urls)
        self.assertIn("https://agentskills.io (domain only)", urls)
        self.assertFalse([u for u in urls if "brave" in u])
        self.assertEqual(len(urls), len(set(urls)))

    def test_both_fail(self):
        run, _ = writes(lambda u: 429)
        with mock.patch("subprocess.run", run), mock.patch("sys.stdout") as out, self.assertRaises(SystemExit) as e:
            main_with(["q"])
        msg = str(e.exception.code)
        self.assertIn("Bing and Brave", msg)
        self.assertIn("bing.com", msg)
        self.assertIn("search.brave.com", msg)
        self.assertIn(search.RATE, msg)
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
        self.assertEqual(calls[0][0][3], search.BING + "?q=a%3Db+%26+c")
        self.assertNotIn("-p", calls[0][0])

    def test_no_links(self):
        run, _ = writes(lambda u: "no links here")
        with mock.patch("subprocess.run", run), self.assertRaises(SystemExit) as e:
            main_with(["q"])
        self.assertIn("No result links", str(e.exception.code))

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
