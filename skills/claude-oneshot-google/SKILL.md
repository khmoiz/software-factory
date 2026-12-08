---
name: claude-oneshot-google
description: Use when writing to Google Sheets or Drive. Claude CLI.
---

# Claude one-shot for Google Sheets, Drive and Docs

The Claude Code CLI on this Mac (`~/.local/bin/claude`) has the owner's claude.ai connectors signed in: Google Sheets, Google Drive, Google Docs (`claude mcp list` shows them Connected). Hermes' own google-workspace skill is NOT set up (no `google_token.json`), so this CLI is the working Google path.

## Command

```bash
claude -p "$(cat prompt.txt)" --model haiku --allowedTools "Read,mcp__claude_ai_Google_Sheets__*,mcp__claude_ai_Google_Drive__create_file,mcp__claude_ai_Google_Drive__search_files"
```

- Put the prompt BEFORE `--allowedTools`. `--allowedTools` takes many values and swallows a prompt placed after it; the CLI then fails with "Input must be provided either through stdin or as a prompt argument".
- Use Haiku first (cheapest fit); escalate to Sonnet only on failure.
- Tools: Sheets `append_values`, `update_values`, `get_values`, `get_spreadsheet`, `update_spreadsheet`, `batch_clear_values`, `insert_dimension`, `update_formulas`, `copy_sheet_to_another_spreadsheet`; Drive `create_file`, `search_files`, `read_file_content`, `download_file_content`, `update_file`, `copy_file`, `share_file`, `trash_file`, `get_file_metadata`.
- Ask the reply for the URL and a read-back check (row count), and verify it.

## Limit

Every cell value passes through the model as output tokens. Fine for small sheets (hundreds of KB at most). For bulk data (tracker.csv is 17 MB, mostly descriptions) it is not workable; use a one-time Google OAuth for Hermes (google-workspace skill) and upload the CSV as a Sheet in one API call. Sheets cells hold at most 50,000 characters.

## Rules

- Never share, trash or overwrite an existing file without the owner's go-ahead.
- The CLI sign-in expires about 2026-12-03 to 2026-12-06; the owner runs `claude auth login`.
