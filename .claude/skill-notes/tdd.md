### Levels

- **Unit** (`tests/test_<module>.py`, `tests/test_skills.py`): the pure modules in `skills/*/lib/` on inline values and temp files, and the shared skills' files. No git, no subprocesses.
- **Integration** (`tests/test_run_plan.py`, `tests/test_install.py`, `tests/test_notes.py`): the real scripts as subprocesses, on temp folders or git repos and a temp `HOME`, with `tests/fake_claude` first on PATH as `claude`: it answers each call with the next reply of the JSON list `FAKE_CLAUDE_SCRIPT` names, and logs each call's arguments, message and folder to `FAKE_CLAUDE_LOG`. Git is isolated with `GIT_CONFIG_GLOBAL=/dev/null` and `GIT_CONFIG_NOSYSTEM=1`, and uses fixed identities and dates.

### Not covered

- The prose of `SKILL.md`, `protocol.md` and `config.md`, and message wording. The exception is the lines another program reads: exit codes, `gate.md`, the `--describe` lines, the token report's fields, and each shared skill's `allowed-tools` and insertion lines.

### Cost

- A unit test takes about 50 ms or less, and `scripts/test.sh` stays under 20 s.

### The loop

- The narrowest test command is `python3 -m unittest tests.test_<name>`.
