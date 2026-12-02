---
name: build-plan
description: Write a detailed technical implementation plan for a feature, or update an existing one, as a folder of docs under `docs/<plan-name>/`. The plan breaks the feature into dependent tasks with clear outcomes, each self-contained enough for a separate, cheaper coding agent (DeepSeek 4.1 Flash by default) to implement and test on its own, with detailed verification steps per task, one commit per task, a merge and conflict protocol for parallel tasks, and an end-to-end verification once every task lands. Supporting design docs, interface contracts and library references go in the same folder. Use when the user says "write an implementation plan", "build a plan for", "plan this feature", "break this into tasks for agents", "technical plan", "design doc and task breakdown", "update the plan in docs/x", "add tasks to the plan" or "revise the plan", even if they don't say "build-plan". Plans only: it does not implement the tasks; execute-plan runs a finished plan with opencode workers.
---

# Build plan

Write a plan that Opus can orchestrate and a cheaper worker model can execute task by task without ever seeing this conversation. The output is a folder, `docs/<plan-name>/`, holding the main plan, an execution runbook and any supporting docs.

Two readers shape every rule here:

| Reader | Sees | Needs |
|---|---|---|
| Orchestrator (Claude Code, Opus) | The whole folder | The dependency graph, waves, file lists, verify commands, merge protocol, E2E check |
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
| Max parallel tasks | 3 | User names a number |
| Worktree root (`{worktree-root}` in `execution.md`) | The location the repo's AGENTS.md or CLAUDE.md sets for worktrees, else the repo's parent directory | User names one |

## Output

```
docs/<plan-name>/
  plan.md          # always: goal, scope, shared context, task overview, tasks, E2E verification
  execution.md     # always: orchestrator runbook, worker brief, review and merge protocol
  design.md        # when there is architecture or data flow worth a diagram
  interfaces.md    # when two or more tasks share types, signatures, schemas or API contracts
  e2e.md           # when the E2E check needs scripts, fixtures or more than about 10 steps
  references/      # pinned excerpts of external APIs or libraries the worker must not guess
```

`references/supporting-docs.md` says when each optional doc earns its place and what goes in it. Don't create a doc to fill a slot.

## Stage 1: Understand the request

1. Read every input. Restate the feature to yourself as outcomes a user or caller could observe.
2. List open questions. Ask the user (AskUserQuestion, at most 4 at once) only those whose answer changes the design or the task breakdown. Settle the rest with a sensible default and write it into `plan.md` under Constraints and assumptions, so the user can correct it on review.
3. In update mode, also read the existing folder and find which tasks are done (Stage 7, step 1) before going further.

## Stage 2: Explore the codebase

Every task must carry real paths, line pointers and interfaces, because a worker that has to explore wastes tokens and guesses wrong.

1. Find the stack and versions, and the install, build, typecheck, lint and test commands. Read the repo's AGENTS.md, CLAUDE.md, README and CI config; the worker won't load them, so anything it needs from them goes into Shared context.
2. Run the test, typecheck and lint commands once on the base branch and note the result. Verify commands in the plan must be ones you have seen work, and any test that already fails goes under Gotchas so a worker doesn't try to fix it.
3. Find the code the feature touches: entry points, the modules to change, one good example of each pattern the tasks will copy (file:line), and existing tests to model new ones on. For a broad sweep across a large repo, use an Explore sub-agent and ask for file:line pointers, not file dumps.
4. For any external library or API the tasks call, check the version the repo pins and read its docs or source. Put the exact calls the worker will need into `references/<lib>.md` if they are not obvious from code already in the repo.

## Stage 3: Design

Make every decision now. A task that says "choose a suitable approach" will get a different approach from every worker.

1. Decide the architecture: modules, data flow, where state lives, error handling, configuration, migrations, feature flags, backwards compatibility.
2. Write each contract more than one task depends on as code (types, function signatures, schemas, endpoints with request and response shapes, events). Put them in `interfaces.md` if shared, inline in the task if only one task needs them.
3. Write `design.md` if the design has more than one moving part. Describe the current intended design only, in present tense.

## Stage 4: Break into tasks

Read `references/plan-format.md` for the field rules and `references/writing-for-workers.md` for how to word them.

1. Split the feature into tasks with one concern each and an outcome you can observe, about 5 files or fewer and about 300 changed lines or fewer. The usual order is contracts and types, then core logic with unit tests, then wiring and callers, then integration tests.
2. Set `depends_on` so a task depends only on what it truly uses. Fewer edges mean more tasks in parallel. The graph must have no cycles.
3. Make each task stand alone: inline the exact upstream interface it consumes, even if `interfaces.md` also has it.
4. Keep tasks on the worker; move only the part that needs Opus:
   - Needs a live service, secrets, calibration against real output, or a human judgement (listen, look, benchmark): `executor: worker` with a `gate:` holding that part. The worker writes the code and offline tests.
   - Touches auth, payments, security or data that a subtle bug would damage: `executor: worker` with `review: opus`.
   - Hard but fully specified: `executor: worker` with `model: opencode-go/deepseek-v4-pro`.
   - `executor: opus` only when writing the code itself needs judgement the plan can't pre-make, or the task is smaller than its own brief (under about 30 lines).
