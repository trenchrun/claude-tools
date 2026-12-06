# claude-tools

Claude Code skills for planning a feature, implementing it step by step, and running those steps unattended, with a shared testing policy. Each repo adds its own specifics in notes the skills load.

## Skills

- `plan-feature`: plans a feature as a summary and one file per step, without touching code.
- `autonomous-developer`: implements an approved plan, or one of its steps, on its own, and finishes with the final checks the repo's notes name.
- `run-plan`: runs a plan's steps unattended with `run_plan.sh`, one Claude Code session per step in a worktree. It commits each step once the repo's checks pass, and stops to ask you when a step needs a decision.
- `tdd`: test-driven development and a testing policy: what is tested, at which level and at what cost.

## Install

Run `scripts/install.sh`. It links each skill into `~/.claude/skills`, so a change here reaches every repo at once. A config that `CLAUDE_CONFIG_DIR` names gets none of them. A shared skill then overrides a project skill of the same name. Rerun it after adding a skill; it replaces its own links and leaves any other entry alone.

A repo describes what a skill needs to know about it in `.claude/skill-notes/<skill>.md`, which the skill inserts as it loads. Without notes, the skill's general rules apply alone. This repo's own notes, in `.claude/skill-notes/`, are an example.

Each repo that runs plans with run-plan needs a `.claude/run-plan.toml`, described in `skills/run-plan/config.md`.

## Layout

- `skills/<name>/`: the skills. `skills/run-plan/config.md` describes the per-repo run-plan config.
- `scripts/`: the install and test scripts.
- `tests/`: the tests.
- `.claude/skill-notes/`: this repo's notes for the skills.

## Testing

`scripts/test.sh` runs shellcheck on the shell scripts, then the Python tests. It needs Python 3.11 or later as `python3`, and shellcheck.

## License

MIT, see `LICENSE`.
