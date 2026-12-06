### Operating mode

- `scripts/test.sh` and `python3 -m unittest` write `__pycache__/`, so they are out during planning.

### Phase 1: Clarification & understanding

- The decision docs are `CLAUDE.md` and `skills/run-plan/config.md`, besides the summaries of earlier plans in `feature-plans/` when the folder is there.

### Phase 2: Research

- Sources: the Claude Code docs (code.claude.com/docs), with the version from `claude --version`. Settle bash 3.2 and shellcheck behaviour with an experiment in the scratchpad.

### Phase 4: Write the plan summary

- Risk & rollback covers every repo that uses the shared skills, which a change reaches at once through the skill links.

### Phase 5: Write the plan steps

- Change surface, besides the general kinds:

  | Kind of change | Specify | Do not specify |
  |---|---|---|
  | A script's command line | its arguments, exit codes, and the printed lines another program reads | how it parses them |
  | A `run-plan.toml` key | its type, default and error | how it is read |
  | A shared skill's frontmatter and insertion line | the exact lines | — |