5. Number tasks `T1`, `T2`, … in a valid execution order.

## Stage 5: Design the verification

1. Per task: name the test cases the task must add (name, setup or input, expected result), then give exact verify commands with expected results, scoped to the task. A worker can only prove its work through commands, so "tests pass" is never enough: say which tests, and what output.
2. Add a negative check where the feature could break something nearby, for example the old endpoint still returns the same response, or a grep finds no remaining calls to a replaced function. File scope and untouched tests are checked by the orchestrator for every task (`execution.md`, section 3), so don't repeat those.
3. End-to-end: write the checks that prove the whole feature works once every task is merged: the full test suite, build, typecheck and lint across the branch, then scenario checks that cross task boundaries (commands, requests, CLI runs, UI steps), each with expected output. List anything that needs a running service, a browser or a human separately, with exact steps.

## Stage 6: Write and check

1. Write `plan.md` from `templates/plan.md`, filling every `{PLACEHOLDER}`, and write the supporting docs. Write `execution.md` with the script, without reading `templates/execution.md`: it takes the plan name, title, base branch and worker model from `plan.md`'s header. Put repo-specific runbook notes (environment exports, slow suites, costly live checks) in a file and pass it as `--notes`; they land under `## Repo notes`.

   ```bash
   python3 <this skill's directory>/scripts/fill-execution.py docs/<plan-name>/plan.md --worktree-root <dir> [--max-parallel 3] [--notes <file>]
   ```

2. Run the checker and fix every ERROR. Paste its `--table` output into the Task overview section.

   ```bash
   bash <this skill's directory>/scripts/check-plan.sh docs/<plan-name>/plan.md
   bash <this skill's directory>/scripts/check-plan.sh docs/<plan-name>/plan.md --table
   ```

   It checks required fields, unique ids, unknown or cyclic dependencies, the overview table, executor values, file counts and listed files that don't exist yet and aren't marked `(new)`, and prints the parallel waves. It also checks every backticked code pointer in `plan.md` and its sibling docs: `path:12` and `path:12-30` must name an existing file and lines in range, `:40` uses the last path on the same line, and `path::name` must find `name` in the file (a warning, since a task may add it). Don't re-read files to spot-check pointers; fix what it flags. It can't tell whether an in-range pointer is the right one.
3. Cold-read review. Skip it for plans of 2 tasks or fewer. Otherwise run the worker model itself as the reader, read-only through opencode, one session per batch of up to 5 `worker` tasks, all batches in parallel (allow about 10 minutes):

   ```bash
   python3 <this skill's directory>/scripts/cold-read.py docs/<plan-name>/plan.md [--tasks T2,T5]
   ```

   It fills `prompts/cold-reader.md`, prints each batch's report and a per-task verdict summary, and costs no Claude usage. Fix every blocking question in the plan, not in chat, then re-run the checker, then re-run `cold-read.py --tasks` on the tasks that had blocking questions to confirm the fixes. If the script exits 1 (opencode missing, auth or quota error, timeout), fall back for the failed batches: one sub-agent per batch with `model: haiku` and the same prompt, filling `{PLAN_DIR}` (absolute path to the folder), `{TASK_IDS}` and `{WORKER_MODEL}`.
4. Re-read `plan.md` once yourself as the orchestrator: could you run it from `execution.md` alone, tomorrow, with this conversation gone?

## Keeping Opus context small

Every call you make re-reads the whole conversation, so the number of calls costs as much as the size of what you read.

- Issue independent reads and commands together, in one parallel batch, not one per turn.
- Apply every fix from one checker or cold-read round in a single edit script, and chain the checker after it in the same command (`python3 fix.py && bash check-plan.sh ...`), not a separate call per fix.
- Don't read a file you only pass to a script (`templates/execution.md`, `prompts/cold-reader.md`).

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

1. Give the user, in chat: the folder path, a short summary of the design, the Task overview table, the waves, and the assumptions they should confirm. In update mode, list tasks added, changed and removed.
2. Don't commit until the user approves. Then commit the folder alone, as `add <plan-name> plan` (or `update <plan-name> plan`), following the repo's commit rules. Executors need it committed, because each task's worktree starts from the branch.

## What this skill can and cannot conclude

The checker proves the plan is well formed: fields present, dependency graph sound, waves computed. The pointer check shows each code pointer names a real file and lines in range, not that it points at the right code. The cold-read review shows that the worker model, reading one task alone, finds no blocking gap. Neither proves the design is right or the verify commands are complete: verify commands were seen to run on the base branch, but a task's new tests exist only once it is implemented. Assumptions listed in the plan are untested until the user confirms them.
