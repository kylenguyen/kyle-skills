# {Feature name} plan

- Plan: `{plan-name}`
- Base branch: `{base}`
- Feature branch: `feature/{plan-name}`
- Worker model: `{worker-model}`
- Max parallel: `{max-parallel}`

## Goal

{2 to 5 lines: what the feature does once finished, as outcomes a user or caller can observe.}

## Value

{Delete the lines that don't apply. An avoided loss (outage, breach, data corruption) counts as value.}

- Users: {end users and customers: how their experience changes}
- Business: {revenue, cost, compliance, legal, reputation}
- Operations: {running and supporting it in production: on-call, support, admin}
- Maintainers: {people and agents who change the code later}
- System: {reliability, performance, security, data integrity, resource use}
- Other teams: {services, API consumers and data consumers that depend on it}
- Other: {name the beneficiary and the effect you could observe}

Added complexity:

| Item | Who benefits | What changes for them | Without it |
|---|---|---|---|
| {new module, dependency, abstraction, config option, flag, migration or service; one row each, or one row reading "None"} | {a named person, team or system} | {an effect you could observe} | {what breaks, gets slower or goes missing} |

## Scope

In scope:
- {item}

Out of scope:
- {item}

## Constraints and assumptions

- {Default chosen for an open question, compatibility rule, performance limit. Delete the section if there are none.}

## Shared context

- Stack: {language, framework and library versions}
- Install: `{command}`
- Build: `{command, or "none"}`
- Typecheck: `{command, or "none"}`
- Lint: `{command}`
- Test, whole suite: `{command}`
- Test, one file: `{command with a path placeholder}`
- Conventions:
  - {Error handling, naming, layout, test style, each with an example file:line}
- Gotchas:
  - {Generated files, tests already failing on the base branch, slow suites, deliberate oddities}
- Supporting docs:
  - [design.md](design.md): {when to read it}
  - [interfaces.md](interfaces.md): {when to read it}

## Task overview

{Paste the output of `check-plan.sh plan.md --table` here.}

| Task | Title | Depends on | Wave | Executor |
|---|---|---|---|---|
| T1 | {title} | - | 1 | worker |

## Tasks

### T1: {Imperative title}
- depends_on: []
- executor: worker
- files: `{path}` (new), `{path}`
- read_first: `docs/{plan-name}/interfaces.md#{heading}`
- context:
  - {Interface consumed or produced, as code}
  - {Existing code to change or copy, with file:line}
- steps:
  1. {One action, naming the file and function}
  2. {Step}
- test_cases:
  - "{test name}": {setup or input} gives {expected result}.
- acceptance:
  - {Optional: an outcome test_cases and verify don't already prove}
- verify:
  1. `{command}` → expect: {exit code and decisive output}
- out_of_scope: {Optional: tempting neighbours not to touch}

### T2: {Imperative title}
- depends_on: [T1]
- executor: worker
- files: `{path}`
- context:
  - {...}
- steps:
  1. {...}
- test_cases:
  - {...}
- verify:
  1. {...}

## End-to-end verification

Run in the integration worktree on `feature/{plan-name}` once every task is merged. Every step must pass before the feature is reported done.

Branch-wide checks:
1. `{install command}` → expect: exit 0
2. `{build command}` → expect: exit 0
3. `{typecheck command}` → expect: exit 0
4. `{lint command}` → expect: exit 0
5. `{whole test suite}` → expect: exit 0; failures only those listed under Gotchas
6. `git log --format=%s {base}..feature/{plan-name}` → expect: one `T<n>: <title>` line per task, nothing else except plan updates

Feature scenarios:
1. {Scenario name}: {exact commands or requests} → expect: {output}
2. {Scenario crossing task boundaries} → expect: {output}

Manual or service-dependent checks:
1. {Exact steps and expected result, or delete this list if there are none}

## Execution notes

- {For the orchestrator only: slow suites, costly live checks, tests that must not run in parallel. Delete the section if there are none.}
