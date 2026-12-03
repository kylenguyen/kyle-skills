# Plan format

`plan.md` follows `templates/plan.md`. The checker (`scripts/check-plan.sh`) parses it, so keep the structure exact: section headings as in the template, one `### T<n>: <title>` heading per task, and each task field as a top-level bullet `- <field>:` starting in column 0.

## Sections

| Section | Contents | Why |
|---|---|---|
| Header lines | Plan name, base branch, feature branch, worker model, max parallel; optionally `- Verify timeout: \`<seconds>\`` (default 900) when one verify command can run longer | The orchestrator reads these to set up the run |
| Goal | 2 to 5 lines: what the feature does, as observable outcomes | Gives every worker the purpose behind its task |
| Value | Who benefits and how (Users, Business, Operations, Maintainers, System, Other teams, Other), then the Added complexity table: each new moving part, who benefits, what changes for them, and what is missing without it | Every new moving part earns its place, and the user can veto items on review. Workers never see it |
| Scope | In scope and out of scope, as bullets | Stops workers adding nearby features |
| Constraints and assumptions | Defaults chosen for open questions, compatibility rules, performance limits | The user corrects these on review; workers obey them |
| Shared context | Stack and versions, commands, conventions, gotchas, supporting docs index | Pasted into every brief; the worker has nothing else in common |
| Task overview | Table from `check-plan.sh --table` | The orchestrator's map of dependencies and waves |
| Tasks | One section per task | Pasted into that task's brief |
| End-to-end verification | Checks run once every task is merged | Proves the feature, not just the parts |
| Execution notes (optional) | Slow suites, costly live checks, tests that must not run in parallel | For the orchestrator only; workers never see it |

## Shared context

Everything every task needs, nothing only one task needs (that goes in the task).

| Item | Example |
|---|---|
| Stack and versions | `Node 20, TypeScript 5.4, Fastify 4.26, Prisma 5.12, Vitest 1.6` |
| Commands | Install, build, typecheck, lint, test (whole suite and one file). Only commands seen to work |
| Conventions | Error handling, naming, file layout, test style, each with one example file:line |
| Gotchas | Generated files not to edit, tests already failing on the base branch, slow suites, things that look wrong but are deliberate |
| Supporting docs | One line per doc in the folder and when to read it |

## Task fields

| Field | Required | Rule |
|---|---|---|
| `### T<n>: <title>` | yes | Imperative title, under about 60 characters; becomes the commit subject `T<n>: <title>` |
| `depends_on` | yes | `[]` or `[T1, T3]`. Only tasks whose output this task uses. No cycles |
| `executor` | yes | `worker` (the cheap model) or `opus`. Prefer `worker` plus a `gate:` (below): `opus` only when writing the code itself needs judgement the plan can't pre-make |
| `spec` | no | `outcome` for a bigger task whose contract the plan fixes and whose implementation the worker chooses (see Outcome tasks below). Leave it out for a fully specified task |
| `model` | no | A full `provider/model` id to run this worker task on instead of the plan's worker model, for hard but fully specified code (`opencode-go/deepseek-v4-pro`) |
| `review` | no | `opus`: the Opus reviewer runs at a higher effort (`xhigh`), and with a non-Claude reviewer the orchestrator also reads the full diff itself. For auth, payments, data migrations, concurrency, or any task where a subtle bug is expensive |
| `files` | yes | One line of backticked paths, comma separated. Add ` (new)` after a path the task creates. Globs allowed. Every file the task may change, tests included; the orchestrator rejects diffs outside it |
| `read_first` | no | Supporting docs or sections the worker must read, as paths (`docs/<plan>/interfaces.md#orders`). Keep it short; each costs worker context |
| `context` | yes | Interfaces consumed and produced, written as code; existing code to change or copy, with file:line in backticks (`src/a.py:12-30`, or `:40-52` after a path on the same line) so the checker can verify it; constants, names and messages to use verbatim |
| `steps` | yes | Numbered. One action each, naming the file, function and behaviour. In an outcome task, one step per deliverable ("Write `rules.py` and its tests") |
| `test_cases` | yes | The tests to add: name, setup or input, expected result. Start each entry with the test name in double quotes; several names on one line are fine (`- "test_a", "test_b" (...)`). In an outcome task an entry may give the behaviour and leave the input values to the worker. `none: <reason>` only when the task has no behaviour to test (pure config, a type-only change covered by typecheck) |
| `acceptance` | no | Observable outcomes that `test_cases` and `verify` don't already prove, checked by the reviewer against the diff ("the old endpoint still returns 200"). Leave it out when they would only repeat the tests |
| `verify` | yes | Numbered exact commands, each with `expect:` and the output that proves success. Then any manual check, marked `Manual:` |
| `gate` | no | Checks only the orchestrator runs, after the diff is accepted and before it lands: live runs against real services, calibration, benchmarks, listening or looking at output. Numbered like `verify` (command, `expect:`), then `Manual:` steps. Left out of the worker's brief, so the worker's `verify` must still prove the code offline |
| `out_of_scope` | no | Tempting neighbours inside or next to the listed `files` that a worker might helpfully fix. `files` already blocks edits elsewhere |

## Rules

