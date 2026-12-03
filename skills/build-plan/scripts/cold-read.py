#!/usr/bin/env python3
"""Cold-read a build-plan plan with the real worker model, through opencode, read-only.

Usage:
  cold-read.py <docs/<plan-name>/plan.md> [--tasks T1,T4] [--batch 5] [--model M] [--timeout SEC]

Groups the plan's `executor: worker` tasks (or --tasks) into batches of --batch, fills
prompts/cold-reader.md for each, and runs one read-only opencode session per batch, all in
parallel, from the repository root. Prints each batch's report, then a summary line per task.

Model: --model, else $BUILD_PLAN_COLD_READ_MODEL, else the plan's `Worker model` line when it
holds a full provider/model id, else opencode-go/deepseek-v4.1-flash.

Files go to <git-common-dir>/build-plan/<plan-name>/cold-read-<time>/batch-<n>/
(prompt.md, transcript.jsonl, stderr.log, report.md).

Exit codes: 0 every batch returned a report, 1 a batch failed (error, timeout, no report) or
opencode is missing, 2 bad usage.
"""
import argparse
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time

SKILL_DIR = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
PROMPT = os.path.join(SKILL_DIR, "prompts", "cold-reader.md")
CONFIG = os.path.join(SKILL_DIR, "config", "opencode-cold-reader.json")
DEFAULT_MODEL = "opencode-go/deepseek-v4.1-flash"


def die(msg, code=1):
    print(f"cold-read.py: {msg}", file=sys.stderr)
    sys.exit(code)


def git(cwd, *args):
    return subprocess.run(["git", "-C", cwd, *args], capture_output=True, text=True, check=True).stdout.strip()


def parse_plan(path):
    text = open(path).read()
    m = re.search(r"^- Worker model: `?([^`\s]+)`?", text, re.M)
    worker_model = m.group(1) if m else None
    tasks, section, cur = [], None, None
    for line in text.splitlines():
        if line.startswith("## "):
            section, cur = line[3:].strip(), None
        elif section == "Tasks" and line.startswith("### "):
            m = re.match(r"### (T\d+):", line)
            cur = {"id": m.group(1), "executor": None} if m else None
            if cur:
                tasks.append(cur)
        elif cur and line.startswith("- executor:"):
            cur["executor"] = line.split(":", 1)[1].strip().strip("`")
    return worker_model, tasks


def parse_transcript(path):
    info = {"tokens_in": 0, "tokens_out": 0, "errors": [], "report": ""}
    texts, last = {}, None
    if not os.path.isfile(path):
        return info
    for line in open(path, errors="replace"):
        try:
            e = json.loads(line)
        except json.JSONDecodeError:
            continue
        part = e.get("part") or {}
        t = e.get("type")
        if t == "step_finish":
            tok = part.get("tokens") or {}
            info["tokens_in"] += tok.get("input") or 0
            info["tokens_out"] += (tok.get("output") or 0) + (tok.get("reasoning") or 0)
        elif t == "text":
            last = part.get("messageID")
            texts.setdefault(last, []).append(part.get("text", ""))
        elif t not in ("step_start", "tool_use") and "error" in json.dumps(e).lower():
            info["errors"].append(json.dumps(e)[:300])
    if last:
        info["report"] = "\n".join(texts[last]).strip()
    return info


