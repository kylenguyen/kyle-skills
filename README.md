# kyle-skills

A collection of [Agent Skills](https://docs.claude.com/en/docs/claude-code/skills) for Claude Code. Each skill is a self-contained folder under `skills/` with a `SKILL.md` entry point that Claude loads when a request matches the skill's description.

## Skills

| Skill | What it does |
|---|---|
| [build-plan](skills/build-plan/SKILL.md) | Writes a detailed technical implementation plan, or updates an existing one, as a folder under `docs/<plan-name>/`: the main plan, an execution runbook for the orchestrator, and design docs, interface contracts and library references where needed. Breaks the feature into dependent tasks small and explicit enough for a cheap worker model (DeepSeek 4.1 Flash by default) to implement in a fresh agent each, with test cases and exact verify commands per task, one commit per task, a rebase and conflict protocol for parallel tasks, and an end-to-end check. A checker script validates the plan and computes parallel waves; a cold-read sub-agent flags gaps a literal reader would hit. Plans only, never implements. |
| [execute-plan](skills/execute-plan/SKILL.md) | Executes a build-plan plan from `docs/<plan-name>/`. Claude Code orchestrates and each worker task runs in a fresh opencode agent on DeepSeek Flash, one agent per task in its own git worktree, with a brief built from the plan: shared context, the task section verbatim and its `read_first` docs inlined. A wrapper re-runs each task's verify commands and checks the diff (files outside scope, removed assertions, skip markers, stubs, missing named tests, edits outside the worktree), so review trusts measured results. Fix-ups continue the worker's session. Accepted tasks land as one commit each on `feature/<plan-name>`, re-tested with the whole suite after every rebase, then the plan's end-to-end checks run. Never merges or pushes unless asked. |
| [delegate-to-subagent](skills/delegate-to-subagent/SKILL.md) | Plans a feature as small self-contained tasks, then has a cheaper model (pi or omp running DeepSeek by default) implement them in throwaway Docker containers on a remote server, while Claude writes the briefs, reviews and merges. The wrapper runs the verify commands and guard checks on the diff itself, so review trusts measured results rather than the sub-agent's report. Modes: plan, execute a plan (one commit per task on a feature branch, conflicts resolved, end-to-end check), or delegate a single task. Never merges to `main`. |
| [ai-opportunity-scout](skills/ai-opportunity-scout/SKILL.md) | Finds the best AI product area for a fast, low-maintenance, patient builder to focus on next, and designs cheap prototype probes to test it. Generates seed ideas, clusters them into areas wide enough to pivot within, and scores them the way early-stage investors such as Y Combinator screen startups, adapted to the builder's edges. Recommends a primary area, an opening round of parallel probes with a focus rule, signal thresholds and a pivot map. Orchestrates roughly 21–34 sub-agents depending on depth. |
| [tighten-docs](skills/tighten-docs/SKILL.md) | Simplifies the wording of docs and instructions in a repo or directory (READMEs, AGENTS.md, SKILL.md and prompts, templates, code comments). Cuts filler, repetition and historical trails, then checks that no command, path, number, placeholder or trigger phrase was lost and has a reviewer sub-agent confirm agent instructions still behave the same. Edits in place, never commits. |

## Installation

### Prerequisites

- [Claude Code](https://docs.claude.com/en/docs/claude-code) installed and signed in.
- Web search available in your Claude Code session. `ai-opportunity-scout` depends on current facts; without search the run is marked degraded, time-sensitive claims are tagged as unverified and their scores are capped.
- For `execute-plan`: [opencode](https://opencode.ai) on the same host, signed in to a provider that serves DeepSeek Flash (`opencode models | grep deepseek`), plus git and Python 3.8+.
- For `delegate-to-subagent`: a Linux host with Docker, git and jq that you can reach by passwordless ssh, an API key for the sub-agent's model provider stored on that host, and `jq` locally. Claude Code can also run on that host itself (`server: local`, no ssh). One-time setup is in [server-setup.md](skills/delegate-to-subagent/references/server-setup.md).

### 1. Clone the repo

```bash
git clone <repo-url> ~/workspace/kyle-skills
```

### 2. Install the skills

Pick one option.

**Option A: personal install (all projects).** Symlink each skill into your user skills directory so `git pull` keeps them up to date:

```bash
mkdir -p ~/.claude/skills
for skill in ~/workspace/kyle-skills/skills/*/; do
  ln -sfn "$skill" ~/.claude/skills/"$(basename "$skill")"
done
```

**Option B: project install (one repo, shared with the team).** Copy the skills you need into the target project's `.claude/skills/` directory and commit them there:

```bash
mkdir -p /path/to/project/.claude/skills
cp -r ~/workspace/kyle-skills/skills/ai-opportunity-scout /path/to/project/.claude/skills/
```

### 3. Verify

Start a new Claude Code session (skills are discovered at session start) and ask:

```
What skills are available?
```

`ai-opportunity-scout` should appear in the list. You can also invoke it directly with `/ai-opportunity-scout`.

### Updating

- Option A: `git -C ~/workspace/kyle-skills pull`, then start a new session.
- Option B: re-copy the skill folder into the project.

### Uninstalling

```bash
rm ~/.claude/skills/ai-opportunity-scout   # removes the symlink only, not the repo
```

## Usage

Describe what you want in plain language; Claude picks the skill from its description. For example:

```
Find AI business opportunities in last-mile grocery logistics for SEA retailers. Depth: quick.
```

`ai-opportunity-scout` confirms the scope, your builder profile (build speed, operating-load ceiling, return horizon, channels) and the approximate sub-agent count before it spends any tokens. It then writes all outputs to `./opportunity-scout-runs/<YYYY-MM-DD>-<scope-slug>/` in your current directory. The final `report.md` names a primary area and the first probe to ship, sets out an opening round of parallel probes across the finalists with a rule for choosing which one to focus on, gives a brief for each area with its probe plan and pivot map, and includes a funnel report showing why every other area was dropped.

When you have run a probe, come back with the results (for example "P1 in the primary area got 140 visitors and 6 pre-orders"). The skill applies the thresholds set in the playbook and proposes the next move from the pivot map, without rerunning the funnel.

Token cost scales with depth (`quick` ~21 sub-agents, `standard` ~27, `deep` ~34). Start with `quick` to try it out.

For `delegate-to-subagent`, start with a plan, review it, then execute it:

```
Plan the CSV export feature as tasks for sub-agents.
Execute docs/csv-export-plan.md
```

Or hand over one change: `Delegate adding pagination tests for src/api/orders to a sub-agent.` Claude runs a preflight check (`delegate.sh doctor`) first. Execute mode works in a separate worktree on `feature/<feature>`, keeps its state in `.subagent-runs/` so an interrupted run can resume, stops to ask when spend reaches the run cap (USD 5 by default), and ends with a report of each task's status, fix-up rounds and cost.

For `tighten-docs`, name the scope or run it from the directory you want tightened:

```
Tighten the wording in @skills/dr-report/ and remove history that isn't needed to run it.
```

It shows the files in scope and waits for confirmation, edits them in place, and writes a report to `.tighten-docs/<date>-<scope>/report.md` listing every removed instruction for you to check. Review with `git diff`. Ask for "report only" to get proposed versions without touching the files.

## Data handling

Skills in this repo search the public web. Do not put Confidential or Secret data, customer PII, credentials or unpublished financials into a scope or prompt. Follow the FPG AI Acceptable Use Policy.

`delegate-to-subagent` sends the repo's contents and the task briefs to the sub-agent's model provider (DeepSeek by default). Only use it on code that policy allows you to share with that provider, and keep secrets out of tracked files.

## Repository layout

```
skills/
  <skill-name>/
    SKILL.md        # entry point: frontmatter (name, description) + instructions
    prompts/        # sub-agent prompt templates with {PLACEHOLDERS}
    references/     # rubrics, schemas, policies the skill reads on demand
    templates/      # output templates
    scripts/        # executables some skills run (shell scripts, Dockerfiles)
```

See [AGENTS.md](AGENTS.md) for conventions when adding or editing skills.
