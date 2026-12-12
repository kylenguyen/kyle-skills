# Writing for the worker model

Each task runs in a fresh agent on a cheap, fast model (DeepSeek 4.1 Flash by default). It is capable at writing code to a clear spec and weak at everything around the spec: exploring, choosing between designs, recalling exact library APIs, noticing it has gone wrong. Write each task so the spec is the whole job.

## How cheap workers fail, and what the plan does about it

| Failure | Countermeasure in the task |
|---|---|
| Guesses a design when the task is open | Decide everything: names, locations, messages, codes, test names. Never "choose an appropriate", "as needed", "etc." |
| Invents library calls or uses the wrong version's API | Name the pinned version in Shared context; show the exact call, copied from repo code (file:line) or from `references/<lib>.md` |
| Redefines a type another task already created | Write the upstream type in `context` and say "import it from `<path>`, don't redefine it" |
| Explores the repo and runs out of context | Give file:line pointers for everything it must read; keep `read_first` short |
| Edits files outside its scope, or "fixes" nearby code | Exact `files` list; `out_of_scope` names the tempting neighbours |
| Writes no tests, or tests that assert nothing | `test_cases` with concrete inputs and expected outputs; verify quotes the test names and the pass count |
| Weakens or skips a failing test | Say in `out_of_scope`: "don't change existing tests"; list already-failing tests under Gotchas |
| Claims success without running checks | Verify commands with exact expected output; the orchestrator re-runs them itself |
| Loses the thread in long tasks | One concern, about 5 files and 300 lines at most (8 and 600 for an outcome task); numbered steps |
| Stops at the first plausible solution and misses edge cases | List each edge case as a step and a test case |

## Wording

- Use exact identifiers in backticks: `toCsv`, `src/export/csv.ts`, `ExportRow`. Never "the serialiser module".
- Use imperative steps that name the file: "In `src/export/csv.ts`, add ...". One action per step.
- Show, don't describe, anything with a precise form: signatures, schemas, SQL, config keys, error messages, CLI output. A three-line code block beats a paragraph.
- In an outcome task, write the contract and the outcomes, not the steps. Fix every value the tests or other code see; leave fixtures and internals to the worker. Point at the design section that holds the rules instead of restating it as steps.
- For non-obvious logic, give a short skeleton or pseudo-code and the reason in one sentence. Leave routine code to the worker; writing it for them makes the plan long and the task pointless.
- Give literal values: `timeout 5000 ms`, `status 409`, `"Order not found"`.
- Don't write fallbacks for when the worker is stuck: its brief already tells it to stop and report BLOCKED rather than improvise. Write "if X doesn't work, try Y" only when Y is a decision you have made.
- Avoid pronouns that point across steps ("update it there"); repeat the name.
- Keep Shared context to what every task needs; long shared material goes in a supporting doc that only the tasks that need it list in `read_first`.

## Sizing

| Signal | Action |
|---|---|
| More than about 5 files or 300 changed lines | `spec: outcome` if the design docs hold the rules and it stays under about 8 files and 600 lines; otherwise split: contracts, then logic, then wiring |
| Several small tasks on one module, each with its own tests, specified step by step | Merge them into one outcome task |
| Steps span unrelated modules | Split by module |
| Needs a design call the plan can't make now | `executor: opus`, or spike it yourself during planning and write down the result |
| Under about 30 lines | `executor: opus`, or merge into a neighbouring task with the same files |
| Touches auth, payments, secrets, crypto, permissions | `review: opus`; `executor: opus` only if the design itself is still open |
| Needs a live service, real output to tune against, or a human to listen or look | `gate:` with that part; the worker writes the code and offline tests |

## Verify commands

- Run each one on the base branch while planning, to confirm the command itself works (the new tests will not exist yet; the command must still be valid).
- Give the expected exit code and the decisive output: `exit 0, "4 passed"`, `prints {"status":"ok"}`, `HTTP 201 and body.id is a UUID`.
- Prefer commands that run offline after install. If a check needs a service, give the command that starts it locally and the one that stops it.
- Don't add a file-scope check (`git diff --name-only`); the orchestrator checks every task's scope itself, and the worker runs verify before it commits, so such a command gives different output for each.
