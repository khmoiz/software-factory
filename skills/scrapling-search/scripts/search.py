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
GO = "https://search.brave.com/go/v1/"
SKIP = re.compile(r"(brave\.com|bravesoftware|imgs\.search|cdn\.search|w3\.org|schema\.org)")
URL = r"https?://[^\s)\"'<>\]]+"
# Brave result links are /go/v1/<token> redirects; the breadcrumb text before each shows only "https://domain  ›".
ITEM = re.compile(r"\]\(/go/v1/([^)\s]+)\)|(" + URL + ")")
NO_LINKS = "Brave gave no result links. Wait 60 s and try again one time. Do not loop."
RATE = "Brave rate limit (429). Wait 60 s and try again one time. Do not loop."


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
        # Scrapling exits 0 on 403/429 and saves the block page, so read the logged status.
        m = re.search(r"Fetched \((\d+)\)", (r.stdout or "") + (r.stderr or ""))
        status = int(m.group(1)) if m else 0
        if status == 429:
            raise FetchError(RATE)
        if status == 403:
            raise FetchError(f"blocked page (403) for {url}. Use the skill blocked-page-recovery.")
        if status >= 400:
            raise FetchError(f"HTTP {status} for {url}")
        if r.returncode or not out.exists():
            last = (r.stderr.strip().splitlines() or [""])[-1]
            raise FetchError(f"fetch failed for {url}: {last}")
        return out.read_text(errors="ignore")


def resolve(token, domain):
    """One GET of the Brave redirect page; its first non-Brave URL is the target."""
    try:
        for u in re.findall(URL, fetch(GO + token)):
            if not SKIP.search(u):
                return u.rstrip(".,")
    except FetchError:
        pass
    return f"{domain} (domain only)" if domain else None


def search(query, n):
    text = fetch(ENGINE + "?" + urllib.parse.urlencode({"q": query}))
    seen, tokens, domain = [], set(), None
    for m in ITEM.finditer(text):
        if len(seen) >= n:
            break
        token, u = m.group(1), (m.group(2) or "").rstrip(".,")
        if u:
            if SKIP.search(u):
                continue
            if urllib.parse.urlparse(u).path in ("", "/"):
                domain = u  # breadcrumb of the next /go/v1/ result
                continue
        elif token in tokens:
            continue
        else:
            tokens.add(token)
            u = resolve(token, domain)
        if u and u not in seen:
            seen.append(u)
    return seen


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("query", nargs="?")
    ap.add_argument("-n", type=int, default=8)
    ap.add_argument("--read", nargs="+", metavar="URL")
    a = ap.parse_args()
    if a.read:
        for u in a.read:
            p = urllib.parse.urlparse(u)
            if p.scheme not in ("http", "https") or not p.netloc:
                ap.error(f"--read accepts only http:// and https:// URLs, not {u!r}")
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
