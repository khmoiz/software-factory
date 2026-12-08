"""Offline tests for search.py. Run: python -m unittest discover -s skills/scrapling-search/scripts"""

import os
import pathlib
import re
import subprocess
import sys
import unittest
import urllib.parse
from unittest import mock

HERE = pathlib.Path(__file__).parent
sys.path.insert(0, str(HERE))
import search  # noqa: E402

FIXTURE = (HERE / "fixtures" / "brave.md").read_text()
BING_PAGE = (HERE / "fixtures" / "bing.md").read_text()
DDG_LITE = (HERE / "fixtures" / "ddg_lite.md").read_text()
DDG_CHALLENGE = (HERE / "fixtures" / "ddg_challenge.md").read_text()
GOOGLE_JS = (HERE / "fixtures" / "google_js.md").read_text()
GOOGLE_RESULTS = (HERE / "fixtures" / "google.md").read_text()


PUBLIC = [(2, 1, 6, "", ("93.184.216.34", 0))]


def addrs(ip):
    return [(2, 1, 6, "", (ip, 0))]


def by_engine(pages):
    """Route by engine URL prefix: a page text (status 200), or 429 for any engine not in pages."""
    return lambda u: next((v for k, v in pages.items() if u.startswith(k)), 429)


def hosts(calls):
    return [c[0][3].split("?")[0] for c in calls]


def writes(text_by_url, log=True):
    """subprocess.run side effect like the real CLI: exit 0, log the status, save the page.

    text_by_url returns the page text (status 200) or an int status (a block page is saved).
    log=False drops the status line from the log."""
    calls = []

    def run(cmd, **kw):
        calls.append((cmd, kw))
        url, out = cmd[3], cmd[4]
        text = text_by_url(url)
        status = text if isinstance(text, int) else 200
        pathlib.Path(out).write_text("captcha https://captcha.example/x" if status != 200 else text)
        line = f"INFO: Fetched ({status}) <GET {url}>\n" if log else ""
        return subprocess.CompletedProcess(cmd, 0, "", line + "INFO: saved")

    return run, calls


def main_with(argv):
    with mock.patch.object(sys, "argv", ["search.py"] + argv):
        search.main()