def main():
    ap = argparse.ArgumentParser(description="Cold-read a plan with the worker model (read-only opencode).")
    ap.add_argument("plan")
    ap.add_argument("--tasks", help="comma-separated task ids (default: every executor: worker task)")
    ap.add_argument("--batch", type=int, default=5)
    ap.add_argument("--model")
    ap.add_argument("--timeout", type=int, default=900)
    args = ap.parse_args()

    if not os.path.isfile(args.plan):
        die(f"no plan at {args.plan}", 2)
    if not shutil.which("opencode"):
        die("opencode not on PATH")
    plan = os.path.abspath(args.plan)
    plan_dir = os.path.dirname(plan)
    plan_name = os.path.basename(plan_dir)
    root = git(plan_dir, "rev-parse", "--show-toplevel")
    common = git(plan_dir, "rev-parse", "--path-format=absolute", "--git-common-dir")

    worker_model, tasks = parse_plan(plan)
    known = {t["id"] for t in tasks}
    if args.tasks:
        ids = [t.strip() for t in args.tasks.split(",") if t.strip()]
        unknown = [t for t in ids if t not in known]
        if unknown:
            die(f"unknown task ids: {', '.join(unknown)}", 2)
    else:
        ids = [t["id"] for t in tasks if t["executor"] == "worker"]
    if not ids:
        die("no tasks to read", 2)
    model = (args.model or os.environ.get("BUILD_PLAN_COLD_READ_MODEL")
             or (worker_model if worker_model and "/" in worker_model else None) or DEFAULT_MODEL)

    out = os.path.join(common, "build-plan", plan_name, time.strftime("cold-read-%Y%m%d-%H%M%S"))
    template = open(PROMPT).read()
    env = dict(os.environ, OPENCODE_CONFIG=CONFIG, OPENCODE_DISABLE_AUTOUPDATE="1", PWD=root)
    batches = [ids[i:i + args.batch] for i in range(0, len(ids), args.batch)]
    procs = []
    for n, batch in enumerate(batches, 1):
        bdir = os.path.join(out, f"batch-{n}")
        os.makedirs(bdir)
        prompt = (template.replace("{PLAN_PATH}", plan).replace("{TASK_IDS}", ", ".join(batch))
                  .replace("{WORKER_MODEL}", model))
        open(os.path.join(bdir, "prompt.md"), "w").write(prompt)
        cmd = ["opencode", "run", "--standalone", "--auto", "--format", "json", "--archived",
               "--model", model, "--title", f"{plan_name} cold-read {n}", prompt]
        p = subprocess.Popen(cmd, cwd=root, env=env, stdin=subprocess.DEVNULL, start_new_session=True,
                             stdout=open(os.path.join(bdir, "transcript.jsonl"), "w"),
                             stderr=open(os.path.join(bdir, "stderr.log"), "w"))
        procs.append((n, batch, bdir, p, time.time()))

    deadline = time.time() + args.timeout
    failed = False
    verdicts = {}
    for n, batch, bdir, p, t0 in procs:
        status = "ok"
        try:
            code = p.wait(timeout=max(1, deadline - time.time()))
        except subprocess.TimeoutExpired:
            os.killpg(p.pid, signal.SIGTERM)
            try:
                p.wait(timeout=30)
            except subprocess.TimeoutExpired:
                os.killpg(p.pid, signal.SIGKILL)
                p.wait()
            code, status = 124, "timeout"
        info = parse_transcript(os.path.join(bdir, "transcript.jsonl"))
        open(os.path.join(bdir, "report.md"), "w").write(info["report"])
        if status == "ok" and (code != 0 or not info["report"]):
            status = "error"
        failed |= status != "ok"
        print(f"=== batch {n}: {', '.join(batch)} status={status} model={model} "
              f"tokens={info['tokens_in']}in/{info['tokens_out']}out time={round(time.time() - t0)}s")
        if status != "ok":
            print(f"    exit={code}; see {bdir}/stderr.log")
            for e in info["errors"][:3]:
                print(f"    {e}")
        print(info["report"] or "(no report)")
        print()
        for m in re.finditer(r"^## (T\d+)\b(.*?)(?=^## T\d+\b|\Z)", info["report"], re.M | re.S):
            body = m.group(2)
            v = re.search(r"VERDICT:\s*([a-z ]+)", body)
            blk = re.search(r"BLOCKING:(.*?)(?:MINOR:|VERDICT:|\Z)", body, re.S)
            items = re.findall(r"^\s*-\s+(.*)$", blk.group(1), re.M) if blk else []
            nblk = 0 if not blk or re.match(r"\s*none\b", blk.group(1)) else \
                len([i for i in items if not re.match(r"none\b", i.strip(), re.I)])
            verdicts[m.group(1)] = (v.group(1).strip() if v else "?", nblk)

    print("=== summary")
    for t in ids:
        v, nblk = verdicts.get(t, ("missing", 0))
        print(f"{t}: {v}, blocking={nblk}")
    print(f"files: {out}")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
