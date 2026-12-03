# Reviewing a task

Review answers one question: does the diff do exactly what the task section says, with tests that would catch it being wrong? The digest settles the mechanical part; a fresh Opus session (`worker.py review`) reads every diff first, and you read it yourself when the review prints an `opus:` line. This file is for that reading.

## Status

| Status | Meaning |
|---|---|
| `finished` | The worker exited on its own. Says nothing about quality; read the verify results and flags |
| `blocked` | The worker's report says `STATUS: BLOCKED`. Read `report.md` for the reason |
| `timeout` | Killed at the run timeout. Partial work may be uncommitted (`uncommitted_changes`) |
| `agent_error` | opencode exited non-zero or emitted errors with no final reply: API, auth, quota, model id |
| `setup_error` | The install command failed before the worker started |
| `checked` | A `check` run: no worker involved |

`worker=` is what the worker claimed (`DONE`, `BLOCKED`, `NO_REPORT`). A `DONE` beside failing verify or `no_changes` is common; trust the measurement.

## Verify verdicts

| Verdict | Meaning | Action |
|---|---|---|
| `pass` | Exit code matched the `expect:` (exit 0 unless it names another) and every quoted string in it appears in the output | None |
| `check` | Exit code matched but a quoted string from `expect:` is missing from the output | Open the log. A paraphrased `expect:` is fine; a missing `"4 passed"` usually means a test is missing |
| `fail` | Wrong exit code | Fix-up with the tail |
| `fail-at-baseline` | Suite command failing now and at baseline | Not this task's fault, unless the failure output changed; compare with `.git/execute-plan/<plan>/baseline/verify/` |

## Flags

| Flag | Usual cause | Action |
|---|---|---|
| `ESCAPED` | The run's own tool calls point at files that changed in another checkout of the repo | Stop everything; see SKILL.md, Stage 4 |
| `other_checkout_changed` | Another checkout changed during the run, but no tool call of the run points there | Usually the user or another agent; see SKILL.md, Stage 4 |
| `tool_paths_outside_worktree` | A worker tool call used an absolute path outside its worktree (reads included; most are refused by the deny rules) | Check which paths and whether the call succeeded (`transcript.jsonl`). Edits outside: treat as `ESCAPED`. Refused reads: note it, carry on |
| `no_commit` | Worker didn't commit (timeout, or forgot) | If the work is right but uncommitted, a fix-up asking only for the commit; else a fix-up |
| `no_changes` | Worker did nothing, or worked somewhere else | Read `report.md`, then the transcript tail |
| `uncommitted_changes` | Leftover edits or generated files | Untracked build output the repo doesn't ignore: ignore. Edits to tracked files: fix-up |
| `outside_files` | Edits beyond the task's `files` | Revert them, or fix-up. A truly needed file means the plan's `files` was wrong: fix the plan |
| `test_files_deleted`, `assertions_removed` | Worker deleted or weakened tests to get green | Always a defect unless the task said to |
| `skip_or_only_markers` | `.skip`, `.only`, `xit`, `@pytest.mark.skip` and similar added | Defect unless the task asked for it |
| `todo_or_stub` | TODO, FIXME, `NotImplementedError` added | Defect unless the plan quotes it |
| `test_names_not_in_diff` | A test named in `test_cases` doesn't appear in the added lines | Check the diff: a renamed test is a defect (names are fixed by the plan); a missing one certainly is |
| `tests_pass_without_change` | The listed test commands pass with the task's non-test files put back as they were before the task: the tests don't exercise the change | A defect (the tests must assert the new behaviour), unless the task is a pure refactor or its tests are meant to pass before and after |
| `commit_message` | First commit subject isn't `T<n>: <title>` or lacks the `Plan:` trailer | Harmless: the squash at integration rewrites it |

## Red check

`red-check red` means the task's test commands fail with its code reverted. Read why in the review digest's tails: a failed assertion shows the test checks behaviour; an import or missing-name error only shows the test uses the new code, so check those assertions in the diff. `red-check skipped` (tests-only task, uncommitted edits) proves nothing either way.

## Reading the diff

Against the task section:

1. Every step done, in the files named, with the exact names, signatures, messages and values the plan gives.
2. Every `test_cases` entry exists, uses the stated input, and asserts the stated result. A test that only checks "does not throw", or asserts on a mock it just configured, doesn't count.
3. Every `acceptance` line holds.
4. Nothing from `out_of_scope` touched; no new dependency; no refactor or reformat of untouched code.
5. The conventions in Shared context followed (error handling, layout, test style).

Write each defect for the fix-up as `path:line: what is wrong, what correct looks like`. One line each; the worker fixes what you list and nothing more.
