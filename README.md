# kyle-skills

A collection of [Agent Skills](https://docs.claude.com/en/docs/claude-code/skills) for Claude Code. Each skill is a self-contained folder under `skills/` with a `SKILL.md` entry point that Claude loads when a request matches the skill's description.

## Skills

| Skill | What it does |
|---|---|
| [build-plan](skills/build-plan/SKILL.md) | Writes a detailed technical implementation plan, or updates an existing one, as a folder under `docs/<plan-name>/`: the main plan, and design docs, interface contracts and library references where needed. Breaks the feature into dependent tasks small and explicit enough for a cheap worker model (DeepSeek 4.1 Flash by default) to implement in a fresh agent each (or, for routine work whose rules the design docs hold, bigger `spec: outcome` tasks that fix the contract and leave the implementation to the worker), with test cases and exact verify commands per task, one commit per task, and an end-to-end check. A checker script validates the plan and computes parallel waves; a cold read on the worker model itself flags gaps a literal reader would hit. Plans only, never implements. |
| [execute-plan](skills/execute-plan/SKILL.md) | Executes a build-plan plan from `docs/<plan-name>/`. A script (`worker.py auto`) runs each worker task in a fresh opencode agent on DeepSeek Flash, one agent per task in its own git worktree, with a brief built from the plan; re-runs its verify commands and checks the diff (files outside scope, removed assertions, skip markers, stubs, missing named tests) plus a red check that the new tests fail without the code; has a fresh Opus session review each diff; sends fix-ups back to the worker's session; and lands accepted tasks as one commit each on `feature/<plan-name>`, re-tested with the whole suite after every rebase. Claude Code handles only what the script parks, then runs the plan's end-to-end checks. Never merges or pushes unless asked. |
| [make-slide](skills/make-slide/SKILL.md) | Turns a brief, notes or a document into an editable 16:9 slide deck (.pptx for PowerPoint, Google Slides or Keynote). Proposes an outline for approval, writes a deck spec, and renders it with a script that measures every line of text, rejects slides that overflow, and prints a fit report; a preview script writes contact sheets for a visual check. Colours and an optional logo come from a theme file. |
| [tighten-docs](skills/tighten-docs/SKILL.md) | Simplifies the wording of docs and instructions in a repo or directory (READMEs, AGENTS.md, SKILL.md and prompts, templates, code comments). Cuts filler, repetition and historical trails, then checks that no command, path, number, placeholder or trigger phrase was lost and has a reviewer sub-agent confirm agent instructions still behave the same. Edits in place, never commits. |

## Installation

### Prerequisites

- [Claude Code](https://docs.claude.com/en/docs/claude-code) installed and signed in.
- For `execute-plan`: [opencode](https://opencode.ai) on the same host, signed in to a provider that serves DeepSeek Flash (`opencode models | grep deepseek`), plus git and Python 3.8+.
- For `make-slide`: Python 3.8+ with `python-pptx`, `Pillow` and `resvg_py` (`pip install python-pptx Pillow resvg_py`). LibreOffice and poppler (`pdftoppm`) are optional; with them, previews are exact instead of wireframes.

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
cp -r ~/workspace/kyle-skills/skills/build-plan /path/to/project/.claude/skills/
```

### 3. Verify

Start a new Claude Code session (skills are discovered at session start) and ask:

```
What skills are available?
```

`build-plan` should appear in the list. You can also invoke it directly with `/build-plan`.

### Updating

- Option A: `git -C ~/workspace/kyle-skills pull`, then start a new session.
- Option B: re-copy the skill folder into the project.

### Uninstalling

```bash
rm ~/.claude/skills/build-plan   # removes the symlink only, not the repo
```

## Usage

Describe what you want in plain language; Claude picks the skill from its description.

For `build-plan` and `execute-plan`, write a plan, review it, then run it:

```
Plan the CSV export feature as tasks for a coding agent.
Execute the plan in docs/csv-export-plan/.
```

`build-plan` writes the plan folder under `docs/<plan-name>/`, with one commit per task and exact verify commands. `execute-plan` then runs each task in a fresh opencode agent in its own git worktree, re-checks the diff, and lands accepted tasks on `feature/<plan-name>`. It never merges or pushes unless asked.

For `tighten-docs`, name the scope or run it from the directory you want tightened:

```
Tighten the wording in @skills/dr-report/ and remove history that isn't needed to run it.
```

It shows the files in scope and waits for confirmation, edits them in place, and writes a report to `.tighten-docs/<date>-<scope>/report.md` listing every removed instruction for you to check. Review with `git diff`. Ask for "report only" to get proposed versions without touching the files.

For `make-slide`, give it the material and the audience:

```
Make a 6-slide deck for the leadership team from these notes on the Q3 platform review.
```

It proposes an outline and waits for approval, then writes `<Topic> — Deck v0.1.pptx` and contact-sheet previews in the working directory. To use your own colours or logo, copy `skills/make-slide/assets/theme.json`, edit it, and ask for the deck to use it.

## Data handling

These skills pass prompts and repo content to model providers. Do not put Confidential or Secret data, customer PII, credentials or unpublished financials into a scope or prompt. Follow your organisation's AI usage policy.

`execute-plan` sends the task brief and code diffs to the worker's model provider (DeepSeek by default). Only use it on code that policy allows you to share with that provider, and keep secrets out of tracked files.

## Repository layout

```
skills/
  <skill-name>/
    SKILL.md        # entry point: frontmatter (name, description) + instructions
    prompts/        # sub-agent prompt templates with {PLACEHOLDERS}
    references/     # rubrics, schemas, policies the skill reads on demand
    templates/      # output templates
    scripts/        # executables some skills run (shell scripts, Python, Dockerfiles)
    assets/         # files a skill's scripts use (fonts, icons, themes)
    tests/          # regression tests for a skill's scripts
```

See [AGENTS.md](AGENTS.md) for conventions when adding or editing skills.
