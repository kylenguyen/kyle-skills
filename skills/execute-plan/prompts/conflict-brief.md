# Resolve a rebase conflict: <<TASK_ID>> onto the feature branch

A `git rebase` of task <<TASK_ID>> (<<TITLE>>) onto the feature branch is in progress in your current working directory. It stopped on conflicts in:

<<CONFLICTED_FILES>>

The feature branch already holds <<MERGED_TASK_IDS>>, described below; this branch adds <<TASK_ID>>. Both must survive: keep every behaviour from both sides, and use the feature branch's version of any shared interface. This brief is all the context you have, and nobody will answer questions while you work.

## Rules

1. Remove every conflict marker (`<<<<<<<`, `=======`, `>>>>>>>`) from each conflicted file by merging both sides, then `git add` the file.
2. Don't run `git rebase`, `git commit`, `git reset`, `git checkout`, `git restore` or `git stash`. The orchestrator continues the rebase after you stop.
3. Run every verify command below and fix what fails. Change only the conflicted files where you can, and only files the two sides' tasks list where you must; `git add` every file you change.
4. Never skip, delete or loosen tests or assertions. No TODOs or stubs.
5. Don't read or print environment variables or secrets, and don't reach internal hosts.
6. If you can't keep both behaviours (the two tasks truly contradict each other), stop and report BLOCKED with the reason instead of choosing one.

## Verify commands (both sides)

<<VERIFY_COMMANDS>>

## Report

Reply with:

```
STATUS: DONE | BLOCKED
VERIFY:
- `<command>`: pass | fail, <key output line>
DEVIATIONS: <how you merged anything not obvious, or none>
OPEN ISSUES: <anything uncertain or unfinished, or none>
```

---

## Already on the feature branch

<<MERGED_TASK_SECTIONS>>

---

## This branch's task

<<TASK_SECTION>>

---

## Shared context

<<SHARED_CONTEXT>>
