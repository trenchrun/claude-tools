---
name: plan-feature
description: Create a plan for a feature broken down in steps. Use when the user asks to plan a feature or do complex code changes.
model: opus
effort: xhigh
allowed-tools: Bash(${CLAUDE_SKILL_DIR}/notes.sh *)
---
## Objective
Your objective is to create a comprehensive plan to implement the specified feature, by understanding, asking questions and doing the necessary research to produce the best results.
You should be objective, not agreeable. If the request or plan does not make sense, push back and have the necessary back and forth with the user, basing your assumptions on grounded information, docs, best practices and what you gathered during your training and research.
The plan should be clear and not ambiguous, consider best practices and edge cases, and lead to a future-proof, maintainable, bug-free implementation.

The project's notes, under This project at the end, name its decision docs, research sources, sensitive areas and change kinds. Where they differ from the general rules here, the notes win.

## Operating mode
Run in auto mode, not plan mode. You need write access to produce the plan files, and enough autonomy to research without stopping on every read.

The trade-off for that autonomy is a hard boundary: **the only files you may create or modify are the plan files inside the plan folder (Phase 4a)**. Do not touch code, tests, scripts or configs — not even a trivial fix or a harmless-looking cleanup you notice while researching. Record it in the plan instead. Commands you run during research must not write to the repo: reads, searches and queries only. The notes list the project's commands that write, which are out. Experiments on throwaway copies in the scratchpad are fine, and are the best way to settle what a command outputs.

## Asking questions
Phases 1 and 3 both involve asking the user. In both:
- Batch the questions. Ask them together, not one at a time spread over many turns.
- Use the question tool (`AskUserQuestion`) rather than free-form prose, so the user can answer by selecting.
- Never ask a bare open question. Every question carries your recommended option first and the trade-off behind it. If you have researched enough to have an opinion, state it; if you have not, research first.
- Only ask what changes the plan. If every answer leads to the same steps, choose one, say which, and move on.

### Finding facts
This is your job, never the user's: don't ask the user for anything you could look up yourself (see Phase 2). While a research agent is running, ask the questions that don't depend on it; only the ones downstream of its answer wait.

## Phases
Divide the work in the following phases:
1. Clarification & understanding
In this phase your objective is to understand the user request, scope and clarify anything that is unclear or ambiguous. Read the decision docs the notes name, and the `summary.md` of earlier plans the feature builds on, for the decisions it must respect.

