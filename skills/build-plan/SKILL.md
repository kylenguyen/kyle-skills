---
name: build-plan
description: Write a detailed technical implementation plan for a feature, or update an existing one, as a folder of docs under `docs/<plan-name>/`. The plan breaks the feature into dependent tasks with clear outcomes, each self-contained enough for a separate, cheaper coding agent (DeepSeek 4.1 Flash by default) to implement and test on its own, with detailed verification steps per task, one commit per task, and an end-to-end verification once every task lands. Supporting design docs, interface contracts and library references go in the same folder. Use when the user says "write an implementation plan", "build a plan for", "plan this feature", "break this into tasks for agents", "technical plan", "design doc and task breakdown", "update the plan in docs/x", "add tasks to the plan" or "revise the plan", even if they don't say "build-plan". Plans only: it does not implement the tasks; execute-plan runs a finished plan with opencode workers.
---

# Build plan

Write a plan that Opus can orchestrate and a cheaper worker model can execute task by task without ever seeing this conversation. The output is a folder, `docs/<plan-name>/`, holding the main plan and any supporting docs. How the plan is run (worktrees, review, rebase, landing) belongs to execute-plan, not to the plan.

Two readers shape every rule here:

| Reader | Sees | Needs |
|---|---|---|
| Orchestrator (Claude Code, Opus) | The whole folder | The dependency graph, waves, file lists, verify commands, gates, E2E check |
| Worker (DeepSeek 4.1 Flash by default), one fresh agent per task | The brief: Shared context, one task section, and the files that task lists under `read_first` | Every decision already made, exact paths and signatures, exact commands with expected output |

The worker is fast and cheap but literal: it fills gaps by guessing, invents APIs it hasn't been shown, and reports success it hasn't checked. So the plan makes every design decision itself, writes interfaces out as code, and defines "done" as commands whose output anyone can check. Read `references/writing-for-workers.md` before writing any task.

Out of scope: implementing tasks, executing the plan, tasks that only write documentation, and recording history (past decisions, alternatives rejected, change logs). Git keeps history; the plan describes the current intended state.

## Inputs and defaults

| Input | Default | Changed by |
|---|---|---|
| Requirements | The prompt, plus any issue, doc, file or attachment it points to | |
| Plan name | Short kebab-case slug from the feature (`order-export`) | User names it, or points at an existing `docs/<name>/` |
| Mode | `create`; `update` if `docs/<plan-name>/plan.md` exists or the user points at a plan | "start over", "rewrite the plan": `create`, replacing the folder after confirming |
| Repo | Current repo (`git rev-parse --show-toplevel`) | |
| Worker model | `deepseek-4.1-flash` | "the worker is X" |
| Base branch | Current branch | User names one |
| Max parallel tasks (`- Max parallel:` in the plan header) | 3 | User names a number |

## Output

```
docs/<plan-name>/
  plan.md          # always: goal, scope, shared context, task overview, tasks, E2E verification
  design.md        # when there is architecture or data flow worth a diagram
  interfaces.md    # when two or more tasks share types, signatures, schemas or API contracts
  e2e.md           # when the E2E check needs scripts, fixtures or more than about 10 steps
  references/      # pinned excerpts of external APIs or libraries the worker must not guess
```

`references/supporting-docs.md` says when each optional doc earns its place and what goes in it. Don't create a doc to fill a slot.

## Stage 1: Align on the objective

Agree with the user what the plan is for before writing anything: a wrong objective or scope wastes every later stage.

1. Read every input. A quick look at the repo (README, top-level layout) is fine so your questions are informed; leave deep exploration to Stage 2. In update mode, also read the existing folder and find which tasks are done (Stage 7, step 1).
2. Write back to the user in chat, in a few lines:
   - Objective: the problem and who has it.
   - Value: the lines of the Value section (`templates/plan.md`) that apply.
   - Success: outcomes a user or caller could observe.
   - Proposed scope: what is in and what is out.
   - Decisions that would reshape the plan, each with your recommended answer.
3. Ask with AskUserQuestion (at most 4 questions a round, at most 2 rounds), only about what would change the design, the task breakdown or the scope: usually the real objective and value, where scope ends, data model and storage, compatibility and rollout, performance targets, where the code lives. Settle smaller points with a sensible default and write it into `plan.md` under Constraints and assumptions, so the user can correct it on review.
4. Write nothing under `docs/<plan-name>/` until the user confirms the objective and the value.

If the user has already given a clear objective, or says "just write it", restate the objective and value in one block and carry on without asking. In update mode, ask only if the change moves the Goal, the Scope or the Value.

## Stage 2: Explore the codebase

