#!/usr/bin/env python3
"""Web search and page read with the Scrapling CLI (no API key).

search.py "query" [-n 8]          -> numbered result URLs from Brave Search
search.py --read URL [URL ...]    -> main text of each page (Scrapling --ai-targeted), to stdout
"""

import argparse
import base64
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.parse

BING = "https://www.bing.com/search"
ENGINE = "https://search.brave.com/search"  # fallback; DuckDuckGo html returns 202 with no body to scripts
SKIP = re.compile(r"(brave\.com|bravesoftware|imgs\.search|cdn\.search|w3\.org|schema\.org|bing\.com|microsoft\.com)")
URL = r"https?://[^\s)\"'<>\]]+"
CK = re.compile(r"\]\((https://www\.bing\.com/ck/a\?[^)\s]+)\)")
NO_LINKS = "No result links. Wait 60 s and try again one time. Do not loop."
RATE = "Rate limit (429). Wait 60 s and try again one time. Do not loop."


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
            raise FetchError(f"{RATE} ({url})")
        if status == 403:
            raise FetchError(f"blocked page (403) for {url}. Use the skill blocked-page-recovery.")
        if status >= 400:
            raise FetchError(f"HTTP {status} for {url}")
        if r.returncode or not out.exists():
            last = (r.stderr.strip().splitlines() or [""])[-1]
            raise FetchError(f"fetch failed for {url}: {last}")
        return out.read_text(errors="ignore")


def bing_urls(text):
    """Bing result links are /ck/a?...&u=a1<urlsafe base64 of the target>; decode offline."""
    for link in CK.findall(text):
        u = urllib.parse.parse_qs(urllib.parse.urlparse(link).query).get("u", [""])[0]
        if not u.startswith("a1"):
            continue
        try:
            s = u[2:] + "=" * (-len(u[2:]) % 4)
            yield base64.b64decode(s, altchars=b"-_", validate=True).decode()
        except (ValueError, UnicodeDecodeError):
            continue  # bad base64: skip the link


def brave_urls(text):
    # Brave links results through /go/v1/ redirects; the breadcrumb text often shows only the domain.
    for u in re.findall(URL, text):
        u = u.rstrip(".,")
        yield u + " (domain only)" if urllib.parse.urlparse(u).path in ("", "/") else u


def search(query, n):
    q = "?" + urllib.parse.urlencode({"q": query})
    errors = []
    for engine, parse in ((BING, bing_urls), (ENGINE, brave_urls)):
        try:
            text = fetch(engine + q)
        except FetchError as e:
            errors.append(str(e))
            continue
        seen = []
        for u in parse(text):
            if re.match(r"https?://", u) and not SKIP.search(u.split(" ")[0]) and u not in seen:
                seen.append(u)
        if seen:
            return seen[:n]
        errors.append(f"{NO_LINKS} ({engine})")
    raise FetchError("Bing and Brave both failed: " + " | ".join(errors))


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