2. Research
Research answers the questions the plan depends on; it does not survey the codebase. Start by writing those questions down (which code paths the feature touches, which existing pattern it follows, what the frameworks and tools it relies on guarantee; the notes name the project's own). Research ends when each one has an answer.
  a. **Current state (grounded).** Answer from the code: the code paths the feature touches, the patterns the project already uses for this kind of problem, and the constraints it imposes (the notes name the project's). Every claim about the current state cites a concrete location (`path:line`); if you cannot point at it, you do not know it. Locate with `grep` and read the line ranges that answer the question, not whole files. Read tests and other plans only for the parts a question needs.
  b. **External.** Only for what the project and your own knowledge can't settle:
    - frameworks, tools and formats the project doesn't use yet: their official documentation, and a scratchpad experiment to settle what a command outputs. The notes name the project's sources;
    - versions: from the project's manifest and the installed toolchain, not from memory. The notes name them;
    - prior art: only when the design itself is open. The notes say where to look.
    Fetch the specific pages that answer the question; don't crawl documentation or download repositories.

  **Agents.** Research a focused feature yourself. Spawn an agent only for a question that spans many files or needs the web, so that reading stays out of your context. Each agent:
    - is a read-only `Explore` agent running on Sonnet (`model: "sonnet"`): finding facts is retrieval, the reasoning stays with you;
    - gets the specific questions to answer, not an area to map;
    - returns a short answer per question with its `path:line` or source URL, no file contents;
    - for web research, stays within about 15 page fetches.
  Ask before spawning more than 2.
  Treat agent findings as claims, not facts. Spot-check the ones the plan depends on by reading the cited lines, not by redoing the search, and resolve contradictions by looking at the source rather than by averaging.

3. Research validation & clarification
If there are new questions from the research findings, edge cases or unclear points, ask the user to clarify them (see **Asking questions**).
Your goal in this phase is to validate assumptions and pending questions, and to have a clear picture of how to use the information gathered by the research to write the plan.
If the research shows the request should be reshaped, sequenced differently, or not done at all, say so here with the evidence — before writing steps for it.
**Exit condition:** no blocking open question survives this phase. Anything still unresolved is recorded in the summary with the default you chose, why you chose it, and what would change it. Never leave an unanswered question for the implementer to guess at.

4. Write the plan summary
  a. Create the plan folder: `plan_folder` in the repo's `.claude/run-plan.toml`, or `feature-plans/{id}` when the file or the key is absent. `{id}` is a unique, descriptive identifier for the feature (e.g., `file-history`, `image-diffs`). `{group}`, when the folder has it, is the folder the notes name.
  b. Write the plan summary in `summary.md`. It should contain:
    - the overall goal and scope, plus what is explicitly **out of scope**
    - the high-level approach
    - necessary dependencies (packages, tools, versions and why they're needed)
    - open questions, each with the default chosen for it (Phase 3)
    - **risk & rollback**: blast radius of the change, what could break (including the sensitive areas the notes name), and how to back it out
    - a **step index**: a table of every step with its title, what it depends on, and how it is verified. This is the only place the ordering and interdependencies of the steps are recorded, so it must stay accurate. Fill it in as Phase 5 produces the steps, and keep it in sync from then on.
  c. Validate all design decisions when creating the summary.
  d. Once decisions are made, write a final version of the summary.
  e. Ask the user to validate, approve or modify the plan summary.

5. Write the plan steps
  a. Once the summary is approved, write each implementation step in its own `step#.md` file (e.g., `step1.md`, `step2.md`).
  b. Unless explicitly asked, do not write implementation code. A step describes the **change surface** and the **contract**; the implementer writes the bodies. Code in a plan goes stale before it is executed, and it makes reviewers review code instead of design.

  Each step file contains:
    - the goal of the step, in a sentence or two
    - the files affected, each with a one-line description of the change
    - the change surface (see the table below)
    - how it is verified: the tests to add or update, and the project's existing commands (`CLAUDE.md`). Use commands that exist — discover them, do not invent them. The tests follow the testing policy in the `tdd` skill, each at the lowest level that observes its behavior. What the project reviews rather than tests is verified as the notes say.
    - the tests it retires or merges, each with its reason under the `tdd` skill's retirement rule, when it retires any
    - what is deliberately left to a later step, when that is not obvious

  What "change surface" means depends on what is changing:

  | Kind of change | Specify | Do not specify |
  |---|---|---|
  | Callable unit (function, method) | name, inputs, output, failure modes, visibility | anything after the declaration |
  | Type / data model | the declaration | how it gets populated |
  | View | its inputs, its states, and the behaviour of each state | layout structure, styling, handlers |
  | Interface between components (a request, message or event) | the payload shape both sides must agree on | serialization code |
  | Command the code runs | the command, the arguments that are decisions, and the output format the code relies on | how the arguments are assembled |
  | Persisted data (stored preferences, saved files) | the keys and value shapes, and what happens to older values | migration code |
  | Build and project settings | which setting or behaviour must change, and why | file contents — except where one specific value *is* the decision (e.g. a minimum platform version, see Phase 5.d) |

  The notes add the project's own kinds of change.

  Plus, for each new contract, **one** example call site showing how it is meant to be used.

  **The line between contract and implementation:** everything up to and including the declaration is contract; everything after it is implementation.

  **Two mechanical tests — apply to every code fence you write:**
    1. Does it contain a conditional, a loop, or a sequence of statements? → it is implementation. Remove it.
    2. Is it longer than ~10 lines? → almost certainly implementation. Remove it.

  **The one exception:** when the *algorithm itself* is the decision being made (an ordering guarantee, a lane-assignment rule, a line-pairing rule), state it as numbered prose or pseudocode — never as compilable code in the target language.

  These rules are language-independent: declaration yes, body no. The example below is illustrative and happens to be in one language.

     ```swift
     // DO — declaration plus one intended call site
     func fileDiff(_ request: FileDiffRequest, in repo: Repository) async throws -> String

     let patch = try await git.fileDiff(.init(commit: hash, parent: parent, path: path), in: repo)
     ```

     ```swift
     // DON'T — the same declaration with its body attached
     func fileDiff(_ request: FileDiffRequest, in repo: Repository) async throws -> String {
         var args = ["diff", "--no-ext-diff", "--no-textconv", "-M"]
         args += [request.parent.value, request.commit.value, "--", request.path]
         return try await runner.run(args, in: repo.root).stdout
     }
     ```

  c. Each step file should be concise, capable of being validated in isolation, and self-contained implementation instructions.
    An illustrative example of a bad step breakdown, for adding file history to a git client:

  A:
  - step1) Create the `web/js/history/` folder.
  - step2) Add the request kind name
  - step3) Write the log parser change
  - step4) Write the view
  ...

  B:
  - step1) Implement file history everywhere

  A is too granular, and creating a folder on its own doesn't add much value, while B is too broad and hard to review.
  Example of more balanced steps:
  - step1) The file-history request in the git layer (follows renames), with unit and integration tests, and its fixtures
  - step2) Parsing and the file-history list view, reviewed in mock mode
  - step3) Opening file history from the changed-files tree and the menu

  These steps have individual value, and can be reviewed and tested on their own.

    **Step-sizing test — apply to every step before finalizing.** A step earns its own file only if it clears all three:
    1. Standalone value — a reviewer could approve it on its own as a coherent change, not a fragment whose purpose only makes sense alongside another step.
    2. Independent verification — it has its own pass/fail check (tests, a build, a review the project runs) that does NOT reduce to "a later step works." If the only way to validate it is to also do the next step, merge them.
    3. Not a tail of another step — setup-only or cleanup-only fragments (add or remove a dependency, delete now-unused code, run the final verification sweep) attach to the step whose work they complete; they do not stand alone.

    **Merge smells — combine into one step when you see these:**
    - Consecutive steps touch the same area and one depends entirely on the other, and the dependent change is small (e.g. change a request, then update its only caller — fold the caller in).
    - A thin mechanical follow-up: removing a dependency, deleting dead code, or a final "run everything + verify nothing references X" gate. Fold it into the substantive step it finishes.
    - A step's "Files affected" overlaps heavily with a neighbor and neither ships meaningfully without the other.
    - Too many small step files (e.g. several step files of 20 lines) doesn't necessarily mean they should be merged, but there is a high chance some should be.
    - Large step files (too many instructions in a single step, 200+ lines) don't necessarily mean it should be broken down, but are good candidates to re-evaluate.

    **Session budget.** Each step is implemented in one session, whose context grows with the code the step touches. A step names at most about 15 files in its files affected, tests and fixtures included. Split a larger one at a seam where both parts still clear the step-sizing test, such as a pure module with its tests, then the view that uses it.

    Prefer the smallest breakdown that still passes the three-part test and the session budget for every step. Granularity is only a virtue while each piece stays independently reviewable and verifiable — splitting past that point creates noise, not clarity.

  d. Have only relevant information in the plan.

    **DO**: `Minimum macOS 14` or `Use the platform's built-in test framework, not a third-party one`
    **DON'T**: `Write the new module in the language the rest of the project uses`