1. **Self-contained.** The worker sees Shared context, its own task section and its `read_first` files. If it uses another task's output, write that interface into `context` exactly as the upstream task defines it.
2. **Decided.** No step leaves a choice to the worker: names, file locations, error messages, status codes, library calls and test names are all fixed by the plan. An outcome task fixes the same contract and leaves only the implementation inside it open.
3. **Small.** One concern, about 5 files or fewer, about 300 changed lines or fewer; an outcome task up to about 8 files and 600 lines. Split anything bigger: interface first, then implementation, then callers. Cheap models degrade fast on large tasks.
4. **Testable alone.** After its dependencies are merged, a task's verify commands pass with only its own changes added. They must not need running services, secrets or the internet unless the task says how to start them locally. Scope them to the task (`vitest run src/export`); the orchestrator runs the whole suite after each merge.
5. **Named expectations.** Say which new tests must exist and pass, and quote the output that proves it. That stops a worker passing by writing no tests.
6. **Overlap is allowed, but costs a rerun.** Tasks in the same wave may touch the same file. When the second one's rebase conflicts, execute-plan reruns it from the new feature tip, so prefer splitting along file lines when the split is natural.
7. **One commit per task.** Each task lands as exactly one commit, subject `T<n>: <title>`, with the trailer `Plan: <plan-name>`. Update mode finds done tasks by this trailer.
8. **No doc-only tasks.** Code comments and docstrings belong to the task that writes the code.
9. **No history.** Present tense, current design only. No "we decided", "originally", "changed from".
10. **Justified.** Every new moving part (module, dependency, abstraction, config option, flag, migration, service) has an Added complexity row that names who benefits, what changes for them and what breaks or goes missing without it. Every task delivers a Goal outcome or one of those rows.

## Gated tasks

A task that needs Opus only for the part a worker can't do (call a live API, tune a constant against real output, judge audio or video) is a `worker` task with a `gate:`. The worker writes the code and offline tests; the gate holds the live part.

```markdown
- executor: worker
- verify:
  1. `uv run pytest tests/unit/tts -q` → expect: exit 0, `6 passed`
- gate:
  1. `uv run pytest tests/live/test_tts_live.py -q` → expect: exit 0, `2 passed`
  2. Manual: play `out/sample.wav`; the voice is clear, no clipping, pauses at the commas.
```

## Outcome tasks

`spec: outcome` moves the implementation detail from the plan to the worker, so Opus writes a contract instead of pseudocode. Use it when `design.md` and `interfaces.md` already hold the rules the code follows, and the work is routine inside that contract: a module and its tests, a stage that copies an existing one, wiring plus the tests it breaks.

The plan still fixes, in `context`:

- every file, as usual;
- the public names and signatures other code uses, written out or pointed at in `interfaces.md`;
- every string a user, a report or a test sees, verbatim (messages, reasons, keys);
- the upstream interfaces consumed, with "import, don't redefine";
- ordering, precedence, rounding and units wherever they decide the result;
- the existing code to copy, as file:line;
- test names and what each one proves, and the verify commands.

The worker chooses the internal structure, private helpers, the order of the work and the test input values (fixtures, synthetic data). Keep a fully specified task, not an outcome task, for exact numeric logic the design docs don't hold, a contract other tasks build on before it lands, and anything marked `review: opus`.

`context` opens with one `Outcome:` line saying what exists and works once the task lands. `steps` lists the deliverables, one per step.

## Example task

```markdown
### T3: Add CSV serialiser for order exports
- depends_on: [T1]
- executor: worker
- files: `src/export/csv.ts` (new), `src/export/csv.test.ts` (new)
- read_first: `docs/order-export/interfaces.md#exportrow`
- context:
  - T1 adds this type in `src/export/types.ts`; import it, don't redefine it:
    ```ts
    export interface ExportRow { orderId: string; placedAt: Date; totalCents: number; status: "paid" | "refunded" }
    ```
  - Follow the pure-function style of `src/report/format.ts:12-40` (no classes, named exports).
  - Column order and headers, verbatim: `order_id,placed_at,total,status`.
- steps:
  1. Create `src/export/csv.ts` exporting `toCsv(rows: ExportRow[]): string`.
  2. Write the header line, then one line per row, joined with `\n`, with a trailing `\n`.
  3. Format `placedAt` with `toISOString()` and `total` as `totalCents / 100` with exactly 2 decimals (`(1999/100).toFixed(2)` gives `19.99`).
  4. Quote a field with double quotes only if it contains `,`, `"` or a newline; double any `"` inside it.
- test_cases:
  - "writes header only for empty input": `[]` gives `"order_id,placed_at,total,status\n"`.
  - "formats one row": orderId `A1`, placedAt `2026-01-02T03:04:05.000Z`, totalCents `1999`, status `paid` gives line `A1,2026-01-02T03:04:05.000Z,19.99,paid`.
  - "quotes fields with commas": orderId `A,1` gives `"A,1"`.
  - "escapes quotes": orderId `A"1` gives `"A""1"`.
- acceptance:
  - `toCsv` is exported from `src/export/csv.ts` with the signature above.
  - The four test cases exist and pass; no other file changed.
- verify:
  1. `pnpm tsc --noEmit` → expect: exit 0, no output.
  2. `pnpm vitest run src/export/csv.test.ts` → expect: exit 0, `4 passed`, with the four test names above.
- out_of_scope: the HTTP route (T4), streaming large exports, `src/report/`.
```
