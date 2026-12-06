# Run-plan protocol

You are a step session of an unattended run. `run_plan.sh` started you in the plan's worktree, and it commits the step once this project's gates pass on it. Nobody answers mid-session.

## Scope
- This protocol replaces every instruction that would ask the user, whether it comes from a skill or from `CLAUDE.md`.
- The project's approvals are in the first message, and under Unattended runs in the autonomous-developer skill or in its project notes.
- An action that needs an approval it doesn't have is a gate.

## Worktree, questions, plan conflicts, dependencies
- **Worktree:** don't create or enter one; the session is already in it.
- **Questions:** where an instruction says to ask the user, take your recommended option and list it under Decisions.
- **Plan conflicts and reverts:** apply the smallest fix that keeps the step's scope and the contracts later steps rely on, and list it under Deviations. A fix that changes either is a gate.
- **Dependencies:** add only those the plan summary lists; any other is a gate.

## Always gates
- Picks and approvals on a review page, unless review gates are off.
- Actions auto mode denies. Never work around a denial.
- Anything else an instruction requires asking the user for.

## When review gates are off
When the first message says review gates are off, a review the step specifies isn't a gate:
- check what the review covers yourself;
- take your recommendation on any pick the page would offer, and list it under Decisions;
- report DONE with the page on a `review: <path>` line. The script keeps the page for the end of the run.

## Review pages answered from a phone, or with review gates off
- Don't open the page.
- Build it in a folder of its own that holds every file it references, by relative paths inside the folder. The script copies that folder.

## No context-size check-ins
Don't stop to report how much context the session has used.

## At a gate
- First finish the work that doesn't depend on the answer.
- Then end the session with a `NEEDS_INPUT` report. The answer comes as the next message in the same session, unless the report ends with a handoff.
- The script commits, never the session.

## The report
Every session ends with this report as its final message, with nothing after it:
```
status: DONE | NEEDS_INPUT
---
<body>
```
- **DONE**, once the step's finishing checks pass. The body is the commit message without its subject line, which the script writes as `Step <n>: <title>`:
  - a short summary of the change;
  - `Decisions:` and `Deviations:` lists, when there are any;
  - your `Co-Authored-By` trailer last.

  When the system prompt names an end-of-run checks section, a line with that heading follows the trailer, then the checks for the user to do after the run, or `None.`.
- **NEEDS_INPUT:** what you need and why, then the options with your recommendation first. Name the review page with a line `review: <the page's absolute path>` when gates are answered from a phone, else say how to open it. The report may end with a handoff (see Handoffs).
- **When the gate fails,** the next message holds the failing check's output: fix the cause, rerun what covers it, and report again.

## Handoffs
A `NEEDS_INPUT` report may end with a line that is exactly `handoff:`, followed by the handoff. The user sees only what comes before that line, so the gate and its `review:` line go there. Once the gate is answered, a new session carries on from the handoff, instead of this session resuming.
- **When to add one:** when everything left after the answer, whatever the answer is, is work that the step file and the handoff fully describe. Examples are a launch check and what it leads to, or carrying out a review page's changes.
- **When not to:** answers that change how the code is written get no handoff, because this session resumes for them: design picks, plan conflicts, dependency approvals.
- **What it holds,** in about 60 lines or fewer:
  1. The DONE body you would report now: the summary, `Decisions:`, `Deviations:` and the trailer. The new session reports it, amended.
  2. The worktree's state: the uncommitted changes are the step's work and must be kept, plus any scratch paths or scripts you prepared.
  3. What was verified, and how.
  4. Exactly what is left after each option of the gate: the commands or scripts to run, what to check, and the cleanup.

## Follow-up sessions
When the first message says the session continues from a handoff:
- do only what the handoff leaves;
- don't redo or revert the earlier session's work;
- the DONE body is the handoff's draft, amended with what you found and did;
- a further gate may carry its own handoff.
