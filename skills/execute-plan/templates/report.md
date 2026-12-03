# {Plan name}: execution report

- Plan: `docs/{plan-name}/plan.md`
- Feature branch: `feature/{plan-name}` at `{sha}`, integration worktree `{path}`
- Worker model: `{model}` (escalation: `{model}`, used for {task ids or "none"})

## Tasks

| Task | Executor | Status | Commit | Runs | Fix-up rounds | Conflict | Notes |
|---|---|---|---|---|---|---|---|
| T1 | worker | merged | `abc1234` | 1 | 0 | none | |

Status: merged, blocked or skipped. Conflict: none, or the number of reruns from a new feature tip.

## End-to-end verification

| Step | Command or scenario | Expected | Result |
|---|---|---|---|
| 1 | `{command}` | {expect} | pass / fail: {key output} |

## Manual checks still to do

1. {Step from the plan, or "None"}

## Plan changes during the run

- {Task added or edited, why, and who benefits; or "None"}

## Not verified

- {Anything the plan's checks don't cover that the reviewer should know, or "Nothing beyond the plan's own limits"}
