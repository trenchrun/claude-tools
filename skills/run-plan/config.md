# run-plan config: `.claude/run-plan.toml`

Each repo that runs plans with run-plan describes what differs in `.claude/run-plan.toml`. The script reads it from the repo's main checkout, so a run started inside a worktree still uses main's file. The file is read with Python's `tomllib`, so `python3` must be 3.11 or later.

## Example
```toml
tools = ["node", "npm"]
notification_example = "step 3: review the household layer"

[[setup]]
name = "npm ci"
run = "[ -d node_modules ] || [ ! -f package-lock.json ] || npm ci --no-audit --no-fund"

[[gates]]
name = "tests"
run = "npm run --if-present test"

[[gates]]
name = "build"
run = "npm run --if-present build"

[approval]
option = "--launch"
approved_by_default = false
help = "approves opening the app in the user's browser where the steps specify it; without it each open is a gate"
approved = "Opening the app in the user's browser is approved where the step specifies it."
gated = "Opening the app in the user's browser is not approved, so each open is a gate."

[review_gates]
help = "passes the UI reviews the steps specify on the sessions' own checks; the run lists their pages at its end"
on = "UI reviews are gates."
off = "Review gates are off: UI reviews pass on your own checks."

[sessions]
followup_model = "sonnet"
mcp_servers = ["cmux-cua"]
plugins = ["swift-lsp@claude-plugins-official"]
```
Only `[[gates]]` is required. A minimal file is one gate:
```toml
[[gates]]
name = "tests"
run = "scripts/test.sh"
```

## Keys
Every string is non-empty and on one line.

| Key | Type | Default | Meaning |
|---|---|---|---|
| `plan_folder` | string | `"feature-plans/{id}"` | Where the plans are: `<dir>/{id}` or `<dir>/{group}/{id}`. `<dir>` is a relative path of plain names, without placeholders, `.` or `..` |
| `run_id` | string | `"{id}"` | Names the worktree (`.claude/worktrees/<run id>`), its branch (`worktree-<run id>`) and the run folder. It contains `{id}`, may use `{group}` when `plan_folder` does, and otherwise holds only letters, digits, `.`, `_` and `-` |
| `base` | string | `"main"` | The ref new worktree branches start from and commits are compared with. A remote-tracking ref such as `origin/main` is fetched before a worktree is created. No whitespace, no leading `-` |
| `tools` | array of strings | `[]` | Commands that must be on PATH, besides `claude`, `python3` and `git`. Names, not paths |
| `finish` | string | `"Review the commits on {branch}."` | Advice on the run's last line. `{branch}` is the only placeholder |
| `notification_example` | string | `"step 2: review the settings page"` | The push-notification example the skill imitates |
| `[[setup]]` | array of tables | none | Shell commands run in the worktree at every start, in order |
| `[[gates]]` | array of tables | required | Shell commands run in the worktree on each step's commit, in order, stopping at the first failure |
| `[approval]` | table | none | One option that flips approval of the actions the steps specify |
| `[review_gates]` | table | none | Offers `--no-review-gates` |
| `[end_checks]` | table | none | A section of DONE reports kept out of the commit message and listed when the run ends |
| `[sessions]` | table | the defaults below | The step sessions' model and effort, and the MCP servers and plugins they load |

### `[[setup]]` and `[[gates]]`
Each entry has exactly `name` and `run`, and names are unique within the list.
- **Setup** commands run at every start, so each one skips itself when it isn't needed, as `[ -d node_modules ] || npm ci` does.
- **Gates** run with `RUN_PLAN_BRANCH` set to the run's branch. A gate that only applies once its files exist guards itself, as in `[ ! -f Package.swift ] || swift test`.

### `[approval]`
All five keys are required.
- `option`: the option's name: `--`, a lowercase letter, then lowercase letters and `-`. It can't be one of the script's own options: `--from`, `--to`, `--budget`, `--relay`, `--answer`, `--yes`, `--describe`, `--no-review-gates`, `--effort`, `--model`.
- `approved_by_default`: `false` when the option approves the actions (`--launch`), `true` when it gates them (`--no-windows`).
- `help`: the option's help line.
- `approved`, `gated`: the sentence the session is told when the actions are approved, and when each one is a gate.

### `[review_gates]`
All three keys are required.
- `help`: the help line of `--no-review-gates`.
- `on`: the sentence the session is told by default, when the reviews the steps specify are gates.
- `off`: the sentence it is told with `--no-review-gates`.

### `[end_checks]`
- `section`: the heading of the DONE reports' section that holds checks for the user to do after the run. When a report lacks it, the step file's section of the same name is used.

### `[sessions]`
Every key is optional.

| Key | Type | Default | Meaning |
|---|---|---|---|
| `model` | string | `"opus"` | The implementation sessions' model, as `claude --model` takes it. No whitespace, no leading `-` |
| `effort` | string | `"high"` | The implementation sessions' effort: `low`, `medium`, `high`, `xhigh` or `max` |
| `followup_model` | string | the implementation sessions' | The follow-up sessions' model, under the same rules as `model` |
| `followup_effort` | string | the implementation sessions' | The follow-up sessions' effort, one of the same levels |
| `mcp_servers` | array of strings | `[]` | The MCP servers sessions load: names from the user's MCP setup, or `cmux-cua` under cmux. Every other server is blocked |
| `plugins` | array of strings | `[]` | The `<plugin>@<marketplace>` ids sessions keep enabled. Every other enabled plugin is turned off, except Claude Code's own (`@builtin`) |

- `--effort` and `--model` override `model` and `effort` for one run. Follow-up sessions without their own keys take the values after that override.
- Sessions never load the claude.ai-synced skills; no key changes that.
- Names in `mcp_servers` and in `plugins` are unique. A name that matches no server or plugin is not an error, so check each one against `claude mcp list` and `claude plugin list`.

## Errors
Each error prints `run_plan: <file>: <what>` and stops the run before any worktree, branch or run folder is created. `<what>` starts with the key path when there is one: tables are joined with dots and entries are counted from 1, as in `approval.option` or `gates[2].run`.
- The file is missing.
- A TOML syntax error, with its line and column.
- An unknown key, at the top level or in a table or entry.
- A value of the wrong type, an empty string, or a string on several lines.
- A missing key of `[approval]`, `[review_gates]` or `[end_checks]`, or an entry without `name` or `run`.
- No `[[gates]]`, or an empty `gates` array.
- A name used twice in `[[setup]]` or in `[[gates]]`.
- An unknown placeholder, or a `plan_folder` or `run_id` that breaks the rules above.
- A `base` with whitespace or a leading `-`, or a tool given as a path.
- An approval option of the wrong shape, or one of the script's own options.
- A model with whitespace or a leading `-`, an effort that isn't one of the five levels, a server or plugin named twice, or a plugin that isn't a `<plugin>@<marketplace>` id.
- A `python3` older than 3.11.
