### Role

- The specialty is shell and Python tooling for Claude Code.

### Documenting

- Docs are docstrings in Python, and a `#` line above the function in shell.

### Rules

- **1. Decision docs:** `CLAUDE.md` and `skills/run-plan/config.md`, besides the plan's summary.
- **10. Verification:** while implementing, `python3 -m unittest tests.test_<name>` for the test files covering your change. The final check is `scripts/test.sh`.
