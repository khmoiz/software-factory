---
name: scrapling-search
description: "Search the web and read pages with no API key."
version: 0.1.0
author: khmoiz, Hermes Agent
license: MIT
platforms: [linux, macos]
metadata:
  hermes:
    tags: [research, web-search, scraping]
---

# Scrapling Search

This skill searches the web through Brave Search and reads the main text of pages with the Scrapling CLI. It does not use a browser, and it does not get through login walls.

## When to Use

- Research that must cite URLs (best practices, docs, release notes).
- A host where `web_search` has no API key.
- Don't use for: blocked pages (403, 429, login wall). Use the skill `blocked-page-recovery` if you have it.

## Prerequisites

- Scrapling with the `extract` command: `terminal(command="pip install \"scrapling[shell]\"", timeout=300)`.
- The `scrapling` binary must be on PATH. If it is not, set `SCRAPLING_BIN` to the full path of the binary.

## How to Run

Paths are relative to the skill directory.

- Search: `terminal(command="python scripts/search.py \"<query>\" -n 8", timeout=120)`
- Read: `terminal(command="python scripts/search.py --read <url> [<url> ...]", timeout=120)`

The search prints numbered URLs. The read prints the main text of each page and exits 1 if one URL failed.

## Procedure

1. Search. Done when you have 3 or more URLs.
2. Read each URL that you will cite. Done when each of these URLs has page text.
3. Cite. Done when each claim has a URL that you read. A result title is not evidence.

## Pitfalls

- Some results are bare domains (for example `https://platform.claude.com`). Brave links its results through redirects, and the page shows only the domain. Search again with more exact words, or read the domain and find the page.
- "Brave gave no result links": Brave can limit the rate. Wait 60 s and try again one time. Do not loop.
- The script removes `PYTHONPATH` for the Scrapling call. A `PYTHONPATH` from a different Python version breaks the Scrapling install.
- DuckDuckGo gives no results to scripts, so the script does not use it.
- Windows is not tested yet.

## Verification

- `terminal(command="python scripts/search.py \"agent skills SKILL.md best practices\" -n 5", timeout=120)` prints 3 or more URLs with a path.
- `terminal(command="python scripts/search.py --read <first URL>", timeout=120)` prints more than 500 characters and exits 0.
