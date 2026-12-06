# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project

Claude Code skills and scripts shared across repos. `scripts/install.sh` links each `skills/<name>` folder into `~/.claude/skills`, so a change here reaches every repo at once. A config that `CLAUDE_CONFIG_DIR` names gets none.

## Layout

- `skills/<name>/`: the shared skills.
- `skills/tdd/`: `SKILL.md` and `notes.sh`, which prints a repo's notes for a shared skill; the other shared skills link to it.
- `skills/run-plan/`: `SKILL.md`, `run_plan.sh`, `protocol.md` (added to every step session's system prompt), `config.md` (the reference of each repo's `.claude/run-plan.toml`) and `lib/` (the config reader and the report parser). The script finds them through its own resolved folder, so it runs the same through either link.
- `scripts/`: the install and test scripts.
- `tests/`: the tests.
- `feature-plans/<feature-id>/`: the plans, a `summary.md` and one `step<n>.md` per step. `feature-plans/` is its own private git repo, ignored here: commit plans inside it. A clone without it has no plans.
- `.claude/run-plan.toml`: this repo's own run-plan config.
- `.claude/skill-notes/`: this repo's notes for the shared skills.

## Commands

- Run everything (shellcheck, then the Python tests): `scripts/test.sh`
- Run one test file: `python3 -m unittest tests.test_<name>`
- Link the shared skills into `~/.claude/skills`: `scripts/install.sh`

## Conventions

- Shell scripts run on `/bin/bash` 3.2: no associative arrays, no `mapfile`, no `${var,,}`. They are shellcheck-clean.
- Python is 3.11+ with the standard library only.
- Tests never run the real `claude`, never touch the real `~/.claude*` folders, never use the network and never read the user's git config.
- The shared skills carry no project specifics; a repo's specifics go in its `.claude/skill-notes/<skill>.md`. `tests/test_skills.py` guards this, with the stack names it lists and the project names in `guard-terms.txt` in the repo's git folder (`.git/`), which is never committed.

## Testing policy

The policy is in `.claude/skill-notes/tdd.md`; read it before writing or changing tests.
