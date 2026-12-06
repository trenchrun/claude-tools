---
name: tdd
description: Test-driven development and the testing policy - what is tested, at which level and at what cost, and how to write tests before the code. Use when writing or changing tests.
allowed-tools: Bash(${CLAUDE_SKILL_DIR}/notes.sh *)
---

# Test-Driven Development

Tests come before the code, one behavior at a time. The policy decides what must be covered, what isn't, the levels, the cost rules and the retirement rule; the method applies it.

The project's notes, under This project at the end, hold its levels, the items it must cover, its costs and its commands. Where they differ from the general rules here, the notes win.

## Policy

### Levels

A test lives at the lowest level that can observe its behavior.

### Must be covered

Besides the project's items, in its notes:
- Regressions: a fixed bug gets a test at the lowest level that reproduces it.

### Not covered

- **Look:** colours, sizes, positions, CSS, layout. They are judged by eye.
- **Plumbing:** pass-throughs and wiring without logic.
- **A behavior already covered at a lower level.**

### Cost

- No test depends on the clock or the locale; "now" is passed in.

### Retiring tests

- A test may be removed or merged when:
  - the behavior it covers is removed or redesigned, and the plan step names it;
  - it falls under Not covered;
  - another test covers the same behavior at a lower level.
- The change that retires tests lists each retired or merged test with its reason, for the user to approve.
- No test is weakened, skipped or deleted to make a change pass. A new behavior that conflicts with an existing test stops the work for the user's decision, unless the plan step names that test for retirement.

## Method

### What a good test is

Tests verify behavior through public interfaces, not implementation details. Code can change entirely; tests shouldn't. A good test reads like a specification: "a merge's second parent takes the first free lane" tells you exactly what capability exists, and it survives refactors because it doesn't care about internal structure.

- Tests behavior callers care about, through the public API only
- Name describes WHAT, not HOW
- One logical assertion per test

### Choosing the seams

Test only from the public API. When the plan step names the contracts and the tests to add, those are the seams: test them without re-confirming. When it doesn't, or the shape of the interface is itself in question, propose the seams and confirm them with the user using `AskUserQuestion` before writing tests.

Before writing a test, check its behavior against Must be covered and Not covered. Write it only if it falls under the first and not the second.

### Choosing the level

1. A rule, a parser or a calculation: a unit test on its pure module. When the logic sits in a view or in framework code, move it into a pure module first and test it there.
2. What exists only against a real external system: an integration test.
3. What the project reviews rather than tests: no test. The notes say how it is reviewed.

### Keeping tests cheap

- Recorded fixtures are re-recorded with the project's tool, never edited by hand.
- Integration tests build their setup with the project's shared helpers, which isolate it from the user's environment. Extend them when a test needs a shape they can't build.
- Shared setup that tests leave unchanged is built once per suite; a test builds only what it changes.

### Anti-patterns

- **Implementation-coupled**: mocks internal collaborators, tests private helpers, or verifies through a side channel (reading a temp file the code wrote instead of its return value). The tell: the test breaks when you refactor but behavior hasn't changed.
- **Tautological**: the assertion recomputes the expected value the way the code does (a lane index derived with the same algorithm, a golden value computed by hand the same way, a constant asserted equal to itself), so it passes by construction. Expected values come from an independent source of truth: a known-good literal, a worked example, git's documentation.
- **Seed hunting**: a test that passes only for the seed someone tried until it worked. Set the case up by hand, or assert something that holds for any seed.
- **Horizontal slicing**: writing every test for the step before any implementation. Tests written that far ahead verify imagined behavior and lock in structure before the implementation is understood. Work in vertical slices instead.

### The loop

A slice is one behavior: a public function or a coherent rule, with its test cases (the main case plus each boundary that changes the outcome).

1. Write the slice's tests.
2. Write only the code those tests need. No speculative features.
3. Run the slice's tests once, with the narrowest test command the notes name, and fix until green.

- Run the tests red first only when they target existing code and could pass by accident, or reproduce a bug. For new code, skip the red run.
- If a new behavior conflicts with an existing test, stop and ask the user using `AskUserQuestion`, unless the plan step names that test for retirement. Never edit the existing test just to make it pass.

## This project
!`${CLAUDE_SKILL_DIR}/notes.sh "${CLAUDE_PROJECT_DIR}" tdd`
