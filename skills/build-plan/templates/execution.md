# {Feature name}: execution runbook

For the orchestrator (Claude Code on Opus). Tasks marked `worker` are implemented by fresh agents on `{worker-model}` (or the task's `model:`), one per task; tasks marked `opus` you implement yourself the same way. A task's `gate:` is yours to run after its diff is accepted and before it lands. The plan is [plan.md](plan.md).

Placeholders in `<<double angle brackets>>` are filled at run time, once per task.

## Rules

- The feature branch is `feature/{plan-name}`, cut from `{base}`. Never merge into `{base}` or push unless the user asks.
- Each task lands on the feature branch as exactly one commit: subject `T<n>: <title>`, a one-line body saying why, and the trailer `Plan: {plan-name}`.
- Trust only what you re-run yourself. A worker's report is a lead, not evidence.
- Never force-push and never rewrite pushed history. Task branches are local, so rebasing and squashing them before integration is fine.
- Follow the repo's own git and worktree rules where they are stricter than these.

## 1. Set up

1. The working tree must be clean; if not, ask the user to commit or stash.
2. Create the feature branch and an integration worktree (use the repo's worktree location if it has one):
   ```bash
   git worktree add -b feature/{plan-name} {worktree-root}/feature-{plan-name} {base}
   ```
3. Find tasks already done (a resumed run):
   ```bash
   git log feature/{plan-name} --grep="^Plan: {plan-name}$" --format="%s"
   ```
4. Run the Shared context install, typecheck and test commands in the integration worktree and note the baseline.

## 2. Schedule

A task is ready when every task in its `depends_on` is merged into the feature branch. Run ready tasks together, up to {max-parallel} at once, in task-id order. The Task overview's Wave column gives the expected grouping; readiness, not the wave number, decides.

For each ready task:

1. Create a task worktree from the current feature tip:
   ```bash
   git worktree add -b task/{plan-name}-t<n> {worktree-root}/{plan-name}-t<n> feature/{plan-name}
   ```
2. Fill the worker brief (section 6) and start a fresh agent on `{worker-model}` with that worktree as its working directory. For an `opus` task, follow the same brief yourself in that worktree.

## 3. Review each finished task

In the task worktree:

1. Run every command in the task's `verify` list yourself. All must match their `expect:`.
2. `git log --format=%s feature/{plan-name}..HEAD` and `git diff --stat feature/{plan-name}...HEAD`: changes only in the task's `files`.
3. Read the diff against the task's `acceptance` and `test_cases`:
   - every listed test exists and asserts the expected result, not just "does not throw";
   - no existing test skipped, deleted or loosened, no new dependency, no TODOs or stubs, no unrelated edits;
   - the conventions in Shared context are followed.

| Finding | Action |
|---|---|
| All pass | Run the task's `gate:` commands and manual steps, if it has any, in the task worktree; then integrate (section 4) |
| Specific defects | Send the same agent, or a fresh one with the brief plus a defect list (`path:line: what is wrong, what correct looks like`, failing output), to fix them on the same branch. At most 2 rounds |
| Rounds used up, or the fix is small | Fix it yourself on the task branch |
| Worker reported BLOCKED, or the approach is wrong | The plan is at fault: fix the task section in `plan.md` (commit it on the feature branch as `update {plan-name} plan`), delete the task branch and worktree, rerun the task |

## 4. Integrate

Integrate one task at a time, in task-id order among those accepted. When several are ready, integrate the smaller diff first, so the larger one resolves conflicts with the most context.

In the task worktree:

1. Rebase onto the current feature tip: `git rebase feature/{plan-name}`.
2. On conflict:

   | Conflict | Resolver |
   |---|---|
   | Up to about 3 hunks and the intent of both sides is clear | Resolve it yourself, `git add`, `git rebase --continue` |
   | Larger, or logic must be re-implemented | `git rebase --abort`, then give a fresh worker the conflict brief (section 7) in this worktree; review its result as in section 3 |

3. Squash to one commit with the required message:
   ```bash
   git reset --soft feature/{plan-name}
   git commit -m "T<n>: <title>" -m "<why, one line>" -m "Plan: {plan-name}"
   ```
4. Re-test after every rebase, because text can merge cleanly while behaviour breaks: run this task's verify commands, the verify commands of every task merged so far, and the Shared context typecheck, lint and whole test suite. Fix failures on the task branch before going on.
5. In the integration worktree, fast-forward: `git merge --ff-only task/{plan-name}-t<n>`.
6. Remove the task worktree and delete the task branch: `git worktree remove ...`, `git branch -d task/{plan-name}-t<n>`.

## 5. Finish

1. Run every step of the plan's End-to-end verification in the integration worktree. Fix failures with a new task appended to `plan.md`, never by amending a merged task commit.
2. Report to the user: a table of tasks (status, commit, fix-up rounds, who resolved conflicts), the E2E results step by step, manual checks still to do, and the feature branch and worktree, ready for their review.

## 6. Worker brief

Fill and send as the worker's whole prompt.

````markdown
# Task <<TASK_ID>>: <<TITLE>>

You are implementing one task in the git repository in your current working directory. This brief is all the context you have, and nobody will answer questions while you work.

## Rules

1. Do exactly what the task section says. Every design decision has been made for you; if the task seems wrong, impossible or ambiguous, stop and report BLOCKED with the reason instead of improvising.
2. Change only these files: <<FILES>>. If another file truly must change, stop and report BLOCKED.
3. Read the `read_first` files and the file:line pointers before you write code. Use the exact names, signatures, messages and values given.
4. Don't refactor, rename or reformat code the task doesn't need. Don't add dependencies.
5. Never skip, delete or loosen existing tests or assertions.
6. No TODOs, stubs, placeholder values or commented-out code.
7. Write the tests listed in `test_cases`, then run every `verify` command and fix what fails. If a failure is outside your task, leave it and report it.
8. Don't read or print environment variables or secrets, and don't reach internal hosts.
9. When everything passes, make exactly one commit:
   ```bash
   git add <<FILES_SPACE_SEPARATED>>
   git commit -m "<<TASK_ID>>: <<TITLE>>" -m "<one line: why this change>" -m "Plan: {plan-name}"
   ```
10. Stop once the acceptance criteria are met.

## Report

Reply with:

```
STATUS: DONE | BLOCKED
COMMIT: <sha, or none>
VERIFY:
- `<command>`: pass | fail, <key output line>
DEVIATIONS: <what you did differently from the brief and why, or none>
OPEN ISSUES: <anything uncertain or unfinished, or none>
```

---

## Shared context

<<SHARED_CONTEXT: the plan's Shared context section, verbatim>>

---

## Task

<<TASK_SECTION: the task's section from plan.md, verbatim, plus any interface that changed in an upstream task during this run>>
````

## 7. Conflict brief

Use when a rebase conflict is too big to resolve yourself. Start the rebase in the task worktree first (`git rebase feature/{plan-name}`) so the conflict markers are present.

````markdown
# Resolve rebase conflict: <<TASK_ID>> onto the feature branch

A `git rebase` is in progress in your working directory and has stopped on conflicts in: <<CONFLICTED_FILES>>.

Both sides must survive. The feature branch already contains <<MERGED_TASK_IDS>>, described below; your branch adds <<TASK_ID>>. Keep every behaviour from both, using the feature branch's version of any shared interface.

Steps:
1. Resolve each conflicted file, then `git add` it and run `git rebase --continue` (with `GIT_EDITOR=true`). Repeat until the rebase finishes.
2. Run all verify commands below and fix what fails, changing only the conflicted files where possible.
3. Report as in the worker brief, with STATUS and the verify results. Don't make extra commits; the orchestrator squashes.

Verify commands (both tasks):
<<VERIFY_COMMANDS>>

## Already on the feature branch
<<MERGED_TASK_SECTIONS>>

## Your task
<<TASK_SECTION>>

## Shared context
<<SHARED_CONTEXT>>
````
