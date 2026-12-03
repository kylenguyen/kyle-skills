---
name: execute-plan
description: Execute an implementation plan written by build-plan (`docs/<plan-name>/plan.md` plus `execution.md`). Claude Code orchestrates; each task marked `worker` runs in a fresh opencode agent on DeepSeek Flash (`opencode-go/deepseek-v4.1-flash` by default), one agent per task, in its own git worktree, with a brief built from the plan. A wrapper re-runs each task's verify commands, guard checks and a red check (new tests must fail without the task's code), and a fresh Opus session reviews each diff. Accepted tasks land as one commit each on `feature/<plan-name>`, re-tested after every rebase, then the plan's end-to-end checks run. Use when the user says "execute the plan", "run docs/x/plan.md", "implement the plan", "start the workers on the plan", "resume the plan" or "execute-plan", even without naming the skill. Not for writing or revising plans (use build-plan), and never merges the feature branch into the base branch or pushes unless the user asks.
---

# Execute plan

Run a build-plan plan to the end: every task implemented, tested, reviewed and committed on the feature branch, then the end-to-end checks. You orchestrate; cheap workers write the code.

| Role | Who | Sees |
|---|---|---|
| Orchestrator | You (Claude Code) | The whole plan folder, every digest and diff, the integration worktree |
| Worker | `opencode run` on DeepSeek Flash, one fresh session per task, in the task's own worktree | Its brief only: the worker brief rules, Shared context, its task section, its `read_first` docs. Plus whatever it reads in its worktree |
| Reviewer | `claude -p` on Opus (your Claude login), read-only, one fresh session per review | The task section, Shared context, the digest, the worker's report and the diff; it can read the worktree |

The worker is fast and literal, and it reports success it hasn't checked. So you never take its report as evidence: `scripts/worker.py` re-runs the task's verify commands, checks the diff, and proves the new tests fail without the task's code, after the worker stops; you read that digest first. The reviewer is Opus, not a second DeepSeek model, so it doesn't share the worker's blind spots, and it runs in its own session so the diff never enters yours.

## Autonomy

