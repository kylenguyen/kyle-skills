# Supporting docs

Everything in `docs/<plan-name>/` is read by the orchestrator, and parts of it by workers through `read_first`. Each doc costs context for every reader, so add one only when it carries information the implementation or testing needs. Describe the current design in present tense; never record how it was reached.

## Always

| File | Contents |
|---|---|
| `plan.md` | From `templates/plan.md`. Format in `references/plan-format.md` |
| `execution.md` | From `templates/execution.md`: the orchestrator's runbook, with the worker brief filled in for this repo |

## When needed

| File | Add it when | Contents |
|---|---|---|
| `design.md` | The feature has more than one moving part: new modules, data flow across layers, background jobs, state machines, migrations | Components and responsibilities; a Mermaid diagram of data or control flow; where state lives; error handling and retries; config and feature flags; migration and rollback steps; security and performance limits |
| `interfaces.md` | Two or more tasks share a contract | Each contract as code, under its own `##` heading so tasks can link `interfaces.md#<heading>`: types, function signatures, DB schema (DDL or ORM model), HTTP endpoints with request and response JSON and status codes, events and message shapes, CLI flags and output |
| `e2e.md` | The E2E check needs scripts, seed data, fixtures, or more than about 10 steps | Setup, each scenario with commands and expected output, teardown. `plan.md` keeps a short E2E section that points here |
| `references/<topic>.md` | Tasks call a library or external API whose exact usage is not already shown in repo code | Pinned version; the exact calls, options and return shapes the tasks need, copied from official docs or the library source; link to the source. Not a tutorial |

## Rules

- Tasks inline the parts of these docs they cannot work without (the signature they implement or call). `read_first` is for wider background, so a worker that skims it still has what it needs.
- One source of truth per contract: if `interfaces.md` and a task disagree, the plan is wrong. When a contract changes, update `interfaces.md` and every task that inlines it (grep the folder).
- No secrets, credentials, internal hostnames, customer data or production config in any doc. Use synthetic examples.
- No meeting notes, option comparisons, decision logs or change history.