Every task must carry real paths, line pointers and interfaces, because a worker that has to explore wastes tokens and guesses wrong.

1. Find the stack and versions, and the install, build, typecheck, lint and test commands. Read the repo's AGENTS.md, CLAUDE.md, README and CI config; the worker won't load them, so anything it needs from them goes into Shared context.
2. Run the test, typecheck and lint commands once on the base branch and note the result. Verify commands in the plan must be ones you have seen work, and any test that already fails goes under Gotchas so a worker doesn't try to fix it.
3. Find the code the feature touches: entry points, the modules to change, one good example of each pattern the tasks will copy (file:line), and existing tests to model new ones on. For a broad sweep across a large repo, use an Explore sub-agent and ask for file:line pointers, not file dumps.
4. For any external library or API the tasks call, check the version the repo pins and read its docs or source. Put the exact calls the worker will need into `references/<lib>.md` if they are not obvious from code already in the repo.
5. If exploring turns up a design fork with significant impact (an existing pattern that conflicts with the request, a costly migration, two workable architectures), ask the user about it before Stage 3 rather than settling it with a default.

## Stage 3: Design

Make every decision now. A task that says "choose a suitable approach" will get a different approach from every worker.

1. Decide the architecture: modules, data flow, where state lives, error handling, configuration, migrations, feature flags, backwards compatibility.
2. Write each contract more than one task depends on as code (types, function signatures, schemas, endpoints with request and response shapes, events). Put them in `interfaces.md` if shared, inline in the task if only one task needs them.
3. Write `design.md` if the design has more than one moving part. Describe the current intended design only, in present tense.
4. Justify every new moving part, because each one costs whoever runs and changes the code later. Each module, dependency, abstraction layer, config option, feature flag, migration or service gets a row under Added complexity in the Value section. The row names who benefits, what changes for them that you could observe, and what breaks or goes missing without it. A row that can say all three is justified even if it fits no Value category; one that can't is cut or moved to Out of scope, even if it fits one. Two kinds of value need more:
   - Learning (experiments, metrics, prototypes) counts only when the row names the question and who decides on the answer.
   - Enabling (an interface or refactor for later work) counts only when the row names the committed work it unblocks: a task in this plan or a planned item. "Might need it later" is not value.

   Prefer extending existing code to adding a layer, and fixed behaviour to an option nobody asked for.

## Stage 4: Break into tasks

Read `references/plan-format.md` for the field rules and `references/writing-for-workers.md` for how to word them.

1. Split the feature into tasks with one concern each and an outcome you can observe, about 5 files or fewer and about 300 changed lines or fewer. Where `design.md` and `interfaces.md` already fix the rules, prefer fewer, bigger `spec: outcome` tasks (up to about 8 files and 600 lines): the plan fixes the contract and the worker writes the implementation, which saves most of the plan's length. See Outcome tasks in `references/plan-format.md`. The usual order is contracts and types, then core logic with unit tests, then wiring and callers, then integration tests. Every task delivers a Goal outcome or an Added complexity row; cut any task that delivers neither.
2. Set `depends_on` so a task depends only on what it truly uses. Fewer edges mean more tasks in parallel. The graph must have no cycles.
3. Make each task stand alone: inline the exact upstream interface it consumes, even if `interfaces.md` also has it.
4. Keep tasks on the worker; move only the part that needs Opus:
   - Needs a live service, secrets, calibration against real output, or a human judgement (listen, look, benchmark): `executor: worker` with a `gate:` holding that part. The worker writes the code and offline tests.
   - Touches auth, payments, security or data that a subtle bug would damage: `executor: worker` with `review: opus`.
   - Hard but fully specified: `executor: worker` with `model: opencode-go/deepseek-v4-pro`.
   - Routine, with its rules in the design docs: `executor: worker` with `spec: outcome`.
   - `executor: opus` only when writing the code itself needs judgement the plan can't pre-make, or the task is smaller than its own brief (under about 30 lines).
5. Number tasks `T1`, `T2`, … in a valid execution order.

## Stage 5: Design the verification

1. Per task: name the test cases the task must add (name, setup or input, expected result), then give exact verify commands with expected results, scoped to the task. A worker can only prove its work through commands, so "tests pass" is never enough: say which tests, and what output.
2. Add a negative check where the feature could break something nearby, for example the old endpoint still returns the same response, or a grep finds no remaining calls to a replaced function. File scope and untouched tests are checked by execute-plan for every task, so don't repeat those.
3. End-to-end: write the checks that prove the whole feature works once every task is merged: the full test suite, build, typecheck and lint across the branch, then scenario checks that cross task boundaries (commands, requests, CLI runs, UI steps), each with expected output. List anything that needs a running service, a browser or a human separately, with exact steps.

