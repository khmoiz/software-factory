#!/usr/bin/env python3
"""Web search and page read with the Scrapling CLI (no API key).

search.py "query" [-n 8]          -> numbered result URLs: DuckDuckGo, then Google, Bing, Brave
search.py --read URL [URL ...]    -> main text of each page (Scrapling --ai-targeted), to stdout
"""

import argparse
import base64
import ipaddress
import os
import pathlib
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import urllib.parse

DDG = "https://lite.duckduckgo.com/lite/"  # lite, not html: html gives 202 and a challenge to scripts
GOOGLE = "https://www.google.com/search"
BING = "https://www.bing.com/search"
ENGINE = "https://search.brave.com/search"  # Brave, the last engine
SKIP_DOMAINS = (
    "bing.com",
    "brave.com",
    "duckduckgo.com",
    "google.com",
    "w3.org",
    "schema.org",
)  # engines' own links and page chrome
SKIP_HOSTS = ("go.microsoft.com",)
SKIP_PREFIX = ("https://support.microsoft.com/topic/how-bing-delivers-search-results",)  # Bing page chrome
URL = r"https?://[^\s)\"'<>\]]+"
CK = re.compile(r"\]\((https://www\.bing\.com/ck/a\?[^)\s]+)\)")
DDG_LINK = re.compile(r"uddg=([^&\s)\"']+)")  # DuckDuckGo lite: //duckduckgo.com/l/?uddg=<target>
GOOGLE_LINK = re.compile(r"/url\?q=([^&\s)\"']+)")  # Google: /url?q=<target>; the JS page has none
NO_LINKS = "No result links. Wait 60 s and try again one time. Do not loop."
RATE = "Rate limit (429). Wait 60 s and try again one time. Do not loop."


class FetchError(Exception):
    pass


def skip(url):
    url = url.split(" ")[0]
    host = (urllib.parse.urlparse(url).hostname or "").lower()
    return (
        url.startswith(SKIP_PREFIX)
        or host in SKIP_HOSTS
        or any(host == d or host.endswith("." + d) for d in SKIP_DOMAINS)
    )


def unsafe(url):
    """Reason to refuse the URL, or None. Search results are untrusted, so no local or private hosts."""
    p = urllib.parse.urlparse(url)
    if p.scheme not in ("http", "https") or not p.hostname:
        return f"only http:// and https:// URLs, not {url!r}"
    if p.hostname.lower() == "localhost" or p.hostname.lower().endswith(".localhost"):
        return f"refused local host in {url!r}"
    # shortcut: DNS can change between this check and the fetch (rebinding); upgrade if the skill ever runs unattended on a server.
    # a host whose last label is a number is an IP form; only the standard form is judged, the rest
    # (0177.0.0.1, 0x7f.1, 2130706433) mean different hosts to the resolver and to a browser, so refuse them
    if re.fullmatch(r"0x[0-9a-f]*|[0-9]+", p.hostname.rstrip(".").rsplit(".", 1)[-1], re.I):
        try:
            ipaddress.IPv4Address(p.hostname)
        except ValueError:
            return f"refused {url!r}: non-standard IP address form"
    try:  # an IP literal needs no DNS
        addrs = [ipaddress.ip_address(p.hostname.strip("[]"))]
    except ValueError:
        addrs = None
    try:
        infos = (
            [(None, None, None, None, (str(a),)) for a in addrs]
            if addrs
            else socket.getaddrinfo(p.hostname, p.port or None)
        )
    except (socket.gaierror, UnicodeError, ValueError):
        return f"can not resolve the host of {url!r}"
    for info in infos:
        ip = ipaddress.ip_address(info[4][0].split("%")[0])
        if (
            ip.is_loopback
            or ip.is_private
            or ip.is_link_local
            or ip.is_reserved
            or ip.is_multicast
            or ip.is_unspecified
        ):
            return f"refused {url!r}: the host resolves to the non-public address {ip}"
    return None


def guard(url):
    reason = unsafe(url)
    if reason:
        print(f"search.py: error: {reason}", file=sys.stderr)
        sys.exit(2)


def scrapling_bin():
    b = os.environ.get("SCRAPLING_BIN") or shutil.which("scrapling")
    if not b:
        sys.exit("scrapling not found. Install it, or set SCRAPLING_BIN to the full path of the binary.")
    return b


def fetch(url, targeted=False):
    guard(url)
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
        if not m:
            raise FetchError(f"Scrapling log has no status line; can not prove the read ({url})")
        status = int(m.group(1))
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


def ddg_urls(text):
    for u in DDG_LINK.findall(text):
        yield urllib.parse.unquote(u)


def google_urls(text):
    for u in GOOGLE_LINK.findall(text):
        yield urllib.parse.unquote(u)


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
    for name, engine, parse in (
        ("duckduckgo.com", DDG, ddg_urls),
        ("google.com", GOOGLE, google_urls),
        ("bing.com", BING, bing_urls),
        ("search.brave.com", ENGINE, brave_urls),
    ):
        try:
            text = fetch(engine + q)
        except FetchError as e:
            errors.append(f"{name}: {e}")
            continue
        seen = []
        for u in parse(text):
            # results are untrusted: the same host check as a fetch, so no local or private URL is printed
            if re.match(r"https?://", u) and not skip(u) and u not in seen and not unsafe(u):
                seen.append(u)
        if seen:
            return seen[:n]
        errors.append(f"{name}: {NO_LINKS}")
    raise FetchError("All 4 engines failed: " + " | ".join(errors))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("query", nargs="?")
    ap.add_argument("-n", type=int, default=8)
    ap.add_argument("--read", nargs="+", metavar="URL")
    a = ap.parse_args()
    if a.read:
        for u in a.read:
            guard(u)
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