@mock.patch.dict(os.environ, {"SCRAPLING_BIN": "/bin/sc"})
class Fetch(unittest.TestCase):
    def setUp(self):
        p = mock.patch("socket.getaddrinfo", return_value=PUBLIC)  # no network: every host is public
        self.dns = p.start()
        self.addCleanup(p.stop)

    def test_no_status_line_fails(self):
        run, _ = writes(lambda u: "captcha page", log=False)
        with mock.patch("subprocess.run", run), mock.patch("sys.stdout"), mock.patch("sys.stderr") as err:
            with self.assertRaises(SystemExit) as e:
                main_with(["--read", "https://a.example/p"])
        self.assertNotEqual(e.exception.code, 0)
        self.assertIn("no status line", "".join(c.args[0] for c in err.write.call_args_list))

    def test_refuses_local_and_private_hosts(self):
        cases = {
            "http://localhost/": PUBLIC,
            "http://169.254.169.254/": addrs("169.254.169.254"),
            "http://10.0.0.1/": addrs("10.0.0.1"),
            "https://public.example/": addrs("127.0.0.1"),
        }
        for url, answer in cases.items():
            self.dns.return_value = answer
            run, calls = writes(lambda u: "x")
            with mock.patch("subprocess.run", run), mock.patch("sys.stderr"), self.assertRaises(SystemExit) as e:
                main_with(["--read", url])
            self.assertEqual(e.exception.code, 2, url)
            self.assertFalse(calls, url)
        self.dns.return_value = addrs("10.0.0.1")  # fetch() itself refuses too, for engine and result URLs
        with mock.patch("subprocess.run") as run, mock.patch("sys.stderr"), self.assertRaises(SystemExit):
            search.fetch("https://www.bing.com/search?q=x")
        run.assert_not_called()

    def test_skip_matches_host_only(self):
        self.assertFalse(search.skip("https://learn.microsoft.com/en-us/agents"))
        self.assertFalse(search.skip("https://github.com/x/schema.org-tools"))
        self.assertTrue(search.skip("https://imgs.search.brave.com/a"))
        self.assertTrue(search.skip("https://www.bing.com/ck/a?x"))
        self.assertTrue(search.skip("https://go.microsoft.com/fwlink/?linkid=1"))
        self.assertFalse(search.skip("https://notbing.com/p"))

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
        run, calls = writes(by_engine({search.BING: BING_PAGE}))
        with mock.patch("subprocess.run", run):
            urls = search.search("q", 8)
        self.assertEqual(len(calls), 3)  # DuckDuckGo and Google fail first, one request each
        self.assertEqual(urls[0], "https://atlan.com/know/ai-agent/ai-agent-skills/agent-skill-best-practices/")
        self.assertIn("https://github.com/mgechev/skills-best-practices", urls)
        self.assertEqual(len(urls), len(set(urls)))
        hosts_ = {urllib.parse.urlparse(u).hostname for u in urls}
        self.assertFalse({h for h in hosts_ if h == "bing.com" or h.endswith(".bing.com") or h == "go.microsoft.com"})
        self.assertTrue(all(u.startswith("https://") for u in urls))
        with mock.patch("subprocess.run", run):
            self.assertEqual(len(search.search("q", 2)), 2)

    def test_ddg_lite_decodes_full_urls(self):
        run, calls = writes(by_engine({search.DDG: DDG_LITE}))
        with mock.patch("subprocess.run", run):
            urls = search.search("SKILL.md authoring best practices", 8)
        self.assertEqual(hosts(calls), [search.DDG])  # first engine answers: no other request
        self.assertEqual(urls[0], "https://platform.claude.com/docs/en/agents-and-tools/agent-skills/best-practices")
        self.assertEqual(len(urls), 4)
        self.assertTrue(all(u.startswith("https://") for u in urls))

    def test_internal_result_urls_are_dropped(self):
        # review of #165: decoded DuckDuckGo links skipped the host check and printed internal URLs
        for bad in (
            "http://127.0.0.1/admin",
            "http://user:pw@169.254.169.254/",
            "http://[::1]/",
            "http://10.0.0.1/x",
            "http://0177.0.0.1/",
            "http://0x7f.1/",
            "http://2130706433/",
            "http://127.1/",
            "http://0177.0.0.1./",
        ):
            self.assertIsNotNone(search.unsafe(bad), bad)
        self.assertIsNone(search.unsafe("https://platform.claude.com/docs"))
        self.assertIsNone(search.unsafe("https://8.8.8.8/"))  # a standard public IP stays

    def test_ddg_challenge_falls_to_google(self):
        run, calls = writes(by_engine({search.DDG: DDG_CHALLENGE, search.GOOGLE: GOOGLE_RESULTS}))
        with mock.patch("subprocess.run", run):
            urls = search.search("q", 8)
        self.assertEqual(hosts(calls), [search.DDG, search.GOOGLE])
        self.assertEqual(urls, ["https://docs.example.org/agent-skills", "https://notes.example.net/skills?a=1"])

    def test_google_js_page_falls_to_bing(self):
        run, calls = writes(by_engine({search.GOOGLE: GOOGLE_JS, search.BING: BING_PAGE}))
        with mock.patch("subprocess.run", run):
            urls = search.search("q", 8)
        self.assertEqual(hosts(calls), [search.DDG, search.GOOGLE, search.BING])
        self.assertEqual(urls[0], "https://atlan.com/know/ai-agent/ai-agent-skills/agent-skill-best-practices/")

    def test_bing_bad_base64_skipped(self):
        good = "aHR0cHM6Ly9hLmV4YW1wbGUvcA"  # https://a.example/p
        page = "".join(
            f"[x](https://www.bing.com/ck/a?!&&p=0&u=a1{u}&ntb=1)\n" for u in ("%25%25notbase64", "_w", good)
        )
        self.assertEqual(list(search.bing_urls(page)), ["https://a.example/p"])
        self.assertNotIn("notbase64", " ".join(search.bing_urls(BING_PAGE)))  # the fixture's bad link

    def test_brave_last_resort(self):
        run, calls = writes(by_engine({search.ENGINE: FIXTURE}))
        with mock.patch("subprocess.run", run):
            urls = search.search("q", 8)
        self.assertEqual(hosts(calls), [search.DDG, search.GOOGLE, search.BING, search.ENGINE])
        self.assertIn("https://fabwaseem.com/blog/agent-skills", urls)
        self.assertIn("https://agentskills.io (domain only)", urls)
        self.assertFalse([u for u in urls if search.skip(u)])
        self.assertEqual(len(urls), len(set(urls)))

    def test_all_fail(self):
        run, _ = writes(lambda u: 429)
        with mock.patch("subprocess.run", run), mock.patch("sys.stdout") as out, self.assertRaises(SystemExit) as e:
            main_with(["q"])
        msg = str(e.exception.code)
        self.assertIn("All 4 engines failed", msg)
        for name in ("duckduckgo.com", "google.com", "bing.com", "search.brave.com"):
            self.assertIn(name, msg)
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
        self.assertEqual(calls[0][0][3], search.DDG + "?q=a%3Db+%26+c")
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