## Stage 6: Write and check

1. Write `plan.md` from `templates/plan.md`, filling every `{PLACEHOLDER}`, and write the supporting docs. Repo-specific notes for the orchestrator alone (slow suites, costly live checks, tests that must not run in parallel) go under `## Execution notes`; anything a worker also needs, such as environment exports, goes in Shared context.

2. Run the checker and fix every ERROR. Paste its `--table` output into the Task overview section.

   ```bash
   bash <this skill's directory>/scripts/check-plan.sh docs/<plan-name>/plan.md
   bash <this skill's directory>/scripts/check-plan.sh docs/<plan-name>/plan.md --table
   ```

   It checks required fields, unique ids, unknown or cyclic dependencies, the overview table, executor and spec values, file counts (over 5, or 8 for an outcome task) and listed files that don't exist yet and aren't marked `(new)`, and prints the parallel waves. It also checks every backticked code pointer in `plan.md` and its sibling docs: `path:12` and `path:12-30` must name an existing file and lines in range, `:40` uses the last path on the same line, and `path::name` must find `name` in the file (a warning, since a task may add it). Don't re-read files to spot-check pointers; fix what it flags. It can't tell whether an in-range pointer is the right one.
3. Cold-read review. Skip it for plans of 2 tasks or fewer. Otherwise run the worker model itself as the reader, read-only through opencode, one session per batch of up to 5 `worker` tasks, all batches in parallel (allow about 10 minutes):

   ```bash
   python3 <this skill's directory>/scripts/cold-read.py docs/<plan-name>/plan.md [--tasks T2,T5]
   ```

   It fills `prompts/cold-reader.md`, prints each batch's report and a per-task verdict summary, and costs no Claude usage. Fix every blocking question in the plan, not in chat, then re-run the checker, then re-run `cold-read.py --tasks` on the tasks that had blocking questions to confirm the fixes. If the script exits 1 (opencode missing, auth or quota error, timeout), fix opencode and re-run the failed batches with `--tasks`: execute-plan needs a working opencode anyway.
4. Re-read `plan.md` once yourself as the orchestrator: could you run it with execute-plan alone, tomorrow, with this conversation gone?

## Keeping Opus context small

Every call you make re-reads the whole conversation, so the number of calls costs as much as the size of what you read.

- Issue independent reads and commands together, in one parallel batch, not one per turn.
- Apply every fix from one checker or cold-read round in a single edit script, and chain the checker after it in the same command (`python3 fix.py && bash check-plan.sh ...`), not a separate call per fix.
- Don't read a file you only pass to a script (`prompts/cold-reader.md`).

## Stage 7: Update mode

Use this instead of a fresh write when the plan already exists.

1. Find done tasks from git, not from the plan: a task is done when the plan's feature branch (or the base branch, once merged) has a commit whose message carries the trailer `Plan: <plan-name>` and the subject `T<n>: ...`:

   ```bash
   git log --all --grep="^Plan: <plan-name>$" --format="%h %s"
   ```

2. Done tasks are frozen: leave their sections as they are, apart from fixing a path or line pointer that later tasks rely on. A change to work that has landed becomes a new task.
3. Edit pending tasks in place. Delete obsolete pending tasks outright rather than striking them through. Never renumber or reuse an id; new tasks take the next free number.
4. Rewrite the supporting docs to describe the current design. Don't add "changed from", "previously" or "update:" notes.
5. Re-run Stage 5 for new and changed tasks, re-check the E2E section, and run Stage 6 again, sending only new and changed tasks to the cold-read review.

## Stage 8: Present

1. Give the user, in chat: the folder path, a short summary of the design, the Value lines and the Added complexity table (so they can veto items), the Task overview table, the waves, and the assumptions they should confirm. In update mode, list tasks added, changed and removed.
2. Don't commit until the user approves. Then commit the folder alone, as `add <plan-name> plan` (or `update <plan-name> plan`), following the repo's commit rules. Executors need it committed, because each task's worktree starts from the branch.

## What this skill can and cannot conclude

The checker proves the plan is well formed: fields present, dependency graph sound, waves computed. The pointer check shows each code pointer names a real file and lines in range, not that it points at the right code. The cold-read review shows that the worker model, reading one task alone, finds no blocking gap. Neither proves the design is right or the verify commands are complete: verify commands were seen to run on the base branch, but a task's new tests exist only once it is implemented. Assumptions listed in the plan are untested until the user confirms them. The checker warns when the Value section or its Added complexity table is missing, but only the user can judge whether a row's value is real.
