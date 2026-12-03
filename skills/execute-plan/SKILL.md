---
name: execute-plan
description: Execute an implementation plan written by build-plan (`docs/<plan-name>/plan.md`). Claude Code orchestrates; a script runs each task marked `worker` in a fresh opencode agent on DeepSeek Flash (`opencode-go/deepseek-v4.1-flash` by default), one agent per task, in its own git worktree, re-runs its verify commands, guard checks and a red check (new tests must fail without the task's code), has a fresh Opus session review each diff, sends fix-ups back to the worker, and lands accepted tasks as one commit each on `feature/<plan-name>`, re-tested after every rebase. Claude handles only what the script parks (escalations, gates, failures, `opus` tasks), then runs the plan's end-to-end checks. Use when the user says "execute the plan", "run docs/x/plan.md", "implement the plan", "start the workers on the plan", "resume the plan" or "execute-plan", even without naming the skill. Not for writing or revising plans (use build-plan), and never merges the feature branch into the base branch or pushes unless the user asks.
---

# Execute plan

Run a build-plan plan to the end: every task implemented, tested, reviewed and committed on the feature branch, then the end-to-end checks. `worker.py auto` runs the routine path; you set up, handle what it parks, and finish.

| Role | Who | Sees |
|---|---|---|
| Orchestrator | You (Claude Code) | The plan, `auto`'s summary, and the diffs of parked tasks only |
| Worker | `opencode run` on DeepSeek Flash, one fresh session per task, in the task's own worktree | Its brief only: the worker brief rules, Shared context, its task section, its `read_first` docs. Plus whatever it reads in its worktree |
| Reviewer | `claude -p` on Opus, effort medium (your Claude login), read-only, one fresh session per review | The task section, Shared context, the digest, the worker's report and the whole task diff; it can read the worktree |

The worker is fast and literal, and it reports success it hasn't checked, so nothing trusts its report: `worker.py` re-runs the task's verify commands, checks the diff, and proves the new tests fail without the task's code. The reviewer is Opus, not a second DeepSeek model, so it doesn't share the worker's blind spots, and it runs in its own session so diffs never enter yours.

## Autonomy

Run to the end without asking the user anything. Every decision this skill describes (fixing or splitting a task, overruling a reviewer, taking a task over, rerunning it, appending a task after a failed E2E step) is yours: make it and list it under "Plan changes during the run" in the final report.

Stop and ask only for:

- `worker.py doctor` failing, or an install command failing on the feature branch
- A worker or reviewer that changed files outside its own worktree
- A decision that changes the plan's Goal or Scope, not just how a task gets there
- Anything outside the feature branch and `.git/execute-plan/`: merging, pushing, touching the base branch or another checkout

When unsure, take the stricter path (read the diff, run another fix-up) rather than asking.

## Inputs and defaults

| Input | Default | Changed by |
|---|---|---|
| Plan | `docs/<plan-name>/plan.md`, the one the user names or the only plan in `docs/` | User names one |
| Worker model | `opencode-go/deepseek-v4.1-flash` (the plan's `Worker model` line if it holds a full `provider/model` id; a task's `model:` overrides it) | "use model X"; `EXECUTE_PLAN_MODEL` |
| Escalation model (fix-up round 2) | `opencode-go/deepseek-v4-pro` | `--escalation-model`, `EXECUTE_PLAN_ESCALATION_MODEL` |
| Reviewer | `claude/opus`, effort `medium` (`xhigh` for `review: opus` tasks) | `EXECUTE_PLAN_REVIEW_MODEL`, `EXECUTE_PLAN_REVIEW_EFFORT` |
| Max parallel workers | The plan's `Max parallel` line, else 3 | `--max-parallel` |
| Fix-up rounds per task | 2 | `--rounds` |
| Worker timeout | 1800 s per run | `--timeout` |
| Verify command timeout | 900 s per verify or suite command (gates use `gate --timeout`) | The plan's `- Verify timeout:` header line; `EXECUTE_PLAN_CMD_TIMEOUT`. Raise it, or lower max parallel, when big tasks' test suites time out (`exit 124`) while running side by side |
| Worktree root | The location the repo's AGENTS.md or CLAUDE.md sets for worktrees, else the repo's parent directory | User names one |

## Tools

Call both by absolute path: `<this skill's directory>/scripts/...`. Below they're `plan.py` and `worker.py`. Pass the plan as the absolute path inside the integration worktree, so plan fixes committed on the feature branch are what runs.

| Command | Use |
|---|---|
| `plan.py status <plan.md>` | Done (from the `Plan: <name>` commits on the feature branch), in flight or parked (from `state.json`, with the reason), ready and waiting tasks |
| `plan.py info <plan.md> [Tn]` | Parsed plan or task as JSON: files, verify commands, test names, commands, `section` |
| `plan.py brief <plan.md> Tn [--out F]` | The exact brief a worker gets |
| `worker.py doctor [--live]` | Preflight: opencode, model available, worker deny rules load; `--live` also runs a 1-file smoke task |
| `worker.py baseline --plan P --worktree W` | Record typecheck, lint and whole-suite exit codes on the feature branch before any task |
| `worker.py auto --plan P [--trailer "<line>"]` | The routine loop for every ready `worker` task: worktree, run, review, fix-ups, land. Parks the rest for you |
| `worker.py run --plan P --task Tn --worktree W` | One worker run, then measure (verify, guard flags, red check). With `--session S --message F --run-id <plan>-t<n>-fix<k>`: a fix-up in the same opencode session |
| `worker.py check --plan P --task Tn --worktree W [--suite] [--no-red]` | Measure without a worker: after your own edits, and for `opus` tasks |
| `worker.py review --plan P --task Tn --worktree W` | Opus review of the latest measured run: verdict, defects, fix-up draft, and an `opus:` line when you must read the diff yourself |
| `worker.py gate --plan P --task Tn --worktree W` | Run a gated task's `gate:` commands and list its manual steps |
| `worker.py land --plan P --task Tn --worktree W [--body F] [--trailer "<line>"]` | Squash, rebase, re-test (task verify and whole suite), fast-forward the feature branch, clean up |

A run's digest looks like this:

```
T3 status=finished worker=DONE verify=pass (3/3) flags=1 commits=1 diff=+120/-8 in 4 files tokens=22967in/2982out cost=$0.0 time=78s session=ses_...
  flag: test_names_not_in_diff: "rejects empty input"
  pass  [T3] pnpm vitest run src/export/csv.test.ts  (exit 0, 2.1s)
  red-check red: 1/1 test commands fail with the task's code reverted (3 files) and its tests kept
  results: <repo>/.git/execute-plan/<plan>/<run-id>
```

A verify command passes on its expected exit code. Quoted strings from its `expect:` that are missing from the output show as a `not in output` hint for the reviewer, not a failure. The red check puts back the pre-task version of every non-test file the task changed, keeps its tests, and runs the verify commands that name the task's test files: `red` means they fail, so the tests depend on the change; `green` adds the flag `tests_pass_without_change`.

Results live in the repo's git common dir, `.git/execute-plan/<plan-name>/<run-id>/` (`prompt.md`, `report.md`, `result.json`, `verify/*.log`, `transcript.jsonl`), with `state.json` beside them. Run ids: `<plan>-t3`, `<plan>-t3-fix1`, `<plan>-t3-review`, `<plan>-t3-land`.

## Stage 1: Preflight

1. `worker.py doctor`. On FAIL, stop and tell the user what to fix (install opencode, `opencode auth login`, pick a listed model). Run `--live` on the first use on a host.
2. If the build-plan skill sits next to this one, run its checker and stop on errors: `bash <skills dir>/build-plan/scripts/check-plan.sh docs/<plan-name>/plan.md`.
3. Read from `plan.md` the header, Goal, Value, Scope, Shared context, Task overview and Execution notes. Read a task's section only when you have to act on it.

## Stage 2: Set up

1. Unless they exist (a resume): create the feature branch from the base branch and its integration worktree, `git worktree add -b feature/<plan-name> <worktree root>/feature-<plan-name> <base>`. If the plan folder isn't committed on the base branch, commit `docs/<plan-name>/` on the feature branch as `add <plan-name> plan`. Task worktrees go beside the integration worktree.
2. In the integration worktree, run the Shared context install command, then `worker.py baseline`. If the install command fails, stop. Other baseline failures that Gotchas doesn't list don't block: `land` ignores failures that were there at baseline.

## Stage 3: Run the loop

Start `auto` with the Bash tool's `run_in_background` and its longest timeout (7200000 ms), then end your turn and read its output when notified:

```bash
worker.py auto --plan <abs plan.md in the integration worktree> [--trailer "<line>"]
```

Pass `--trailer` for any commit trailer the repo's rules want. For each ready `worker` task, up to max parallel at once, `auto` creates `task/<plan-name>-t<n>` at `<worktree root>/<plan-name>-t<n>` from the feature tip, runs the worker, reviews the diff, sends FIXUP defects back to the worker's session (round 2 on the escalation model), and lands ACCEPTs one at a time, launching tasks as their dependencies land. A rebase conflict reruns the task from the new feature tip, up to twice. Anything else that needs judgement parks the task as `needs_opus` with a reason and leaves its worktree; the other tasks carry on.

It exits 0 when every task is merged, else 3 with a summary: tasks landed, tasks parked (reason and worktree), `opus` tasks ready, tasks waiting. It is safe to rerun at any time, including after a timeout kill: it resumes reviewed and accepted tasks and restarts interrupted ones.

## Stage 4: Handle what it parks

Work from the summary and `plan.py status`. Read `references/review.md` the first time you review a diff yourself. Don't open a diff, log or transcript the decision doesn't need: everything you read is re-read on every later call.

| Parked because | Action |
|---|---|
| `review ...: reviewer escalated`, `accepted with flags` or `accepted with verify=fail` | Review it yourself: `report.md`, then `git -C <wt> diff <start>..HEAD` (`start` in the run's `result.json`), using the reviewer's defects and risks as leads. Then fix it, or land it |
| `review ...: the review run failed` | `worker.py review` once more by hand; if it still fails, review it yourself |
| `accepted; run its gate, then land it` | `worker.py gate`, compare each result with its `expect:`, do the manual steps (listen, look, compare a benchmark), then `worker.py land`. A failing gate is a defect: fix it as below, then `gate` again |
| `still FIXUP after 2 fix-up rounds` | Fix the remaining defects yourself in the task worktree, commit, `worker.py check`, then `land` |
| `worker run status=blocked` | The plan is wrong: read the reason in `report.md`, fix the task section, then rerun the task |
| `status=setup_error` or `agent_error` | The environment, not the worker: fix it (`worker.py doctor`), then rerun the task |
| `status=timeout` | Rerun once; the second time, split the task in the plan or take it over |
| `land test_failed` | The task branch holds the squashed, rebased commit. Fix it there (yourself, or a fix-up run with `--session`), then `land` again |
| `land conflict` (after 2 reruns) | Rerun it once more after the tasks it collides with have landed, or rebase and resolve it yourself, then `land` |
| `opus` task ready (not parked: `auto` never runs them) | Create its worktree as `auto` does (`git worktree add -b task/<plan-name>-t<n> <worktree root>/<plan-name>-t<n> feature/<plan-name>`), implement it from `plan.py brief`, commit `T<n>: <title>` with the `Plan:` trailer, `worker.py check`, then `land` |

To fix a defect, either edit and commit in the task worktree and run `worker.py check`, or send the worker a fix-up: fill `prompts/fixup.md` (one defect per line, `path:line: what is wrong, what correct looks like`) and run `worker.py run ... --session <session from result.json> --message <file> --run-id <plan>-t<n>-fix<k>`, then `review`.

To rerun a task from scratch, remove its worktree and branch (`git worktree remove --force <wt>`, `git branch -D task/<plan-name>-t<n>`); the next `auto` launches it again. To fix the plan, edit the task section in the integration worktree and commit it on the feature branch as `update <plan-name> plan` before rerunning.

A task you add or widen, and code you write yourself, meets the plan's bar for complexity: add no new module, dependency, option or abstraction unless you can say who benefits and what breaks without it. Write that reason under "Plan changes during the run".

Then run `auto` again. Repeat Stages 3 and 4 until it exits 0.

If this session gets long, start a fresh one with "resume the plan docs/<plan-name>/plan.md": Stage 1, then `plan.py status`, then Stage 3. Git and `state.json` hold everything it needs.

## Stage 5: Finish

1. Run every step of the plan's End-to-end verification in the integration worktree, yourself. Compare each output with its `expect:`. A failure gets a new task appended to `plan.md` (build-plan's update rules: next free id, committed as `update <plan-name> plan`) that meets the same complexity bar as Stage 4, run through Stages 3 and 4. Never amend a merged task commit.
2. `plan.py status` must show every task done, and `git log --format=%s <base>..feature/<plan-name>` one `T<n>: <title>` line per task plus any plan updates.
3. Write `templates/report.md` to `.git/execute-plan/<plan-name>/report.md` and give the user its summary in chat: the task table, the E2E results step by step, manual checks still to do, and the branch and integration worktree, ready for review.
4. Don't merge into the base branch, push or open a PR unless the user asks. Leave the integration worktree in place for them.

## Safety

- The worker's deny rules (`config/opencode-worker.json`: no web, no questions, no paths outside its worktree, no `.env` files, no git commands that move branches or push) are guardrails, not a sandbox: its shell runs as you, with your network. Don't run plans in a repo with secrets in tracked files, and never put secrets, credentials or customer data in a brief.
- opencode loads the repo's `AGENTS.md` but not `CLAUDE.md`; a rule that lives only in `CLAUDE.md` reaches the worker only if Shared context carries it.
- opencode takes its project directory from `$PWD`, not the process's working directory; `worker.py` sets it. Never launch `opencode run` for a task any other way.
- Never run a worker in the integration worktree or the user's checkout; `worker.py` refuses a worktree on the feature or base branch.
- Follow the repo's AGENTS.md or CLAUDE.md where they are stricter than this skill (worktree location, commit rules, who may push).

## What this skill can and cannot conclude

A passing digest shows the task's own verify commands exited as expected in its worktree after the worker stopped, and the guard flags found no edits outside its files, no removed assertions, skip markers or stubs, and every named test somewhere in the diff. A `red` red check shows the task's test commands fail without its code; that can be only because a new name doesn't exist yet, so it doesn't show each assertion is meaningful. That's the reviewer's job, and an Opus review is one careful reading, not a proof. The suite run after each rebase shows merged tasks still pass together. Nothing watches for a worker that edits another checkout beyond opencode's deny rules. The E2E checks show the feature works as the plan defined it; anything the plan didn't specify is untested, and manual checks stay unverified until someone runs them. Token counts come from opencode's own reports; cost reads $0 on subscription providers.
