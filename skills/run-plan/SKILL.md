---
name: run-plan
description: Run a feature plan's steps unattended with the shared `run_plan.sh` from this session, relaying its gates to the user. Use when the user asks to run, execute or automate a plan's steps unattended, including from Remote Control.
---

# Run a plan unattended

`${CLAUDE_SKILL_DIR}/run_plan.sh` implements the steps. Its header lists the options, and the repo's `.claude/run-plan.toml` configures them. This session only starts it and relays its gates. Never edit the worktree, answer a gate yourself, or read the step logs unless the user asks.

1. Run `${CLAUDE_SKILL_DIR}/run_plan.sh --describe` in the repo. On an error, show it and stop.
2. Take the plan folder and the options the user names, from the ones it lists. Don't ask about options they didn't mention. When it lists end-of-run checks, its note about `--to` and `--from` applies.
3. Run `${CLAUDE_SKILL_DIR}/run_plan.sh --relay <options> <plan folder>` with Bash `run_in_background: true`. A run lasts hours; don't poll it, its exit notifies you.
4. When it exits:
   - **0, done:**
     - send a push notification;
     - report the commits, the token lines (`tokens by step` and `total`) and the done line the run printed;
     - publish each review page it lists as passed without a gate, as in 5, and give their links;
     - give the end-of-run checks it lists, for the user to run.
   - **3, a gate:** send a push notification naming what's needed, phrased like the `--describe` notification example. Read `gate.md` at the path the run printed, and ask with `AskUserQuestion`: the gate's options, its recommendation first, plus "Stop the run". Then rerun in the background with the same options and `--from <step> --answer '<answer>'`, quoted for the shell: the choice's label, with the user's notes when they add any. On "Stop the run", don't rerun; say the same command resumes it later.
     When the gate asks the user to play, run or look at the app, they don't know the worktree's path and may see only the question. Put the full command that opens it, with absolute paths, in the question itself, and offer "Open it for me" as an option. On that choice, run the command in the background, then ask for the answers in a second question.
   - **4, a start-up question** (the worktree or branch already exists), printed on stderr: ask it; on yes, rerun with `--yes`.
   - **Any other code:** show the error lines and the log path, and ask how to go on.
5. A gate's `review:` line names a review page, copied under the run folder with the files it references. Read the page whole, publish it as a new private Artifact with those files (`files`, at their paths relative to the page), and put the link in the question. A page that ends in a summary to paste back is answered with that summary, through the question's Other.
