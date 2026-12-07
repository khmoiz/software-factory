# inventory

Checks the live Hermes setup (profiles, skills, plugins, hooks, scripts, cron jobs) against this repo and manifest.toml.
Each item is `repo`, `manifest`, `drift` (skill copy differs) or `missing`; exit 1 on missing or drift.
Run: `python3 features/inventory/inventory.py` from the repo root (reads ~/.hermes names and SKILL.md only).
Tests: `python3 -m unittest discover -s features/inventory -p 'test_*.py'`.
Add a missing item to the repo, or to manifest.toml under its section.