Run to the end without asking the user anything. Every decision this skill describes (fixing or splitting a task, overruling a reviewer's verdict, a fix-up or takeover, resolving a conflict, appending a task after a failed E2E step) is yours: make it, record it with `worker.py note` and in `handoff.md`, and list it under "Plan changes during the run" in the final report. Don't ask "should I proceed?" or offer choices mid-run.

Stop and ask only for:

- `worker.py doctor` failing, or an install command failing on the feature branch
- `ESCAPED` (a run's own tool calls changed another checkout), or a tool path that edited outside the worktree
- A decision that changes the plan's Goal or Scope, not just how a task gets there
- Anything outside the feature branch and `.git/execute-plan/`: merging, pushing, touching the base branch or another checkout

The quality bar is unchanged. When unsure, take the stricter path (escalate the review, read the diff, run another fix-up) rather than asking.

## Inputs and defaults

| Input | Default | Changed by |
|---|---|---|
| Plan | `docs/<plan-name>/plan.md`, the one the user names or the only plan in `docs/` | User names one |
| Worker model | `opencode-go/deepseek-v4.1-flash` (the plan's `Worker model` line if it holds a full `provider/model` id) | "use model X"; `--model` per run. `deepseek/deepseek-flash` uses the direct DeepSeek API instead |
| Escalation model | `opencode-go/deepseek-v4-pro` | User names one |
| Reviewer model | `claude/opus`, effort `medium` (`xhigh` for `review: opus` tasks) | `--model claude/<model>`, or an opencode `provider/model` such as `opencode-go/deepseek-v4-pro` to spare Claude quota; `--effort`; or `EXECUTE_PLAN_REVIEW_MODEL`, `EXECUTE_PLAN_REVIEW_EFFORT` |
| Max parallel workers | The number `execution.md` gives, else 3 | User names a number |
| Worker timeout | 1800 s per run | `--timeout` |
| Fix-up rounds per task | 2 | User names a number |
| Branches, worktree root, review and integration steps | As `execution.md` sets them | |

`execution.md` is the plan's own runbook and wins on plan-specific values (branch names, worktree root, max parallel, extra steps). This skill replaces its "start a fresh agent on the worker model" step with `worker.py` and adds the measured checks.

## Tools

Call both by absolute path: `<this skill's directory>/scripts/...`. Below they're `plan.py` and `worker.py`.

| Command | Use |
|---|---|
| `plan.py status <plan.md>` | Done, ready and waiting tasks, from the `Plan: <name>` commits on the feature branch |
| `plan.py info <plan.md> [Tn]` | Parsed plan or task as JSON: files, verify commands, test names, commands |
| `plan.py resume <plan.md>` | Short handoff for a fresh session: in-flight tasks with their last run, review, gate and land results, ready tasks, Gotchas, pending notes, `handoff.md` |
| `plan.py brief <plan.md> Tn [--notes F] [--out F]` | The exact brief a worker gets. Read it once per task before launch |
| `worker.py doctor [--live]` | Preflight: opencode, model available, worker deny rules load; `--live` also runs a 1-file smoke task |
| `worker.py baseline --plan P --worktree W` | Record typecheck, lint and whole-suite exit codes on the feature branch before any task |
| `worker.py run --plan P --task Tn --worktree W [--notes F] [--also T1,T2] [--suite]` | Install, run the worker, then measure (verify, guard flags, red check). Prints a digest |
| `worker.py run ... --session S --message F --run-id <id>` | Fix-up round in the same opencode session |
| `worker.py check --plan P --task Tn --worktree W [--also ...] [--suite] [--no-red]` | Measure without a worker: after your own edits, for `opus` tasks |
| `worker.py review --plan P --task Tn --worktree W [--model M] [--effort E] [--full]` | Review of the latest run in a fresh Opus session: verdict, defects, fix-up draft; after a fix-up, of the fix-up only (Stage 4) |
| `worker.py gate --plan P --task Tn --worktree W` | Run a gated task's `gate:` commands (live runs, calibration, benchmarks) and list its manual steps |
| `worker.py land --plan P --task Tn --worktree W` | Integrate an accepted task: squash, rebase, re-test, fast-forward, clean up (Stage 5) |
| `worker.py resolve --plan P --task Tn --worktree W [--model M] [--session S]` | A worker resolves a rebase conflict; the wrapper builds its brief, continues the rebase and measures (Stage 5) |
| `worker.py note --plan P --task Tn "<text>"` | Append a decision or note to the task's entry in `state.json` |

`run` takes minutes. Start it with the Bash tool's `run_in_background` and a timeout of at least 3600000 ms, and read its output when notified. It ends with a digest:

```
T3 status=finished worker=DONE verify=pass (3/3) flags=1 commits=1 diff=+120/-8 in 4 files tokens=22967in/2982out cost=$0.0 time=78s session=ses_...
  flag: test_names_not_in_diff: "rejects empty input"
  pass  [T3] pnpm vitest run src/export/csv.test.ts  (exit 0, 2.1s)
  red-check red: 1/1 test commands fail with the task's code reverted (3 files) and its tests kept
  results: <repo>/.git/execute-plan/<plan>/<run-id>
```

The red check runs once verify passes: it puts back the pre-task version of every non-test file the task changed, keeps its tests, and runs the verify commands that name a test file the task changed (all its verify commands if none do). `red` means they fail, so the tests depend on the change. `green` adds the flag `tests_pass_without_change`: those tests pass either way. It's skipped (and says why) for a task that changed only tests or left uncommitted edits, and the worktree is restored to HEAD afterwards. `--no-red` turns it off for a run.

Results live in the repo's git common dir, `.git/execute-plan/<plan-name>/<run-id>/`, so they're never tracked and every worktree shares them: `prompt.md` (what the worker got), `report.md` (what it said), `result.json` (what was measured), `verify/*.log`, `transcript.jsonl`, `setup.log`. Run ids: `<plan>-t3`, `<plan>-t3-fix1`, `<plan>-t3-conflict1`. The same directory holds `state.json`, which every `worker.py` command keeps current (below).

## Stage 1: Preflight

1. `worker.py doctor`. On FAIL, stop and tell the user what to fix (install opencode, `opencode auth login`, pick a listed model). Run `--live` on the first use on a host.
2. If the build-plan skill sits next to this one, run its checker and stop on errors: `bash <skills dir>/build-plan/scripts/check-plan.sh docs/<plan-name>/plan.md`.
3. Task worktrees start from the feature branch, so only the plan folder needs to be committed. If it isn't, create the feature branch and commit `docs/<plan-name>/` there as `add <plan-name> plan`. Leave the base branch and the user's other uncommitted changes alone.
4. Read `execution.md`, and from `plan.md` the header, Goal, Scope, Shared context and Task overview, plus the task sections of the first wave. Read a later task's section (`plan.py info <plan.md> Tn`, field `section`) when it becomes ready, not before. Note the waves, which tasks are `opus`, gated or `review: opus`, and the Gotchas (tests that already fail).

## Stage 2: Set up

1. Create the feature branch and integration worktree as `execution.md` section 1 says, unless they exist (a resume).
2. `plan.py status docs/<plan-name>/plan.md`. On a resume, run `plan.py resume docs/<plan-name>/plan.md` instead and work from its output (see Sessions): a task with a worktree but no merged commit restarts from review (Stage 4) if it shows a last run, else from launch.
3. In the integration worktree, run the Shared context install command, then `worker.py baseline`. If the install command fails, stop. Any other baseline failure that Gotchas doesn't list: if it's in a file a task lists, add a note for that task and flag it in `handoff.md`, then continue. `land` already doesn't block on failures that were there at baseline.
4. `baseline` creates `.git/execute-plan/<plan-name>/state.json`. Don't edit it by hand: `run`, `check`, `review`, `gate`, `land` and `resolve` update their task's entry under a lock (status, runs, last run, session, fix-up rounds, model, verify summary, review verdict, gate result, land result), and your decisions go in with `worker.py note`. Status moves through `running`, then `review` (measured, not yet reviewed), `accepted`, `fixup` or `opus_review` (from `review`), `integrating`, and `merged`; a stop leaves the failure as the status (`blocked`, `timeout`, `agent_error`, `setup_error`, `conflict`, `test_failed`, `gate_missing`) and `land_reason` saying why. Git (`plan.py status`) is the truth for what's merged.

## Stage 3: Launch

A task is ready when every `depends_on` task is merged. Launch ready tasks in task-id order, up to max parallel at once, and launch the next as soon as a slot frees up.

For each ready task:

1. Create its worktree from the current feature tip, as `execution.md` section 2 says.
2. Check its context is still true. For every merged upstream task it depends on, compare what landed with what the plan promised: the upstream report's DEVIATIONS line, and the diff for any interface the task's `context` quotes. If anything differs (a renamed function, a changed signature, an extra parameter), write the corrected facts to `.git/execute-plan/<plan-name>/notes-t<n>.md` as code and exact names, and pass `--notes`. Never send a worker a brief you know is wrong.
3. `plan.py brief ... --notes ...` and read it once: placeholders filled, `read_first` inlined, nothing that only makes sense with this conversation. Fix the plan, not the brief, if the task section itself is wrong (commit it on the feature branch as `update <plan-name> plan`).
4. Launch in the background:

   ```bash
   worker.py run --plan <abs plan.md> --task T3 --worktree <task worktree> [--notes <file>]
   ```

   The wrapper runs the install command first; a `status=setup_error` digest is an environment problem, not the worker's.
5. `executor: opus` tasks: implement them yourself in their worktree from the same brief, while workers run, then `worker.py check`. Keep them rare: a task that only needs Opus for a live run or a judgement call should be a worker task with a `gate:`. A task with `model: <provider/model>` runs on that model instead of the default worker model.

What the worker gets, so you don't add it again: the brief template from `execution.md` section 6 (falls back to `prompts/worker-brief.md`), Shared context verbatim, the task section verbatim, your notes under "Changes from upstream tasks", and every `read_first` file or `#heading` section inlined. opencode also loads the repo's `AGENTS.md` on its own, but not `CLAUDE.md`: a rule that lives only in `CLAUDE.md` reaches the worker only if Shared context carries it. The worker runs with `config/opencode-worker.json`: no web access, no questions, no reading outside its worktree, no `.env` files, and no git commands that move branches or push.

## Stage 4: Review

A fresh Opus session reviews every diff; you read the digest and its verdict, and the full diff only when the review prints an `opus:` line. Your context is the expensive part of the run: each review reads the brief and diff once in its own session, while anything you open is re-read on every later call of yours. Don't open a diff, log or source file the decision doesn't need.

1. Handle these straight from the digest, without a review:

   | Digest | Action |
   |---|---|
   | `ESCAPED` or `tool_paths_outside_worktree` with edits outside | Stop. The run's own tool calls point at files that changed in another checkout: inspect it with `git -C <path> status` and `log`, tell the user, and don't launch more workers until it's understood |
   | `other_checkout_changed` | Another checkout changed during the run, but no tool call of the run points there: usually the user or another agent working in it, and `land` moving the integration worktree is already excluded. Glance at the listed files; if they fit the task's work, treat it as `ESCAPED`, otherwise carry on |
   | `status=blocked` | Read its reason in `report.md`. The plan is wrong: fix the task in `plan.md`, commit it on the feature branch, delete the task worktree and branch, relaunch |
   | `setup_error`, or `agent_error` with an API or auth message | Not the worker's fault: fix the environment (`worker.py doctor`), relaunch; it doesn't count as a round |
   | `timeout` with an empty diff | Relaunch once with the same brief; the second time, split the task in the plan or take it over |

2. Otherwise run the reviewer (a minute or two; background it when other work is waiting):

   ```bash
   worker.py review --plan <plan.md> --task Tn --worktree <task worktree>
   ```

   It reviews the task's latest measured run and prints `review=ACCEPT | FIXUP | ESCALATE`, its defects and risks, a filled fix-up draft for FIXUP, and an `opus:` line with the reasons when you must act yourself: the review run failed (rerun it once), the reviewer escalated or gave no verdict, it accepted despite failing verify or flags (`tests_pass_without_change` included), the task has a gate, or a tool path left the worktree. With a non-Claude reviewer, `review: opus` tasks get an `opus:` line too.

3. Decide:

   | Review | Action |
   |---|---|
   | `ACCEPT`, no `opus:` line | Land it (Stage 5). With a non-Claude reviewer, read the diff of the first ACCEPT each session anyway, to catch a reviewer that passes everything |
   | `FIXUP`, no `opus:` line | Run the fix-up round with the draft as `--message`. Edit the draft only to add a defect you know of, or drop one that contradicts the plan or a note |
   | Any `opus:` line | Read `references/review.md` (first time only) and review it yourself: `report.md`, then the diff (`git -C <task worktree> diff <start>..HEAD`, `start` in `result.json`), using the reviewer's defects and risks as leads. A `verify=check` line: open each listed `verify/*.log` and compare it with the `expect:` |

   Gated tasks: once the diff is accepted, run the gate (below) before landing.

Never read the transcript, except its last 50 lines when the status is `agent_error` or `timeout` and the diff is empty.

Fix-up rounds continue the task's opencode session, so the worker keeps its context and the round costs little:

1. Use the reviewer's draft, `.git/execute-plan/<plan-name>/fix-t<n>-<k>.md`, or fill `prompts/fixup.md` into that path yourself: each defect as `path:line: what is wrong, what correct looks like`, and the failing output tail from the digest.
2. `worker.py run --plan ... --task Tn --worktree ... --session <session from result.json> --message <file> --run-id <plan>-t<n>-fix<k>`. Round 2 adds `--model <escalation model>`.
3. Review again from the new digest: `worker.py review` picks up the fix-up run. When the fix-up only added commits, the reviewer reads just the fix-up diff against the defects it sent back, plus the new digest (`scope=fixup`); a fix-up that rewrote half the diff or more gets a whole review. Pass `--full` when you want the whole diff reviewed again anyway. After 2 rounds, or when the remaining fix is a few lines, fix it yourself in the task worktree and `worker.py check`.

### Gates

A task with a `gate:` field was split by the plan: the worker writes the code and its unit tests (the brief leaves the gate out), and you run what needs judgement or the live environment. After the diff is accepted:

```bash
worker.py gate --plan <plan.md> --task Tn --worktree <task worktree> [--timeout SEC]
```

Read each result against its `expect:` and do the manual steps (listen, look at a frame, compare a benchmark). A failure is a defect like any other: a fix-up round in the worker's session, with the gate output as the failing output, then `review` and `gate` again. `land` refuses a gated task until a gate run on its current HEAD has no failure; pass `--skip-gate` only when you judged it another way.

## Stage 5: Integrate

One task at a time, smallest diff first among those accepted. `worker.py land` does `execution.md` section 4 in one call:

```bash
worker.py land --plan <plan.md> --task Tn --worktree <task worktree> [--body <file>] [--trailer "<line>"]
```

It rebases onto the feature tip, squashes to one `T<n>: <title>` commit (body from `--body`, else the worker commits' bodies; then the `Plan:` trailer and any `--trailer` lines the repo's commit rules want), re-runs the install command, then measures with this task's verify, every merged task's verify, and the typecheck, lint and whole suite. Failures that also failed at baseline don't block. If everything passes, it fast-forwards the feature branch in the integration worktree, removes the task worktree and branch, and sets the task `merged` in `state.json`. Then launch whatever just became ready.

It exits 3 without landing, and says why, on:

| Status | Action |
|---|---|
| `conflict` | The rebase was aborted; the files are listed. `land` squashes the task first, so there is one round of conflicts at most. Up to about 3 hunks with clear intent: rerun with `--keep-conflict`, resolve, `git add`, `GIT_EDITOR=true git rebase --continue`, rerun `land`. Bigger: `worker.py resolve --plan <plan.md> --task Tn --worktree <task worktree>` (in the background). It starts the rebase, fills `prompts/conflict-brief.md` (conflicted files, the merged tasks that touched them, both sides' verify commands), lets a worker edit and `git add`, checks that no conflict markers are left, continues the rebase itself and measures. `status=resolved`: review the digest as in Stage 4, then rerun `land`. `status=conflict` or `blocked`: the rebase is still in progress; rerun `resolve` with `--session <session> --model <escalation model>` once, then resolve it yourself |
| `test_failed` | The task branch now holds the squashed, rebased commit. Read the failing tails, fix on the task branch (yourself, or a fix-up in the worker's session), rerun `land`. A `check` verdict you've read and accept: `--accept-check` |
| `gate_missing` | The task has a `gate:` that wasn't run on this HEAD (Stage 4) |
| `dirty`, `setup_error`, `ff_failed` | Environment: fix what it names, rerun |

## Sessions: one wave each

Every call you make re-reads the whole conversation, so in a long session each call costs several times what it does in a fresh one. Run each wave in a fresh session that hands off through files.

**Conductor** (the session the user started, when `delegate_task` is available): run Stages 1 and 2, then loop:

1. `delegate_task`: async, same provider and model, `isolation: shared`, task "You are a wave session for execute-plan, not the conductor. Resume the plan docs/<plan-name>/plan.md with the execute-plan skill, run one wave, and follow its wave session rules." Then end your turn; the child wakes you.
2. Every turn the child ends wakes you. A reply whose first line isn't `WAVE DONE` or `WAVE STOPPED` is interim (the child is waiting on its workers): end your turn again. Don't poll the child or read its thread.
3. `WAVE STOPPED: <reason>`: tell the user what it names and stop. `WAVE DONE`: run `plan.py status`. If tasks remain, start the next wave child; if every task is merged, run Stage 6 yourself.

Run one wave child at a time, and launch no workers yourself while one runs.

**Wave session** (a conductor's child, or a session the user started with "resume the plan"):

1. Start with `plan.py resume`, read `execution.md`, the header, Shared context and Task overview of `plan.md`, `handoff.md`, and the sections of the in-flight and ready tasks only. Don't re-read finished tasks, old digests or supporting docs unless a decision needs them. Carry on from Stage 2.
2. Budget: the session ends once the wave it started has landed, or 6 tasks have landed, whichever comes first. From then on launch nothing new; finish reviewing, gating and landing what is running.
3. While only background work is left, end your turn with one line and wait for its notification.
4. At the boundary, with no worker, review or gate running: record any decision not yet in `state.json` with `worker.py note`, then write `.git/execute-plan/<plan-name>/handoff.md`, 30 lines at most. Put in what the next session can't get from git, `state.json` or `plan.py resume`: decisions and plan changes made so far, upstream deviations the next tasks need (and which `notes-t<n>.md` already hold them), environment quirks (env vars, tool paths, slow or flaky commands), anything half done. Not a log of what happened.
5. As a child, end with a reply of 10 lines at most. Its first line is `WAVE DONE`, or `WAVE STOPPED: <reason>` for an Autonomy stop condition (don't ask; the conductor tells the user). Then list the tasks landed and blocked, your decisions, and what's next. As a user-started session, tell the user the same and that they should start a fresh session (or `/clear`) and say "resume the plan docs/<plan-name>/plan.md". Then stop.

Without `delegate_task` (outside T3 Code), the first session runs Stages 1 and 2 and then works as a wave session.

## Stage 6: Finish

1. Run every step of the plan's End-to-end verification in the integration worktree, yourself. Compare each output with its `expect:`. A failure gets a new task appended to `plan.md` (build-plan's update rules: next free id, committed as `update <plan-name> plan`), run through Stages 3 to 5. Never amend a merged task commit.
2. `plan.py status` must show every task done, and `git log --format=%s <base>..feature/<plan-name>` one `T<n>: <title>` line per task plus any plan updates.
3. Write `templates/report.md` to `.git/execute-plan/<plan-name>/report.md` and give the user its summary in chat: the task table, the E2E results step by step, manual checks still to do, and the branch and integration worktree, ready for review.
4. Don't merge into the base branch, push or open a PR unless the user asks. Leave the integration worktree in place for them.

## Safety

- The worker's deny rules are guardrails, not a sandbox: its shell runs as you, with your network. Don't run plans in a repo with secrets in tracked files, and never put secrets, credentials or customer data in a brief or notes file.
- opencode takes its project directory from `$PWD`, not the process's working directory; `worker.py` sets it. Never launch `opencode run` for a task any other way.
- Never run a worker in the integration worktree or the user's checkout; `worker.py` refuses a worktree on the feature or base branch.
- Follow the repo's AGENTS.md or CLAUDE.md where they are stricter than this skill (worktree location, commit rules, who may push).

## What this skill can and cannot conclude

A passing digest shows the task's own verify commands passed in its worktree after the worker stopped, and the guard flags found no edits outside its files, no removed assertions, skip markers or stubs, and every named test somewhere in the diff. A `red` red check shows the task's test commands fail without its code; that can be only because a new name doesn't exist yet, so it doesn't show each assertion is meaningful. That's the reviewer's job, and an Opus review is one careful reading, not a proof. The suite run after each rebase shows merged tasks still pass together. The E2E checks show the feature works as the plan defined it; anything the plan didn't specify is untested, and manual checks stay unverified until someone runs them. Token counts come from opencode's own reports; cost reads $0 on subscription providers.
