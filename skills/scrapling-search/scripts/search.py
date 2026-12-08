#!/usr/bin/env python3
"""Web search and page read with the Scrapling CLI (no API key).

search.py "query" [-n 8]          -> numbered result URLs from Brave Search
search.py --read URL [URL ...]    -> main text of each page (Scrapling --ai-targeted), to stdout
"""

import argparse
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.parse

ENGINE = "https://search.brave.com/search"  # DuckDuckGo html returns 202 with no body to scripts
SKIP = re.compile(r"(brave\.com|bravesoftware|imgs\.search|cdn\.search|w3\.org|schema\.org)")
NO_LINKS = "Brave gave no result links. Wait 60 s and try again one time. Do not loop."


class FetchError(Exception):
    pass


def scrapling_bin():
    b = os.environ.get("SCRAPLING_BIN") or shutil.which("scrapling")
    if not b:
        sys.exit("scrapling not found. Install it, or set SCRAPLING_BIN to the full path of the binary.")
    return b


def fetch(url, targeted=False):
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}  # a foreign PYTHONPATH breaks the venv
    with tempfile.TemporaryDirectory() as d:
        out = pathlib.Path(d) / "page.md"
        cmd = [scrapling_bin(), "extract", "get", url, str(out)] + (["--ai-targeted"] if targeted else [])
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=90)
        except subprocess.TimeoutExpired:
            raise FetchError(f"timeout after 90 s for {url}")
        if r.returncode or not out.exists():
            last = (r.stderr.strip().splitlines() or [""])[-1]
            raise FetchError(f"fetch failed for {url}: {last} (for 403 or 429, the page is blocked)")
        return out.read_text(errors="ignore")


def search(query, n):
    # Brave result anchors are /go/v1/ redirects; the page text has full URLs or bare domains.
    text = fetch(ENGINE + "?" + urllib.parse.urlencode({"q": query}))
    seen = []
    for u in re.findall(r"https?://[^\s)\"'<>\]]+", text):
        u = u.rstrip(".,")
        if not SKIP.search(u) and u not in seen:
            seen.append(u)
    return seen[:n]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("query", nargs="?")
    ap.add_argument("-n", type=int, default=8)
    ap.add_argument("--read", nargs="+", metavar="URL")
    a = ap.parse_args()
    if a.read:
        failed = False
        for u in a.read:
            try:
                print(f"\n===== {u}\n{fetch(u, targeted=True)}")
            except FetchError as e:
                print(e, file=sys.stderr)
                failed = True
        sys.exit(1 if failed else 0)
    elif a.query:
        try:
            urls = search(a.query, a.n)
        except FetchError as e:
            sys.exit(str(e))
        if not urls:
            sys.exit(NO_LINKS)
        print("\n".join(f"{i}. {u}" for i, u in enumerate(urls, 1)))
    else:
        ap.error("give a query or --read URL")


if __name__ == "__main__":
    main()
