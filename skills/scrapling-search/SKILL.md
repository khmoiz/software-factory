---
name: scrapling-search
description: "Use when searching the web or reading a page. No API key."
version: 0.1.0
author: khmoiz, Hermes Agent
license: MIT
platforms: [linux, macos]
metadata:
  hermes:
    tags: [research, web-search, scraping]
---

# Scrapling Search

This skill searches the web through Bing (and Brave if Bing fails) and reads the main text of pages with the Scrapling CLI. It does not use a browser, and it does not get through login walls.

## When to Use

- Research that must cite URLs (best practices, docs, release notes).
- A host where `web_search` has no API key.
- Don't use for: blocked pages (403, 429, login wall). Use the skill `blocked-page-recovery` if you have it.

## Prerequisites

- Scrapling with the `extract` command: `terminal(command="pip install \"scrapling[shell]\"", timeout=300)`.
- The `scrapling` binary must be on PATH. If it is not, set `SCRAPLING_BIN` to the full path of the binary.

## How to Run

Paths are relative to the skill directory.

- Search: `terminal(command="python3 scripts/search.py \"<query>\" -n 8", timeout=120)`
- Read: `terminal(command="python3 scripts/search.py --read <url> [<url> ...]", timeout=120)`

The search prints numbered URLs. The read prints the main text of each page and exits 1 if one URL failed.

## Procedure

1. Search. Done when you have 3 or more URLs.
2. Read each URL that you will cite. Done when each of these URLs has page text.
3. Cite. Done when each claim has a URL that you read. A result title is not evidence.

## Pitfalls

- Bing gives each result as a redirect link. The script decodes the target URL from the link, with no more requests. One search is one request.
- If Bing fails (status 400 or more, or no URL), the script tries Brave one time. Brave often shows only the domain of a result. The script marks these results `(domain only)`. Read the domain and find the page, or search again with more exact words.
- Many searches in one minute give a 429 rate limit (Brave: more than about 3). If the two engines fail, the message names the two. Then wait 60 s and try again one time. Do not loop.
- A 403 means a blocked page. Use the skill `blocked-page-recovery` if you have it.
- The script removes `PYTHONPATH` for the Scrapling call. A `PYTHONPATH` from a different Python version breaks the Scrapling install.
- DuckDuckGo gives no results to scripts, so the script does not use it.
- Windows is not tested yet.

## Verification

- `terminal(command="python3 scripts/search.py \"agent skills SKILL.md best practices\" -n 5", timeout=120)` prints 3 or more URLs with a path.
- `terminal(command="python3 scripts/search.py --read <first URL>", timeout=120)` exits 0. Exit 0 proves a read with status 200. Then make sure that the text is the page and not a block page.
- The script refuses `localhost` and hosts with a private, local or reserved address (exit 2).
