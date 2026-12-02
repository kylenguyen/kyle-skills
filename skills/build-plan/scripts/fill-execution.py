#!/usr/bin/env python3
"""Write docs/<plan-name>/execution.md from templates/execution.md without reading it into context.

Usage:
  fill-execution.py <docs/<plan-name>/plan.md> --worktree-root DIR [--max-parallel N]
                    [--base B] [--worker-model M] [--title T] [--notes FILE] [--force]

Plan name, base branch, worker model and title come from plan.md's header (`# <Title> plan`,
`- Plan:`, `- Base branch:`, `- Worker model:`) unless given. --notes FILE inserts a
`## Repo notes` section (FILE's text) before `## 1. Set up`. Fails if any {placeholder} is left.

Exit codes: 0 written, 1 error, 2 bad usage.
"""
import argparse
import os
import re
import sys

SKILL_DIR = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
TEMPLATE = os.path.join(SKILL_DIR, "templates", "execution.md")


def header(text, label):
    m = re.search(rf"^- {label}: `?([^`\n]+?)`?\s*$", text, re.M)
    return m.group(1).strip() if m else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("plan")
    ap.add_argument("--worktree-root", required=True)
    ap.add_argument("--max-parallel", default="3")
    ap.add_argument("--base")
    ap.add_argument("--worker-model")
    ap.add_argument("--title")
    ap.add_argument("--notes")
    ap.add_argument("--force", action="store_true", help="overwrite an existing execution.md")
    a = ap.parse_args()
    if not os.path.isfile(a.plan):
        sys.exit(f"fill-execution.py: no plan at {a.plan}")
    text = open(a.plan).read()
    m = re.search(r"^# (.+?) plan\s*$", text, re.M)
    values = {
        "{Feature name}": a.title or (m.group(1) if m else None),
        "{plan-name}": header(text, "Plan") or os.path.basename(os.path.dirname(os.path.abspath(a.plan))),
        "{base}": a.base or header(text, "Base branch"),
        "{worker-model}": a.worker_model or header(text, "Worker model"),
        "{worktree-root}": a.worktree_root.rstrip("/"),
        "{max-parallel}": str(a.max_parallel),
    }
    missing = [k for k, v in values.items() if not v]
    if missing:
        sys.exit(f"fill-execution.py: no value for {', '.join(missing)}; pass it as an option")
    out = open(TEMPLATE).read()
    for k, v in values.items():
        out = out.replace(k, v)
    if a.notes:
        notes = open(a.notes).read().strip()
        if "\n## 1. Set up" not in out:
            sys.exit("fill-execution.py: template has no '## 1. Set up' heading for --notes")
        out = out.replace("\n## 1. Set up", f"\n## Repo notes\n\n{notes}\n\n## 1. Set up", 1)
    left = sorted(set(re.findall(r"\{[A-Za-z][A-Za-z -]*\}", out)))
    if left:
        sys.exit(f"fill-execution.py: placeholders left: {', '.join(left)}")
    dest = os.path.join(os.path.dirname(os.path.abspath(a.plan)), "execution.md")
    if os.path.exists(dest) and not a.force:
        sys.exit(f"fill-execution.py: {dest} exists; pass --force to overwrite")
    open(dest, "w").write(out)
    print(f"wrote {dest}: " + ", ".join(f"{k}={v}" for k, v in values.items()))


if __name__ == "__main__":
    main()
