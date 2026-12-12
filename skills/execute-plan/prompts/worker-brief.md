# Task <<TASK_ID>>: <<TITLE>>

You are implementing one task in the git repository in your current working directory. This brief is all the context you have, and nobody will answer questions while you work.

## Rules

1. Do exactly what the task section says. Every design decision has been made for you: if the task seems wrong, impossible or ambiguous, stop and report BLOCKED with the reason instead of improvising.
   If the task has `spec: outcome`, its contract is fixed (files, public names and signatures, quoted strings, rules, test names, verify commands) and the implementation inside it is yours: choose the internal structure, private helpers and test input values that make each outcome and test hold. Report BLOCKED only when the contract itself is missing something or contradicts the code.
2. Change only these files: <<FILES>>. If another file truly must change, stop and report BLOCKED.
3. Read the `read_first` files and the file:line pointers before you write code. Use the exact names, signatures, messages and values given.
4. Write the simplest code that meets the task: no parameters, options, abstractions, layers or generality it doesn't ask for. Don't refactor, rename or reformat code the task doesn't need. Don't add dependencies.
5. Never skip, delete or loosen existing tests or assertions.
6. No TODOs, stubs, placeholder values or commented-out code.
7. Write the tests listed in `test_cases`, then run every `verify` command and fix what fails. If a failure is outside your task, leave it and report it.
8. Don't read or print environment variables or secrets, and don't reach internal hosts.
9. When everything passes, make exactly one commit:
   ```bash
   git add <<FILES_SPACE_SEPARATED>>
   git commit -m "<<TASK_ID>>: <<TITLE>>" -m "<one line: why this change>" -m "Plan: {plan-name}"
   ```
10. Stop once every verify command passes and the commit is made.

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
