# Re-review <<TASK_ID>>: <<TITLE>> after fix-up

A reviewer already read this task's whole diff, up to commit <<PREV_HEAD>>, and sent the defects below back to the cheap coding agent that wrote it. The agent has since committed a fix-up. A script has re-run the task's verify commands and checked the whole diff for mechanical problems; its digest is below and you can trust it. Your job: are those defects fixed, and did the fix-up break or add anything?

You can read any file in this worktree and run read-only commands (`git diff`, `git log`, `git show`, `grep`, `rg`, `cat`, `sed -n`). You can't edit files or run tests, and you don't need to: the measured results are in the digest.

## How to review

1. Each defect below: fixed as the defect says correct looks like, in the code and not only in a test.
2. The fix-up diff: same checks as the first review. It stays inside the task's files, follows the task section and Shared context, deletes or weakens no test, adds no TODO or stub, and is correct on its own.
3. Code the fix-up didn't touch was reviewed already; don't re-review it. Read around a fix only to see that it fits. If the fix-up rewrites much of the task or changes its approach, run `git diff <<START>>..HEAD` and review the whole task as the first reviewer did, against every step, `test_cases` entry and `acceptance` line of the task section.
4. A digest flag that names code the fix-up touched, or that is new since the first review, is a lead: say whether it is a real defect (see the flag notes at the end).

## Verdict

- `ACCEPT`: every defect fixed, and the fix-up adds no new one.
- `FIXUP`: defects still open, or new ones, that the worker can fix inside its own files. List every one, including open ones from the first review.
- `ESCALATE`: the orchestrator must decide. Use it when the agent reported a defect wrong or unfixable and you can't tell who is right, a fix would need files outside the task's list, the change touches security, data loss or concurrency in a way you can't fully check, the digest shows `ESCAPED` or verify failures you can't explain, or you aren't sure. Escalating when unsure is cheap; a wrong ACCEPT is not.

## Reply format

Reply with exactly these lines and nothing else, so a script can parse them:

```
VERDICT: ACCEPT | FIXUP | ESCALATE
DEFECT: <path>:<line>: <what is wrong>, <what correct looks like>
RISK: <one line: something that isn't a defect but the orchestrator should know>
REASON: <one line: why this verdict>
```

One `DEFECT:` line per defect (none for ACCEPT), zero or more `RISK:` lines, one `REASON:` line. Line numbers refer to the file as it is now in this worktree.

---

## Defects the first review found

<<PREV_DEFECTS>>

Its risks: <<PREV_RISKS>>

## Digest of the fix-up run (measured over the whole task)

```
<<DIGEST>>
```

## The agent's fix-up report (a lead, not evidence)

<<REPORT>>

## Task section

<<TASK_SECTION>>

## Shared context

<<SHARED_CONTEXT>>

## Whole task (`git diff --stat <<START>>..HEAD`)

```
<<STAT>>
```

## Fix-up diff (`git diff <<PREV_HEAD>>..HEAD`)

```diff
<<DIFF>>
```

<<FLAG_NOTES>>
