# Fix-up round {ROUND} for {TASK_ID}: {TITLE}

Review of your work found the defects below. The brief you were given at the start of this session still applies in full: same files, same rules, same verify commands.

## Defects

{DEFECTS: one per line, `path:line: what is wrong, what correct looks like`}

## Failing output

```
{FAILING_OUTPUT: the failing verify tail from the digest, or "None"}
```

## What to do

1. Fix each defect, changing only the files the brief lists.
2. Rerun every verify command from the brief and fix what fails.
3. Make one more commit (the orchestrator squashes later):
   ```bash
   git add <the files you changed>
   git commit -m "{TASK_ID}: fix-up {ROUND}" -m "Plan: {PLAN_NAME}"
   ```
4. Reply in the same report format as before: STATUS, COMMIT, VERIFY, DEVIATIONS, OPEN ISSUES.

If a defect is wrong or can't be fixed inside your files, don't work around it: report STATUS: BLOCKED with the reason.