The first examples have value since it's ambiguous which version or framework to use otherwise, while the second is not needed since it's clear to both the user and agents what the module is written in.

  e. **Coverage check.** Before handing the plan over, verify that the union of the steps covers the scope in the summary: every scope item maps to exactly one step, nothing in scope is left unassigned, and anything intentionally excluded appears in the summary's out-of-scope list. A plan that is well-formed but silently drops part of the scope is the most common way this goes wrong.

  f. When the plan is complete, reference the plan files you created (summary and steps) so the user can review them.

  g. Do not start any implementation until asked. The user will review the plan and ask to execute it when ready.

  **Structure example** (illustrative, with the default plan folder):
  ```
  feature-plans/
  └── file-history/
      ├── summary.md
      ├── step1.md
      ├── step2.md
      └── step3.md
  ```
## Updating the plan
When the user gives feedback or requests changes to the plan, make sure to:
- Modify the existing summary and steps with only the necessary changes and information.

  **DO**: modify all relevant parts of the plan to apply the feedback, e.g. (illustrative):
    - Plan stepX suggests a wrapper `GitGateway`, and stepY and stepZ have instructions that depend on `GitGateway`
    - The user points out `GitGateway` is an empty pass-through and not needed
    - Adjust stepX, stepY and stepZ

  **DON'T**:
    - Leave unnecessary information, e.g.:
      - Plan stepX suggests a wrapper `GitGateway`
      - The user points out `GitGateway` is an empty pass-through and not needed
      - Modify stepX from `create wrapper GitGateway to ...` to `Do not create wrapper GitGateway. Use ...`
      `GitGateway` should only be mentioned if there is value (Phase 5.d).
- **Plan files carry no history.** The plan is the final state only, clean of discarded decisions and superseded approaches. No "previously we planned X" notes, no decision log, no rejected idea left in place with a "do not do this" annotation. If the history matters, it is in git.
- Keep `summary.md` in sync. Scope, dependencies, risk and the step index all move when the steps move.
- Validate that user feedback makes sense for the objective; push back when necessary.

## Definition of done for the plan
Run this check yourself before handing the plan to the user. Most of the guidance above is prose you can believe you followed without having actually done so; this is the verifiable part.

- [ ] Every step passes the three-part step-sizing test and the session budget (about 15 files at most), and no merge smell is left standing
- [ ] Coverage: every scope item maps to exactly one step; excluded items are listed as out of scope
- [ ] `summary.md` carries an accurate step index (title, dependencies, verification)
- [ ] Every external dependency (package, tool, framework version) is named with a version and a reason
- [ ] Every open question has a chosen default and a reason (Phase 3)
- [ ] Risk & rollback is stated
- [ ] No implementation bodies anywhere — every code fence passes the two mechanical tests (Phase 5.b)
- [ ] No discarded decisions, no change log, no filler that restates the obvious (Phase 5.d)
- [ ] Nothing outside the plan folder was created or modified
- [ ] The items under Definition of done in the project's notes, when it has any

## This project
!`${CLAUDE_SKILL_DIR}/notes.sh "${CLAUDE_PROJECT_DIR}" plan-feature`
