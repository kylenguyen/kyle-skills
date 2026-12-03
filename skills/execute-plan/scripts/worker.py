#!/usr/bin/env python3
"""Run one build-plan task on an opencode worker, then measure the result yourself.

Usage:
  worker.py doctor   [--model M] [--live]
  worker.py run      --plan P --task Tn --worktree DIR [--base REF] [--model M] [--timeout SEC]
                     [--notes FILE] [--message FILE] [--session ID] [--run-id ID]
                     [--setup CMD | --no-setup] [--also T1,T2] [--suite] [--no-red]
  worker.py check    --plan P --task Tn --worktree DIR [--base REF] [--also T1,T2] [--suite]
                     [--run-id ID] [--no-red]
  worker.py baseline --plan P --worktree DIR
  worker.py review   --plan P --task Tn --worktree DIR [--model M] [--effort E] [--from-run ID]
                     [--timeout SEC] [--full]
  worker.py gate     --plan P --task Tn --worktree DIR [--timeout SEC]
  worker.py land     --plan P --task Tn --worktree DIR [--body FILE] [--trailer LINE]...
                     [--keep-conflict] [--accept-check] [--skip-gate] [--keep-worktree] [--no-setup]
  worker.py resolve  --plan P --task Tn --worktree DIR [--model M] [--timeout SEC] [--session ID]
  worker.py note     --plan P --task Tn TEXT

run      builds the brief from the plan (or sends --message FILE instead: a fix-up with --session
         continues the task's opencode session), runs the install command (not when continuing a
         session), runs opencode headless in DIR, then runs `check`.
check    measures DIR against the task without an agent: commits and diff since the merge base
         with --base, guard flags, the task's verify commands (plus --also tasks' verify, plus
         the plan's typecheck, lint and whole test suite with --suite). Then the red check
         (skip with --no-red): with the task's non-test files put back as they were before the
         task and its tests kept, the verify commands that run those tests must fail; any that
         pass are flagged tests_pass_without_change. DIR is restored to HEAD afterwards.
baseline runs the plan's typecheck, lint and whole suite in DIR and records the exit codes, so
         later --suite results can tell new failures from old ones.

review   reviews the latest run on Opus by default (`claude -p`, read-only, on the user's Claude
         login; effort medium, xhigh for `review: opus` tasks), or on an opencode model with
         --model provider/model: gives it the task section, the latest run's digest and report,
         and the diff; prints its verdict (ACCEPT, FIXUP or ESCALATE), its defects, a filled
         fix-up draft for FIXUP, and why the orchestrator must still read the diff, if it must.
         After a FIXUP whose fix-up only added commits, it reviews just the fix-up diff against the
         defects it sent back (scope=fixup); --full, or a fix-up of half the diff or more, reviews all.
gate     runs the task's gate: commands (live runs, calibration, benchmarks) in DIR, each with a
         per-command timeout, and lists its manual steps. The orchestrator judges the output;
         land refuses a gated task until a gate run on the current HEAD has no failure.
land     integrates an accepted task: rebases DIR onto the feature branch, squashes to one
         `Tn: <title>` commit with the Plan trailer, re-runs the install command, measures with
         every merged task's verify and the whole suite, fast-forwards the feature branch in its
         own worktree, removes DIR and its branch, and marks the task merged in state.json.
         Stops without landing on a conflict (aborted, or left in progress with --keep-conflict)
         or a failing check. Exit 0 landed, 3 not landed.
resolve  resolves a rebase conflict with a worker: squashes and starts the rebase unless one is in
         progress, fills prompts/conflict-brief.md (conflicted files, the merged tasks that touched
         them, both sides' verify commands), lets the worker edit and `git add`, then checks no
         conflict markers are left, continues the rebase itself and measures. Rerun land after.
note     appends TEXT to the task's notes in state.json.

run, check, review, gate, land and resolve keep the task's entry in state.json current (status,
runs, session, fix-up rounds, verdict, gate, land result); notes are yours, through `note`.

Results go to <git-common-dir>/execute-plan/<plan>/<run-id>/ (result.json, report.md,
transcript.jsonl, verify/). The last lines printed are a digest; trust it over the worker's report.

Exit codes: 0 finished (read the digest for pass or fail), 1 could not run, 2 bad usage.
"""
import argparse
import fcntl
import fnmatch
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time

sys.dont_write_bytecode = True  # keep the skill folder free of __pycache__
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import plan as planlib  # noqa: E402

SKILL_DIR = planlib.SKILL_DIR
OPENCODE_CONFIG = os.path.join(SKILL_DIR, "config", "opencode-worker.json")
DEFAULT_MODEL = os.environ.get("EXECUTE_PLAN_MODEL", "opencode-go/deepseek-v4.1-flash")
DEFAULT_TIMEOUT = 1800
CMD_TIMEOUT = 900
SETUP_TIMEOUT = 900

TEST_PATH = re.compile(r"(^|/)(tests?|__tests__|spec)/|[._-](test|spec)\.[a-z]+$|(^|/)test_[^/]+\.py$|_test\.go$")
SKIP_MARKERS = re.compile(
    r"\.skip\(|\bxit\(|\bxdescribe\(|\bxtest\(|\.only\(|\bit\.todo\(|\btest\.todo\(|"
    r"@pytest\.mark\.(skip|xfail)|@unittest\.skip|\bt\.Skip(Now|f)?\(|#\[ignore\]|@Disabled\b|@Ignore\b")
TODO_MARKERS = re.compile(r"\b(TODO|FIXME|XXX)\b|NotImplementedError|unimplemented!\(|todo!\(")
ARTIFACTS = re.compile(r"(^|/)(__pycache__|\.pytest_cache|\.mypy_cache|\.ruff_cache|node_modules)(/|$)")
ASSERTION = re.compile(r"\b(assert\w*|expect|should|require\.\w+|t\.(Error|Fatal)f?)\b")


def die(msg, code=1):
    print(f"worker.py: {msg}", file=sys.stderr)
    sys.exit(code)


def git(wt, *args, check=True):
    r = subprocess.run(["git", "-C", wt, *args], capture_output=True, text=True)
    if check and r.returncode != 0:
        die(f"git {' '.join(args)} failed: {r.stderr.strip()}")
    return r.stdout


def run_dir(wt, plan_name, run_id):
    common = git(wt, "rev-parse", "--path-format=absolute", "--git-common-dir").strip()
    d = os.path.join(common, "execute-plan", plan_name, run_id)
    os.makedirs(os.path.join(d, "verify"), exist_ok=True)
    return d


def resolve_model(arg, plan, task=None):
    if arg:
        return arg
    if task and task.get("model") and "/" in task["model"]:
        return task["model"]
    wm = plan.get("worker_model") or ""
    return wm if "/" in wm else DEFAULT_MODEL


def run_shell(cmd, cwd, timeout, log_path):
    """Run cmd with bash in cwd, output to log_path. Returns (exit, seconds, output)."""
    t0 = time.time()
    with open(log_path, "w") as log:
        log.write(f"$ {cmd}\n")
        log.flush()
        p = subprocess.Popen(["bash", "-c", cmd], cwd=cwd, stdout=log, stderr=subprocess.STDOUT,
                             start_new_session=True)
        try:
            code = p.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            os.killpg(p.pid, signal.SIGKILL)
            p.wait()
            code = 124
            log.write(f"\n[timed out after {timeout}s]\n")
    with open(log_path, errors="replace") as f:
        out = f.read()
    return code, round(time.time() - t0, 1), out


def tail(text, n=15):
    lines = text.rstrip("\n").splitlines()
    return "\n".join(lines[-n:])


def expect_hints(expect, output):
    """Quoted strings in an expect: line that the output does not contain."""
    wanted = re.findall(r'"([^"]+)"', expect) + re.findall(r"`([^`]+)`", expect)
    return [w for w in wanted if w not in output]


def expected_exit(expect):
    m = re.search(r"\bexit(?: code)?\s+(\d+)", expect)
    return int(m.group(1)) if m else 0


def run_verify(items, wt, vdir, prefix):
    results = []
    for i, item in enumerate(items, 1):
        log = os.path.join(vdir, f"{prefix}-{i}.log")
        code, secs, out = run_shell(item["cmd"], wt, CMD_TIMEOUT, log)
        want = expected_exit(item.get("expect", ""))
        missing = expect_hints(item.get("expect", ""), out) if code == want else []
        verdict = "fail" if code != want else ("check" if missing else "pass")
        results.append({"source": prefix, "cmd": item["cmd"], "expect": item.get("expect", ""),
                        "exit": code, "expected_exit": want, "seconds": secs, "verdict": verdict,
                        "missing_from_output": missing, "log": log, "tail": tail(out)})
    return results


def baseline_path(wt, plan_name):
    common = git(wt, "rev-parse", "--path-format=absolute", "--git-common-dir").strip()
    return os.path.join(common, "execute-plan", plan_name, "baseline.json")


def suite_items(plan):
    return [{"cmd": plan["commands"][k], "expect": "exit 0", "name": k}
            for k in ("typecheck", "lint", "test_suite") if k in plan["commands"]]


def worktrees(wt):
    """(path, branch ref) of every worktree of the repo."""
    out, path, branch = [], None, ""
    for line in git(wt, "worktree", "list", "--porcelain").splitlines() + [""]:
        if line.startswith("worktree "):
            path, branch = line[9:], ""
        elif line.startswith("branch "):
            branch = line[7:]
        elif not line and path:
            out.append((path, branch))
            path = None
    return out


def other_checkouts(wt):
    """HEAD and status lines of the repo's other worktrees, to catch a worker editing outside its own.
    Task worktrees (branch task/...) are skipped: parallel workers change those legitimately."""
    states = {}
    for path, branch in worktrees(wt):
        if (os.path.realpath(path) != os.path.realpath(wt) and os.path.isdir(path)
                and not branch.startswith("refs/heads/task/")):
            head = git(path, "rev-parse", "HEAD", check=False).strip()
            status = git(path, "status", "--porcelain", check=False).splitlines()
            states[path] = (head, status)
    return states


def landed_log(wt):
    common = git(wt, "rev-parse", "--path-format=absolute", "--git-common-dir").strip()
    return os.path.join(common, "execute-plan", "landed-commits")


def moved_by_land(path, old, new, landed):
    """True if HEAD in path moved from old to new only by fast-forwarding to commits `land` made."""
    if not old or not new:
        return False
    if subprocess.run(["git", "-C", path, "merge-base", "--is-ancestor", old, new]).returncode != 0:
        return False
    commits = git(path, "rev-list", f"{old}..{new}", check=False).split()
    return bool(commits) and all(c in landed for c in commits)


def referenced_paths(agent, wt):
    """Paths the agent's tool calls named: file tool paths, plus absolute, ~ and ../ paths in shell commands."""
    home = os.path.expanduser("~")
    refs = set(agent["abs_paths"])
    for cmd, cwd in agent["commands"]:
        cmd = re.sub(r"\$\{?HOME\}?", home, cmd)
        here = cwd if cwd and os.path.isabs(cwd) else wt
        for tok in re.findall(r"[^\s'\";|&<>()`=,]+", cmd):
            if tok.startswith("~"):
                tok = home + tok[1:]
            if tok.startswith("/"):
                refs.add(tok)
            elif tok == ".." or tok.startswith("../"):
                refs.add(os.path.join(here, tok))
    return {os.path.realpath(r) for r in refs}


def escapes(wt, before, after, agent):
    """Split changes to other checkouts during an agent run into ones the agent's tool calls point at
    (ESCAPED) and ones they don't (the user or another agent working there). HEAD moves that are
    `land` fast-forwarding the integration worktree are expected and ignored."""
    landed = set(open(landed_log(wt)).read().split()) if os.path.isfile(landed_log(wt)) else set()
    refs = referenced_paths(agent, wt)
    own = os.path.realpath(wt)
    hard, soft = [], []
    for path, (head, status) in after.items():
        if path not in before or before[path] == (head, status):
            continue
        bhead, bstatus = before[path]
        files = sorted({l[3:].split(" -> ")[-1].strip('"').rstrip("/") for l in set(bstatus) ^ set(status)})
        moved = head != bhead and not moved_by_land(path, bhead, head, landed)
        if not moved and not files:
            continue
        root = os.path.realpath(path)
        mine = [r for r in refs if (r == root or r.startswith(root + "/"))
                and not (r == own or r.startswith(own + "/"))]
        targets = [os.path.join(root, f) for f in files]
        hit = (moved and mine) or any(t == r or t.startswith(r + "/") for t in targets for r in mine)
        what = ([f"HEAD {bhead[:10]} -> {head[:10]}"] if moved else []) + files[:5]
        (hard if hit else soft).append(f"{path} ({', '.join(what)})")
    return hard, soft


def matches(path, patterns):
    for p in patterns:
        if path == p or fnmatch.fnmatch(path, p) or path.startswith(p.rstrip("/") + "/"):
            return True
    return False


TEST_SUPPORT = re.compile(r"(^|/)(fixtures?|testdata|__snapshots__|__fixtures__)/|(^|/)conftest\.py$")


class Interrupted(Exception):
    pass


def raise_interrupted(*_):
    raise Interrupted()


def red_check(task, wt, start, rdir):
    """Prove the task's tests catch the change: put back the pre-task version of every non-test file
    the task changed, keep its tests, run the verify commands that run those tests, and require them
    to fail. The worktree is restored to HEAD afterwards. Returns a result dict, or None when the task
    changed no test files."""
    rows = [l.split("\t") for l in git(wt, "diff", "--no-renames", "--name-status", f"{start}..HEAD").splitlines() if l]
    tests = [p for s, p in rows if s != "D" and (TEST_PATH.search(p) or TEST_SUPPORT.search(p))]
    if not tests:
        return None
    code = [(s, p) for s, p in rows if not (TEST_PATH.search(p) or TEST_SUPPORT.search(p))]
    if not code:
        return {"verdict": "skipped", "reason": "the task changed only test files", "tests": tests}
    if git(wt, "status", "--porcelain", "--untracked-files=no").strip():
        return {"verdict": "skipped", "reason": "uncommitted changes to tracked files", "tests": tests}

    items = [v for v in task["verify"] if not v["manual"]]
    if not items:
        return {"verdict": "skipped", "reason": "no verify commands", "tests": tests}
    keys = set()
    for t in tests:
        stem = re.sub(r"\.[^./]+$", "", t)
        keys |= {t, os.path.basename(t), os.path.basename(stem), stem.replace("/", ".")}
    keys = {k for k in keys if len(k) >= 5}  # a bare "test" or "index" would match every command
    targeted = [v for v in items if any(k in v["cmd"] for k in keys)]

    at_start = [p for s, p in code if s != "A"]
    added = [p for s, p in code if s == "A"]
    old_term = signal.signal(signal.SIGTERM, raise_interrupted)
    try:
        if at_start:
            git(wt, "checkout", start, "--", *at_start)
        for p in added:
            if os.path.lexists(os.path.join(wt, p)):
                os.remove(os.path.join(wt, p))
        results = run_verify(targeted or items, wt, os.path.join(rdir, "verify"), "red")
    finally:
        # Tests too: a test run against the old code may rewrite snapshots or fixtures.
        at_head = [p for s, p in rows if s != "D"]
        gone = [p for s, p in code if s == "D"]
        if at_head:
            git(wt, "checkout", "HEAD", "--", *at_head)
        if gone:
            git(wt, "rm", "-q", "-f", "--ignore-unmatch", "--", *gone)
        signal.signal(signal.SIGTERM, old_term)
        if git(wt, "status", "--porcelain", "--untracked-files=no").strip():
            die(f"could not restore {wt} to HEAD after the red check; run `git -C {wt} status`")
    passing = [r for r in results if r["verdict"] != "fail"]
    # Targeted commands each run a task test file, so each must fail. Without one, the fallback set
    # may hold typecheck or lint commands that pass either way, so only all passing counts.
    green = passing if targeted else (passing if len(passing) == len(results) else [])
    return {"verdict": "green" if green else "red", "targeted": bool(targeted), "tests": tests,
            "reverted": [p for _, p in code], "results": results, "passing": [r["cmd"] for r in green]}


def measure(plan, task, wt, base, also, suite, rdir, red=False):
    start = git(wt, "merge-base", "HEAD", base).strip()
    head = git(wt, "rev-parse", "HEAD").strip()
    commits = [l for l in git(wt, "log", "--format=%H%x09%s", f"{start}..HEAD").splitlines() if l]
    bodies = git(wt, "log", "--format=%B%x00", f"{start}..HEAD")

    numstat = [l.split("\t") for l in git(wt, "diff", "--numstat", f"{start}..HEAD").splitlines() if l]
    added = sum(int(a) for a, _, _ in numstat if a.isdigit())
    removed = sum(int(r) for _, r, _ in numstat if r.isdigit())
    name_status = [l.split("\t") for l in git(wt, "diff", "--name-status", f"{start}..HEAD").splitlines() if l]
    changed = sorted({row[-1] for row in name_status})
    deleted = sorted(row[1] for row in name_status if row[0] == "D")
    porcelain = [l for l in git(wt, "status", "--porcelain").splitlines() if l]
    dirty = sorted({l[3:].split(" -> ")[-1] for l in porcelain
                    if not (l.startswith("??") and ARTIFACTS.search(l[3:]))})

    patterns = [f["path"] for f in task["files"]]
    outside = sorted(p for p in set(changed) | set(dirty) if not matches(p, patterns))

    diff = git(wt, "diff", "-U0", f"{start}..HEAD")
    cur_file, plus, skips, todos, assertions_removed = None, [], [], [], []
    for line in diff.splitlines():
        if line.startswith("+++ "):
            cur_file = line[6:] if line.startswith("+++ b/") else None
        elif line.startswith("--- "):
            continue
        elif line.startswith("+") and cur_file:
            text = line[1:]
            plus.append(text)
            if SKIP_MARKERS.search(text):
                skips.append(f"{cur_file}: {text.strip()[:100]}")
            if TODO_MARKERS.search(text):
                todos.append(f"{cur_file}: {text.strip()[:100]}")
        elif line.startswith("-") and cur_file and TEST_PATH.search(cur_file) and ASSERTION.search(line[1:]):
            assertions_removed.append(f"{cur_file}: {line[1:].strip()[:100]}")
    plus_text = "\n".join(plus)

    def found(name):
        variants = {name, name.lower(), name.replace(" ", "_"), name.lower().replace(" ", "_"),
                    name.replace(" ", "-")}
        hay = plus_text + "\n" + plus_text.lower()
        return any(v in hay for v in variants)

    missing_tests = [n for n in task["test_names"] if not found(n)]

    flags = []
    if not commits:
        flags.append("no_commit")
    if not changed and not dirty:
        flags.append("no_changes")
    if dirty:
        flags.append("uncommitted_changes: " + ", ".join(dirty[:10]))
    if outside:
        flags.append("outside_files: " + ", ".join(outside[:20]))
    if [d for d in deleted if TEST_PATH.search(d)]:
        flags.append("test_files_deleted: " + ", ".join(d for d in deleted if TEST_PATH.search(d)))
    if assertions_removed:
        flags.append(f"assertions_removed ({len(assertions_removed)}): " + "; ".join(assertions_removed[:5]))
    if skips:
        flags.append(f"skip_or_only_markers ({len(skips)}): " + "; ".join(skips[:5]))
    if todos:
        flags.append(f"todo_or_stub ({len(todos)}): " + "; ".join(todos[:5]))
    if missing_tests:
        flags.append("test_names_not_in_diff: " + "; ".join(f'"{n}"' for n in missing_tests))
    want_subject = f"{task['id']}: {task['title']}"
    if commits:
        first_subject = commits[-1].split("\t", 1)[1]
        if first_subject != want_subject or f"Plan: {plan['name']}" not in bodies:
            flags.append(f"commit_message: got \"{first_subject}\", want \"{want_subject}\" with trailer "
                         f"\"Plan: {plan['name']}\"")

    vdir = os.path.join(rdir, "verify")
    manual = [v["text"] for v in task["verify"] if v["manual"]]
    verify = run_verify([v for v in task["verify"] if not v["manual"]], wt, vdir, task["id"])
    for tid in also:
        other = planlib.find_task(plan, tid)
        verify += run_verify([v for v in other["verify"] if not v["manual"]], wt, vdir, tid)
    suite_results = []
    if suite:
        suite_results = run_verify(suite_items(plan), wt, vdir, "suite")
        bp = baseline_path(wt, plan["name"])
        base_exit = json.load(open(bp)) if os.path.isfile(bp) else {}
        for r in suite_results:
            if r["verdict"] == "fail" and base_exit.get(r["cmd"], 0) != 0:
                r["verdict"] = "fail-at-baseline"

    gating = [r for r in verify + suite_results if r["verdict"] != "fail-at-baseline"]
    n_pass = sum(1 for r in gating if r["verdict"] == "pass")
    if not gating:
        overall = "none"
    elif any(r["verdict"] == "fail" for r in gating):
        overall = "fail"
    elif any(r["verdict"] == "check" for r in gating):
        overall = "check"
    else:
        overall = "pass"
    red_result = None
    if red and commits and overall in ("pass", "check"):
        red_result = red_check(task, wt, start, rdir)
        if red_result and red_result["verdict"] == "green":
            flags.append("tests_pass_without_change: " + "; ".join(red_result["passing"])
                         + " (passes with the task's code reverted and its tests kept)")
    return {
        "start": start, "head": head, "commits": len(commits),
        "commit_subjects": [c.split("\t", 1)[1] for c in reversed(commits)],
        "diff": {"added": added, "removed": removed, "files": changed},
        "flags": flags, "verify": verify, "suite": suite_results, "manual_checks": manual,
        "verify_summary": f"{overall} ({n_pass}/{len(gating)})", "verify_overall": overall,
        "red": red_result,
    }


def parse_transcript(path):
    info = {"session": None, "tokens": {"input": 0, "output": 0, "reasoning": 0, "cache_read": 0},
            "cost": 0.0, "tool_calls": 0, "tool_errors": 0, "errors": [], "report": "",
            "abs_paths": set(), "commands": []}
    last_msg, texts = None, {}
    if not os.path.isfile(path):
        info["abs_paths"] = []
        return info
    for line in open(path, errors="replace"):
        try:
            e = json.loads(line)
        except json.JSONDecodeError:
            continue
        info["session"] = info["session"] or e.get("sessionID")
        part = e.get("part") or {}
        t = e.get("type")
        if t == "step_finish":
            tok = part.get("tokens") or {}
            for k in ("input", "output", "reasoning"):
                info["tokens"][k] += tok.get(k) or 0
            info["tokens"]["cache_read"] += (tok.get("cache") or {}).get("read") or 0
            info["cost"] += part.get("cost") or 0
        elif t == "tool_use":
            info["tool_calls"] += 1
            state = part.get("state") or {}
            if state.get("status") == "error":
                info["tool_errors"] += 1
            inp = state.get("input") or {}
            for key in ("path", "filePath", "workdir", "cwd"):
                v = inp.get(key)
                if isinstance(v, str) and os.path.isabs(v):
                    info["abs_paths"].add(v)
            if isinstance(inp.get("command"), str):
                info["commands"].append((inp["command"], inp.get("workdir") or inp.get("cwd")))
        elif t == "text":
            mid = part.get("messageID")
            texts.setdefault(mid, []).append(part.get("text", ""))
            last_msg = mid
        elif t not in ("step_start",) and "error" in json.dumps(e).lower():
            info["errors"].append(json.dumps(e)[:400])
    if last_msg:
        info["report"] = "\n".join(texts[last_msg]).strip()
    info["cost"] = round(info["cost"], 4)
    info["abs_paths"] = sorted(info["abs_paths"])
    return info


def worker_status(report):
    m = re.search(r"STATUS:\s*\**\s*(DONE|BLOCKED)", report)
    return m.group(1) if m else "NO_REPORT"


def digest(res, detail=False):
    """The run summary; detail adds the red check's output tails, for the reviewer."""
    d = res["measure"]["diff"] if res.get("measure") else {"added": 0, "removed": 0, "files": []}
    m = res.get("measure") or {}
    head = (f"{res['task']} status={res['status']}"
            + (f" worker={res['worker_status']}" if "worker_status" in res else "")
            + f" verify={m.get('verify_summary', 'skipped')} flags={len(m.get('flags', []))}"
            + f" commits={m.get('commits', 0)} diff=+{d['added']}/-{d['removed']} in {len(d['files'])} files")
    if res.get("agent"):
        a = res["agent"]
        head += (f" tokens={a['tokens']['input']}in/{a['tokens']['output']}out cost=${a['cost']}"
                 f" time={a['seconds']}s session={a['session']}")
    lines = [head]
    for f in m.get("flags", []):
        lines.append(f"  flag: {f}")
    for r in m.get("verify", []) + m.get("suite", []):
        lines.append(f"  {r['verdict']:<5} [{r['source']}] {r['cmd']}  (exit {r['exit']}, {r['seconds']}s)")
        if r["verdict"] != "pass":
            lines.append(f"        expect: {r['expect']}")
            if r["missing_from_output"]:
                lines.append(f"        not in output: {r['missing_from_output']}")
            if r["verdict"] == "fail":
                lines += ["        | " + l for l in r["tail"].splitlines()]
    red = m.get("red")
    if red:
        if red["verdict"] == "skipped":
            lines.append(f"  red-check skipped: {red['reason']}")
        else:
            n_fail = sum(1 for r in red["results"] if r["verdict"] == "fail")
            lines.append(f"  red-check {red['verdict']}: {n_fail}/{len(red['results'])} "
                         f"{'test' if red['targeted'] else 'verify'} commands fail with the task's code reverted"
                         f" ({len(red['reverted'])} file{'' if len(red['reverted']) == 1 else 's'}) and its tests kept")
            if detail:
                for r in red["results"]:
                    lines.append(f"    {'fails' if r['verdict'] == 'fail' else 'PASSES'} {r['cmd']}  (exit {r['exit']})")
                    lines += ["        | " + l for l in r["tail"].splitlines()[-4:]]
    for mc in m.get("manual_checks", []):
        lines.append(f"  manual: {mc}")
    if res.get("agent", {}).get("errors"):
        lines.append(f"  agent errors: {len(res['agent']['errors'])} (see result.json)")
    lines.append(f"  results: {res['run_dir']}")
    return "\n".join(lines)


def load_task(args):
    plan = planlib.parse_plan(args.plan)
    task = planlib.find_task(plan, args.task)
    wt = os.path.abspath(args.worktree)
    if not os.path.isdir(wt):
        die(f"no worktree at {wt}")
    base = args.base or plan["feature_branch"]
    branch = git(wt, "rev-parse", "--abbrev-ref", "HEAD").strip()
    if branch in (base, plan["feature_branch"], plan.get("base")):
        die(f"{wt} is on {branch}; run tasks in their own task worktree, not the integration one")
    also = [t.strip() for t in (args.also or "").split(",") if t.strip()]
    return plan, task, wt, base, also


def cmd_check(args):
    plan, task, wt, base, also = load_task(args)
    rid = args.run_id or f"{plan['name']}-{task['id'].lower()}-check"
    rdir = run_dir(wt, plan["name"], rid)
    res = {"task": task["id"], "run_id": rid, "run_dir": rdir, "status": "checked",
           "measure": measure(plan, task, wt, base, also, args.suite, rdir, red=not args.no_red)}
    json.dump(res, open(os.path.join(rdir, "result.json"), "w"), indent=2)
    update_state(wt, plan, task["id"], change=add_run(rid), status="review", worktree=wt,
                 verify=res["measure"]["verify_summary"])
    print(digest(res))


def run_opencode(prompt, wt, model, config, title, timeout, rdir, session=None):
    """Run opencode headless in wt. Returns (agent info from the transcript, other checkouts it changed,
    other checkouts that changed without the agent pointing at them)."""
    cmd = ["opencode", "run", "--standalone", "--auto", "--format", "json", "--archived",
           "--model", model, "--title", title]
    if session:
        cmd += ["--session", session]
    cmd.append(prompt)
    # opencode takes its project directory from $PWD, not the process cwd.
    env = dict(os.environ, OPENCODE_CONFIG=config, OPENCODE_DISABLE_AUTOUPDATE="1", PWD=wt)
    others_before = other_checkouts(wt)
    transcript = os.path.join(rdir, "transcript.jsonl")
    t0 = time.time()
    timed_out = False
    with open(transcript, "w") as out, open(os.path.join(rdir, "stderr.log"), "w") as err:
        p = subprocess.Popen(cmd, cwd=wt, stdout=out, stderr=err, stdin=subprocess.DEVNULL,
                             env=env, start_new_session=True)
        try:
            code = p.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            os.killpg(p.pid, signal.SIGTERM)
            try:
                p.wait(timeout=30)
            except subprocess.TimeoutExpired:
                os.killpg(p.pid, signal.SIGKILL)
                p.wait()
            code = 124
    agent = parse_transcript(transcript)
    agent.update({"exit": code, "seconds": round(time.time() - t0), "timed_out": timed_out})
    escaped, others = escapes(wt, others_before, other_checkouts(wt), agent)
    return agent, escaped, others


def agent_flags(res, agent, escaped, others, wt):
    """Copy the agent info into res and put its escape flags first."""
    res["agent"] = {k: v for k, v in agent.items() if k not in ("report", "abs_paths", "commands")}
    flags = res["measure"]["flags"] if res.get("measure") else res.setdefault("flags", [])
    root = os.path.realpath(wt)
    outside = [p for p in agent["abs_paths"] if not (os.path.realpath(p) + "/").startswith(root + "/")]
    if others:
        flags.insert(0, "other_checkout_changed: " + "; ".join(others)
                     + " (no tool call of this run points there: likely you or another agent)")
    if outside:
        flags.insert(0, "tool_paths_outside_worktree: " + ", ".join(outside[:10]))
    if escaped:
        flags.insert(0, "ESCAPED: this run changed other checkouts: " + "; ".join(escaped))


def cmd_run(args):
    plan, task, wt, base, also = load_task(args)
    if not shutil.which("opencode"):
        die("opencode not on PATH")
    rid = args.run_id or f"{plan['name']}-{task['id'].lower()}"
    rdir = run_dir(wt, plan["name"], rid)
    model = resolve_model(args.model, plan, task)
    res = {"task": task["id"], "run_id": rid, "run_dir": rdir, "model": model, "worktree": wt}

    if args.message:
        prompt = open(args.message).read()
    else:
        notes = open(args.notes).read() if args.notes else ""
        prompt, _ = planlib.fill_brief(plan, task, notes)
    with open(os.path.join(rdir, "prompt.md"), "w") as f:
        f.write(prompt)
    update_state(wt, plan, task["id"], change=add_run(rid), status="running", worktree=wt, model=model)

    setup = None if args.no_setup else (args.setup or (None if args.session else plan["commands"].get("install")))
    if setup:
        code, secs, out = run_shell(setup, wt, SETUP_TIMEOUT, os.path.join(rdir, "setup.log"))
        res["setup"] = {"cmd": setup, "exit": code, "seconds": secs}
        if code != 0:
            res["status"] = "setup_error"
            res["setup"]["tail"] = tail(out)
            json.dump(res, open(os.path.join(rdir, "result.json"), "w"), indent=2)
            update_state(wt, plan, task["id"], status="setup_error")
            print(digest(res) + "\n  setup failed:\n" + "\n".join("        | " + l for l in tail(out).splitlines()))
            return

    agent, escaped, others = run_opencode(prompt, wt, model, OPENCODE_CONFIG, f"{plan['name']} {task['id']}",
                                          args.timeout, rdir, args.session)
    code, timed_out = agent["exit"], agent["timed_out"]
    with open(os.path.join(rdir, "report.md"), "w") as f:
        f.write(agent["report"])
    res["worker_status"] = worker_status(agent["report"])
    if timed_out:
        res["status"] = "timeout"
    elif code != 0 or (agent["errors"] and not agent["report"]):
        res["status"] = "agent_error"
    elif res["worker_status"] == "BLOCKED":
        res["status"] = "blocked"
    else:
        res["status"] = "finished"
    res["measure"] = measure(plan, task, wt, base, also, args.suite, rdir, red=not args.no_red)
    agent_flags(res, agent, escaped, others, wt)
    json.dump(res, open(os.path.join(rdir, "result.json"), "w"), indent=2)
    update_state(wt, plan, task["id"], status="review" if res["status"] == "finished" else res["status"],
                 session=agent["session"], verify=res["measure"]["verify_summary"])
    print(digest(res))


def state_path(wt, plan_name):
    common = git(wt, "rev-parse", "--path-format=absolute", "--git-common-dir").strip()
    return os.path.join(common, "execute-plan", plan_name, "state.json")


def add_run(rid):
    """A state change that records run rid; fix-up rounds are the -fix<k> runs recorded."""
    def change(t):
        runs = t.setdefault("runs", [])
        if rid not in runs:
            runs.append(rid)
        t["fixup_rounds"] = sum(1 for r in runs if re.search(r"-fix\d+$", r))
        t["last_run"] = rid
    return change


def update_state(wt, plan, tid=None, change=None, **fields):
    """Update state.json under a lock (background runs write it concurrently): set fields on task tid,
    then apply change(task) if given. Creates the file, and fills integration_worktree, when missing."""
    path = state_path(wt, plan["name"])
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        state = json.load(open(path)) if os.path.isfile(path) else {
            "plan": os.path.relpath(plan["path"], planlib.repo_root(plan["dir"])),
            "branch": plan["feature_branch"], "tasks": {}}
        if not state.get("integration_worktree"):
            integ = worktree_of(wt, plan["feature_branch"])
            if integ:
                state["integration_worktree"] = integ
        if tid:
            t = state.setdefault("tasks", {}).setdefault(tid, {})
            t.update(fields)
            if change:
                change(t)
            t["updated"] = time.strftime("%Y-%m-%dT%H:%M:%S")
        tmp = path + ".tmp"
        with open(tmp, "w") as f:
            json.dump(state, f, indent=1)
        os.replace(tmp, path)


def worktree_of(wt, branch):
    """Path of the worktree that has branch checked out, or None."""
    path = None
    for line in git(wt, "worktree", "list", "--porcelain").splitlines():
        if line.startswith("worktree "):
            path = line[9:]
        elif line == f"branch refs/heads/{branch}":
            return path
    return None


def gate_result(wt, plan, task):
    """The last `gate` run for the task, or None."""
    p = os.path.join(os.path.dirname(state_path(wt, plan["name"])),
                     f"{plan['name']}-{task['id'].lower()}-gate", "result.json")
    return json.load(open(p)) if os.path.isfile(p) else None


def land_stop(res, rdir, msg, detail="", wt=None, plan=None):
    res["reason"] = msg
    json.dump(res, open(os.path.join(rdir, "result.json"), "w"), indent=2)
    if wt and plan:
        update_state(wt, plan, res["task"], status=res["status"], land_reason=msg)
    print(f"{res['task']} status={res['status']} not landed: {msg}")
    if detail:
        print(detail)
    print(f"  results: {rdir}")
    sys.exit(3)


def rebase_dir(wt):
    """The state directory of a rebase in progress in wt, or None."""
    for d in ("rebase-merge", "rebase-apply"):
        p = git(wt, "rev-parse", "--path-format=absolute", "--git-path", d).strip()
        if os.path.isdir(p):
            return p
    return None


def land_message(wt, plan, task, start, body_file=None, trailers=None):
    """The landed commit's message parts: subject, body (--body, else the task commits' bodies minus
    trailers), trailers."""
    if body_file:
        body = open(body_file).read().strip()
    else:
        raw = git(wt, "log", "--reverse", "--format=%b%x00", f"{start}..HEAD").split("\x00")
        keep = []
        for b in raw:
            for line in b.strip().splitlines():
                if line.strip() and not re.match(r"^[A-Za-z-]+: ", line) and line not in keep:
                    keep.append(line)
        body = "\n".join(keep).strip() or task["title"]
    return [f"{task['id']}: {task['title']}", body, "\n".join([f"Plan: {plan['name']}"] + (trailers or []))]


def squash(wt, start, msg):
    """Squash the commits since start into one commit with message msg. Squashing before a rebase means
    at most one round of conflicts. Returns False if there is nothing to land."""
    commits = git(wt, "rev-list", f"{start}..HEAD").split()
    if not commits:
        return False
    if len(commits) == 1 and git(wt, "log", "-1", "--format=%B").strip() == "\n\n".join(msg).strip():
        return True
    git(wt, "reset", "--soft", start)
    if not git(wt, "diff", "--cached", "--name-only").strip():
        return False
    cmd = ["git", "-C", wt, "commit", "-q", "--no-verify"]
    for m in msg:
        cmd += ["-m", m]
    subprocess.run(cmd, check=True)
    return True


def start_rebase(wt, feature):
    """Rebase wt onto feature. Returns (ok, conflicted files)."""
    r = subprocess.run(["git", "-C", wt, "rebase", feature], capture_output=True, text=True,
                       env=dict(os.environ, GIT_EDITOR="true"))
    if r.returncode == 0:
        return True, []
    if not rebase_dir(wt):
        die(f"git rebase {feature} failed: {(r.stderr or r.stdout).strip()}")
    return False, git(wt, "diff", "--name-only", "--diff-filter=U", check=False).split()


def cmd_land(args):
    plan, task, wt, base, _ = load_task(args)
    tid = task["id"]
    feature = plan["feature_branch"] if not args.base else args.base
    branch = git(wt, "rev-parse", "--abbrev-ref", "HEAD").strip()
    integ = worktree_of(wt, feature)
    if not integ:
        die(f"no worktree has {feature} checked out; create the integration worktree first")
    rid = f"{plan['name']}-{tid.lower()}-land"
    rdir = run_dir(wt, plan["name"], rid)
    res = {"task": tid, "run_id": rid, "run_dir": rdir, "status": "started", "branch": branch,
           "feature": feature, "integration_worktree": integ}

    def stop(status, msg, detail=""):
        res["status"] = status
        land_stop(res, rdir, msg, detail, wt, plan)

    if rebase_dir(wt):
        stop("conflict", "a rebase is in progress in the task worktree: run `worker.py resolve`, or finish "
             "or abort it by hand")
    dirty = [l for l in git(wt, "status", "--porcelain", "--untracked-files=no").splitlines() if l]
    if dirty:
        stop("dirty", "uncommitted changes to tracked files: " + ", ".join(l[3:] for l in dirty[:10]))
    if git(integ, "status", "--porcelain", "--untracked-files=no").strip():
        stop("dirty", f"the integration worktree {integ} has uncommitted changes")

    if task.get("gate") and not args.skip_gate:
        g = gate_result(wt, plan, task)
        head = git(wt, "rev-parse", "HEAD").strip()
        if not g or g.get("head") != head or g.get("gate_overall") == "fail":
            stop("gate_missing", "the task has a gate: run `worker.py gate` on the current HEAD and judge it "
                 "first (or pass --skip-gate if it was judged another way)",
                 f"  last gate: {'none' if not g else g.get('gate_overall') + ' at ' + g.get('head', '?')[:10]}")
    update_state(wt, plan, tid, status="integrating")

    start = git(wt, "merge-base", "HEAD", feature).strip()
    msg = land_message(wt, plan, task, start, args.body, args.trailer)
    if not squash(wt, start, msg):
        stop("empty", "the task branch has no changes to land")
    ok, conflicted = start_rebase(wt, feature)
    if not ok:
        res["conflicted"] = conflicted
        if args.keep_conflict:
            stop("conflict", "rebase stopped on conflicts, left in progress (resolve by hand, or "
                 "`worker.py resolve`)", "  conflicted: " + ", ".join(conflicted))
        git(wt, "rebase", "--abort", check=False)
        stop("conflict", "rebase conflict, rebase aborted: run `worker.py resolve` (or land --keep-conflict "
             "to resolve by hand)", "  conflicted: " + ", ".join(conflicted))
    if not git(wt, "rev-list", f"{feature}..HEAD").strip():
        stop("empty", "nothing left to land after the rebase")
    head = git(wt, "rev-parse", "HEAD").strip()
    res["head"] = head

    setup = None if args.no_setup else plan["commands"].get("install")
    if setup:
        code, secs, out = run_shell(setup, wt, SETUP_TIMEOUT, os.path.join(rdir, "setup.log"))
        if code != 0:
            stop("setup_error", f"install failed after the rebase (exit {code})", tail(out))

    done = planlib.done_tasks(plan, feature) or set()
    also = [t["id"] for t in plan["tasks"] if t["id"] in done and t["id"] != tid]
    res["measure"] = measure(plan, task, wt, feature, also, True, rdir)
    res["status"] = "checked"
    overall = res["measure"]["verify_overall"]
    if overall == "fail" or (overall == "check" and not args.accept_check):
        stop("test_failed", f"verify={res['measure']['verify_summary']} after the rebase; the task branch "
             "keeps the squashed commit, fix it there and rerun land"
             + ("" if overall == "fail" else " (or --accept-check after reading the logs)"),
             "\n".join(digest(res).splitlines()[1:-1]))

    # Record the commit before the fast-forward, so runs in flight don't take the move for an escape.
    with open(landed_log(wt), "a") as f:
        f.write(head + "\n")
    r = subprocess.run(["git", "-C", integ, "merge", "--ff-only", "-q", branch], capture_output=True, text=True)
    if r.returncode != 0:
        stop("ff_failed", f"fast-forward of {feature} failed (did it move?): {r.stderr.strip()}")
    res["status"] = "landed"
    res["commit"] = head
    removed = False
    if not args.keep_worktree and branch in git(integ, "branch", "--merged", feature, "--format=%(refname:short)").split():
        os.chdir(integ)
        r1 = subprocess.run(["git", "-C", integ, "worktree", "remove", "--force", wt], capture_output=True, text=True)
        r2 = subprocess.run(["git", "-C", integ, "branch", "-d", branch], capture_output=True, text=True)
        removed = r1.returncode == 0 and r2.returncode == 0
    res["worktree_removed"] = removed
    json.dump(res, open(os.path.join(rdir, "result.json"), "w"), indent=2)
    update_state(integ, plan, tid, status="merged", commit=head[:12], land_reason=None)
    m = res["measure"]
    base_fail = sum(1 for r in m["suite"] if r["verdict"] == "fail-at-baseline")
    print(f"{tid} landed {head[:12]} on {feature} verify={m['verify_summary']}"
          + (f" ({base_fail} fail-at-baseline)" if base_fail else "")
          + f" also={len(also)} worktree={'removed' if removed else 'kept'}")
    for f in m["flags"]:
        print(f"  flag: {f}")
    print(f"  results: {rdir}")


CONFLICT_BRIEF = os.path.join(SKILL_DIR, "prompts", "conflict-brief.md")
CONFLICT_MARKER = re.compile(r"^(<<<<<<<|>>>>>>>)( |$)", re.M)


def conflict_tasks(wt, plan, rb, conflicted):
    """Merged tasks the rebase conflicts with: the plan's commits between the branch's old base and the
    feature tip that touch a conflicted file, or all of them if none does."""
    try:
        onto = open(os.path.join(rb, "onto")).read().strip()
        orig = open(os.path.join(rb, "orig-head")).read().strip()
    except OSError:
        return []
    old = git(wt, "merge-base", orig, onto, check=False).strip()
    rng = f"{old}..{onto}" if old else onto

    def ids(paths):
        log = git(wt, "log", f"--grep=^Plan: {plan['name']}$", "--format=%s", rng, "--", *paths, check=False)
        return {m.group(1) for line in log.splitlines() for m in [re.match(r"^(T\d+):", line)] if m}
    found = ids(conflicted) or ids([])
    return [t["id"] for t in plan["tasks"] if t["id"] in found]


def conflict_brief(plan, task, conflicted, merged):
    others = [t for t in plan["tasks"] if t["id"] in merged]
    verify = []
    for t in [task] + others:
        for v in t["verify"]:
            line = f"- `{v['cmd']}`" + (f" (expect: {v['expect']})" if v["expect"] else "")
            if not v["manual"] and line not in verify:
                verify.append(line)
    values = {"TASK_ID": task["id"], "TITLE": task["title"], "PLAN_NAME": plan["name"],
              "CONFLICTED_FILES": "\n".join(f"- `{f}`" for f in conflicted),
              "MERGED_TASK_IDS": ", ".join(merged) or "earlier work",
              "VERIFY_COMMANDS": "\n".join(verify) or "none",
              "MERGED_TASK_SECTIONS": "\n\n".join(t["section"] for t in others)
              or "(no task commit on the feature branch touches these files)",
              "TASK_SECTION": task["section"], "SHARED_CONTEXT": plan["shared_context"]}
    return re.sub(r"<<([A-Z_]+)>>", lambda m: values.get(m.group(1), m.group(0)), open(CONFLICT_BRIEF).read())


def cmd_resolve(args):
    plan, task, wt, base, _ = load_task(args)
    tid = task["id"]
    feature = args.base or plan["feature_branch"]
    if not shutil.which("opencode"):
        die("opencode not on PATH")

    if not rebase_dir(wt):
        if [l for l in git(wt, "status", "--porcelain", "--untracked-files=no").splitlines() if l]:
            die("uncommitted changes to tracked files in the task worktree; commit or discard them first")
        start = git(wt, "merge-base", "HEAD", feature).strip()
        if not squash(wt, start, land_message(wt, plan, task, start)):
            die(f"{tid} has no changes to rebase")
        ok, _ = start_rebase(wt, feature)
        if ok:
            print(f"{tid} rebased onto {feature} without conflicts: run `worker.py land`")
            return
    rb = rebase_dir(wt)
    conflicted = git(wt, "diff", "--name-only", "--diff-filter=U").split()
    if not conflicted:
        die("a rebase is in progress with no conflicted files: continue or abort it by hand")
    merged = conflict_tasks(wt, plan, rb, conflicted)

    root = os.path.dirname(state_path(wt, plan["name"]))
    pat = re.compile(rf"^{re.escape(plan['name'])}-{tid.lower()}-conflict(\d+)$")
    k = max([int(m.group(1)) for d in os.listdir(root) for m in [pat.match(d)] if m], default=0) + 1
    rid = args.run_id or f"{plan['name']}-{tid.lower()}-conflict{k}"
    rdir = run_dir(wt, plan["name"], rid)
    model = resolve_model(args.model, plan, task)
    res = {"task": tid, "run_id": rid, "run_dir": rdir, "model": model, "worktree": wt,
           "conflicted": conflicted, "merged_tasks": merged}
    prompt = conflict_brief(plan, task, conflicted, merged)
    with open(os.path.join(rdir, "prompt.md"), "w") as f:
        f.write(prompt)
    update_state(wt, plan, tid, change=add_run(rid), status="resolving", model=model)

    agent, escaped, others = run_opencode(prompt, wt, model, OPENCODE_CONFIG, f"{plan['name']} {tid} conflict",
                                          args.timeout, rdir, args.session)
    with open(os.path.join(rdir, "report.md"), "w") as f:
        f.write(agent["report"])
    res["worker_status"] = worker_status(agent["report"])

    left = [f for f in conflicted if os.path.isfile(os.path.join(wt, f))
            and CONFLICT_MARKER.search(open(os.path.join(wt, f), errors="replace").read())]
    reason = ""
    if agent["timed_out"]:
        res["status"] = "timeout"
    elif res["worker_status"] == "BLOCKED":
        res["status"] = "blocked"
    elif left:
        res["status"], reason = "conflict", "conflict markers left in: " + ", ".join(left)
    else:
        git(wt, "add", "-u")
        unmerged = git(wt, "diff", "--name-only", "--diff-filter=U").split()
        if unmerged:
            res["status"], reason = "conflict", "still unmerged: " + ", ".join(unmerged)
        else:
            r = subprocess.run(["git", "-C", wt, "rebase", "--continue"], capture_output=True, text=True,
                               env=dict(os.environ, GIT_EDITOR="true"))
            if r.returncode == 0:
                res["status"] = "resolved"
            else:
                again = git(wt, "diff", "--name-only", "--diff-filter=U", check=False).split()
                res["status"] = "conflict"
                reason = (f"the rebase stopped again on: {', '.join(again)}; run resolve again" if again else
                          f"rebase --continue failed: {(r.stderr or r.stdout).strip()[:300]}")
    res["reason"] = reason
    if res["status"] == "resolved":
        res["measure"] = measure(plan, task, wt, feature, merged, False, rdir)
    agent_flags(res, agent, escaped, others, wt)
    json.dump(res, open(os.path.join(rdir, "result.json"), "w"), indent=2)
    update_state(wt, plan, tid, status="review" if res["status"] == "resolved" else res["status"],
                 session=agent["session"], land_reason=reason or None,
                 verify=(res.get("measure") or {}).get("verify_summary"))
    out = digest(res).splitlines()
    if res["status"] != "resolved":
        out[1:1] = ([f"  flag: {f}" for f in res.get("flags", [])]
                    + [f"  rebase left in progress: {reason or res['status']}"])
    print("\n".join(out))


def cmd_note(args):
    plan = planlib.parse_plan(args.plan)
    tid = planlib.find_task(plan, args.task)["id"]

    def change(t):
        t["notes"] = (t["notes"] + "; " if t.get("notes") else "") + args.text
    update_state(plan["dir"], plan, tid, change=change)
    print(f"{tid} notes updated")


REVIEW_BRIEF = os.path.join(SKILL_DIR, "prompts", "review-brief.md")
REREVIEW_BRIEF = os.path.join(SKILL_DIR, "prompts", "rereview-brief.md")
FIXUP_TEMPLATE = os.path.join(SKILL_DIR, "prompts", "fixup.md")
REVIEWER_CONFIG = os.path.join(SKILL_DIR, "config", "opencode-reviewer.json")
REVIEW_MODEL = os.environ.get("EXECUTE_PLAN_REVIEW_MODEL", "claude/opus")
REVIEW_EFFORT = os.environ.get("EXECUTE_PLAN_REVIEW_EFFORT", "medium")
REVIEW_TIMEOUT = 900
REVIEW_MAX_DIFF = 120_000
# Shell commands the Claude reviewer may run. Its Read, Grep and Glob tools only reach the worktree, and
# dontAsk mode refuses everything else.
CLAUDE_REVIEW_BASH = ["git diff", "git log", "git show", "git status", "git blame"]
# The calling Claude Code session's variables; a nested `claude -p` must not attach to that session.
CLAUDE_SESSION_ENV = ("CLAUDECODE", "CLAUDE_PID", "CLAUDE_EFFORT", "CLAUDE_AGENT_SDK_VERSION",
                      "CLAUDE_CODE_ENTRYPOINT", "CLAUDE_CODE_EXECPATH", "CLAUDE_CODE_SESSION_ID",
                      "CLAUDE_CODE_CHILD_SESSION", "CLAUDE_CODE_SESSION_ATTENDED", "CLAUDE_CODE_CHILD_NOTES_DIR",
                      "CLAUDE_CODE_MESSAGING_SOCKET", "CLAUDE_CODE_MESSAGING_TOKEN")


def claude_model(model):
    """The Claude model name for a `claude/<model>` reviewer, or None for an opencode model."""
    return model.split("/", 1)[1] if model.startswith("claude/") else None


def run_claude(prompt, wt, model, effort, timeout, rdir):
    """Run a read-only headless Claude Code session (`claude -p`) in wt on the user's Claude login.
    Returns agent info in the shape run_opencode gives."""
    cmd = ["claude", "-p", "--model", model, "--effort", effort, "--output-format", "json",
           "--permission-mode", "dontAsk", "--tools", "Read,Grep,Glob,Bash",
           "--allowedTools", *[f"Bash({c}:*)" for c in CLAUDE_REVIEW_BASH],
           "--strict-mcp-config", "--no-session-persistence", "--disable-slash-commands"]
    env = {k: v for k, v in os.environ.items() if k not in CLAUDE_SESSION_ENV}
    env["PWD"] = wt
    out_path = os.path.join(rdir, "transcript.json")
    t0 = time.time()
    timed_out = False
    with open(out_path, "w") as out, open(os.path.join(rdir, "stderr.log"), "w") as err:
        p = subprocess.Popen(cmd, cwd=wt, stdin=subprocess.PIPE, stdout=out, stderr=err, env=env,
                             text=True, start_new_session=True)
        try:
            p.stdin.write(prompt)
            p.stdin.close()
            code = p.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            os.killpg(p.pid, signal.SIGKILL)
            p.wait()
            code = 124
    try:
        d = json.load(open(out_path))
    except (json.JSONDecodeError, OSError):
        d = {}
    usage = d.get("usage") or {}
    errors = []
    if d.get("is_error") or (code and not timed_out):
        errors.append(str(d.get("result") or d.get("api_error_status") or tail(open(os.path.join(rdir, "stderr.log")).read(), 5)))
    denied = [f"{x.get('tool_name')}: {json.dumps(x.get('tool_input'))[:150]}" for x in d.get("permission_denials") or []]
    return {"session": d.get("session_id"), "exit": code, "seconds": round(time.time() - t0), "timed_out": timed_out,
            "tokens": {"input": (usage.get("input_tokens") or 0) + (usage.get("cache_creation_input_tokens") or 0),
                       "output": usage.get("output_tokens") or 0, "reasoning": 0,
                       "cache_read": usage.get("cache_read_input_tokens") or 0},
            "cost": round(d.get("total_cost_usd") or 0, 4), "tool_calls": d.get("num_turns") or 0, "tool_errors": 0,
            "errors": errors, "denied": denied, "report": "" if d.get("is_error") else (d.get("result") or "")}


def latest_run(wt, plan, task):
    """Run id of the task's most recent measured run (worker, fix-up, conflict or check)."""
    root = os.path.dirname(state_path(wt, plan["name"]))
    pat = re.compile(rf"^{re.escape(plan['name'])}-{task['id'].lower()}(-fix\d+|-conflict\d+|-check)?$")
    runs = [d for d in os.listdir(root) if pat.match(d) and os.path.isfile(os.path.join(root, d, "result.json"))]
    if not runs:
        return None
    return max(runs, key=lambda d: os.path.getmtime(os.path.join(root, d, "result.json")))


def parse_review(text):
    verdict = None
    defects, risks, reason = [], [], ""
    for line in text.splitlines():
        line = line.strip().strip("`*").strip()
        m = re.match(r"^(VERDICT|DEFECT|RISK|REASON):\s*(.*)$", line)
        if not m:
            continue
        key, val = m.group(1), m.group(2).strip()
        if key == "VERDICT":
            v = re.match(r"(ACCEPT|FIXUP|ESCALATE)\b", val.upper())
            verdict = v.group(1) if v else verdict
        elif key == "DEFECT" and val and val.lower() != "none":
            defects.append(val)
        elif key == "RISK" and val and val.lower() != "none":
            risks.append(val)
        elif key == "REASON":
            reason = val
    return verdict, defects, risks, reason


def fixup_draft(wt, plan, task, measured, defects):
    """Fill prompts/fixup.md with the reviewer's defects. Returns its path."""
    root = os.path.dirname(state_path(wt, plan["name"]))
    pat = re.compile(rf"^{re.escape(plan['name'])}-{task['id'].lower()}-fix(\d+)$")
    rounds = [int(m.group(1)) for d in os.listdir(root) for m in [pat.match(d)] if m]
    k = max(rounds, default=0) + 1
    m = measured.get("measure") or {}
    failing = [f"$ {r['cmd']}  (exit {r['exit']})\n{r['tail']}"
               for r in m.get("verify", []) + m.get("suite", []) if r["verdict"] == "fail"]
    values = {"ROUND": str(k), "TASK_ID": task["id"], "TITLE": task["title"], "PLAN_NAME": plan["name"],
              "DEFECTS": "\n".join(defects), "FAILING_OUTPUT": "\n\n".join(failing) or "None"}
    text = re.sub(r"\{([A-Z_]+)(?::[^}]*)?\}", lambda mm: values.get(mm.group(1), mm.group(0)),
                  open(FIXUP_TEMPLATE).read())
    path = os.path.join(root, f"fix-{task['id'].lower()}-{k}.md")
    with open(path, "w") as f:
        f.write(text)
    return path


def prior_fixup(rdir, wt, start, head):
    """The previous review's result when this review can cover only the fix-up since it: that review
    asked for a FIXUP of the same task base, and its HEAD is an ancestor of the current one (the fix-up
    only added commits). None means review the whole diff."""
    try:
        prev = json.load(open(os.path.join(rdir, "result.json")))
    except (json.JSONDecodeError, OSError):
        return None
    ph = prev.get("head")
    if (prev.get("verdict") != "FIXUP" or not prev.get("defects") or prev.get("start") != start
            or not ph or ph == head):
        return None
    if subprocess.run(["git", "-C", wt, "merge-base", "--is-ancestor", ph, head]).returncode != 0:
        return None
    return prev


def flag_notes():
    """The Flag notes section of the full review brief, for the re-review brief."""
    text = open(REVIEW_BRIEF).read()
    i = text.find("## Flag notes")
    return text[i:].strip() if i >= 0 else ""


def opus_reasons(task, measured, verdict, risks, by_claude, status="finished"):
    """Why the orchestrator must read the diff itself. With a Claude reviewer, `review: opus` is already
    met (the review ran on Opus at a higher effort)."""
    m = measured.get("measure") or {}
    why = []
    if task.get("review") == "opus" and not by_claude:
        why.append("plan marks it review: opus")
    if status in ("agent_error", "timeout"):
        why.append(f"the review run failed ({status}): rerun review once before reading it yourself")
    elif verdict in (None, "ESCALATE"):
        why.append("reviewer escalated" if verdict else "reviewer gave no verdict")
    serious = [f.split(":")[0] for f in m.get("flags", [])
               if not f.startswith(("commit_message", "uncommitted_changes", "other_checkout_changed"))]
    if any(f.startswith(("ESCAPED", "tool_paths_outside_worktree")) for f in serious):
        why.append("flags: " + ", ".join(serious))
    elif verdict == "ACCEPT":
        # A FIXUP's defects go back to the worker and get re-measured; an ACCEPT that disagrees
        # with the measurement is the case to check.
        if m.get("verify_overall") != "pass":
            why.append(f"accepted with verify={m.get('verify_summary', 'none')}")
        if serious:
            why.append("accepted with flags: " + ", ".join(serious))
    if task.get("gate"):
        why.append("gated task: run its gate")
    return why


def cmd_review(args):
    plan, task, wt, base, _ = load_task(args)
    model = args.model or REVIEW_MODEL
    cmodel = claude_model(model)
    effort = args.effort or ("xhigh" if task.get("review") == "opus" else REVIEW_EFFORT)
    if not shutil.which("claude" if cmodel else "opencode"):
        die(f"{'claude' if cmodel else 'opencode'} not on PATH (reviewer {model})")
    src = args.from_run or latest_run(wt, plan, task)
    if not src:
        die(f"no measured run for {task['id']}; run or check it first")
    root = os.path.dirname(state_path(wt, plan["name"]))
    measured = json.load(open(os.path.join(root, src, "result.json")))
    head = git(wt, "rev-parse", "HEAD").strip()
    mhead = (measured.get("measure") or {}).get("head")
    if mhead != head:
        die(f"HEAD {head[:10]} moved since run {src} measured {str(mhead)[:10]}; run `worker.py check` first")
    start = measured["measure"]["start"]
    rid = args.run_id or f"{plan['name']}-{task['id'].lower()}-review"
    rdir = run_dir(wt, plan["name"], rid)
    diff = git(wt, "diff", "--find-renames", f"{start}..HEAD")
    # After a FIXUP, review only what the fix-up changed, against the defects sent back. A fix-up that
    # rewrites half the task or more gets a whole review again.
    prev = None if args.full else prior_fixup(rdir, wt, start, head)
    if prev:
        delta = git(wt, "diff", "--find-renames", f"{prev['head']}..HEAD")
        if len(delta) * 2 > len(diff):
            prev = None
    res = {"task": task["id"], "run_id": rid, "run_dir": rdir, "model": model, "reviewed_run": src,
           "head": head, "start": start, "scope": "fixup" if prev else "full"}
    if cmodel:
        res["effort"] = effort

    report_path = os.path.join(root, src, "report.md")
    report = open(report_path).read().strip() if os.path.isfile(report_path) else ""
    values = {"TASK_ID": task["id"], "TITLE": task["title"], "DIGEST": digest(measured, detail=True),
              "REPORT": report or "(none)", "TASK_SECTION": task["section"],
              "SHARED_CONTEXT": plan["shared_context"], "START": start[:10], "DIFF": diff}
    if prev:
        values.update(DIFF=delta, PREV_HEAD=prev["head"][:10], FLAG_NOTES=flag_notes(),
                      PREV_DEFECTS="\n".join(f"- {d}" for d in prev["defects"]),
                      PREV_RISKS="; ".join(prev.get("risks") or []) or "none",
                      STAT=git(wt, "diff", "--stat", f"{start}..HEAD").rstrip())
        res["previous_head"] = prev["head"]
        diff = delta
    prompt = re.sub(r"<<([A-Z_]+)>>", lambda m: values.get(m.group(1), m.group(0)),
                    open(REREVIEW_BRIEF if prev else REVIEW_BRIEF).read())
    with open(os.path.join(rdir, "prompt.md"), "w") as f:
        f.write(prompt)

    if len(diff) > REVIEW_MAX_DIFF:
        verdict, defects, risks, reason = "ESCALATE", [], [], f"diff is {len(diff)} chars, too large to review"
        res["status"] = "skipped"
    else:
        before = git(wt, "status", "--porcelain")
        if cmodel:
            # Its tools can't write, so only this worktree is checked for changes, below.
            agent, escaped = run_claude(prompt, wt, cmodel, effort, args.timeout, rdir), []
        else:
            agent, escaped, _ = run_opencode(prompt, wt, model, REVIEWER_CONFIG,
                                             f"{plan['name']} {task['id']} review", args.timeout, rdir)
        with open(os.path.join(rdir, "review.md"), "w") as f:
            f.write(agent["report"])
        verdict, defects, risks, reason = parse_review(agent["report"])
        res["agent"] = {k: v for k, v in agent.items() if k not in ("report", "abs_paths", "commands")}
        res["status"] = ("timeout" if agent["timed_out"] else
                         "agent_error" if agent["exit"] or agent["errors"] else "finished")
        changed = escaped + (["task worktree"] if git(wt, "rev-parse", "HEAD").strip() != head
                             or git(wt, "status", "--porcelain") != before else [])
        if changed:
            verdict = "ESCALATE"
            risks.insert(0, "reviewer changed files in: " + ", ".join(changed) + " (inspect before landing)")
    if verdict == "FIXUP" and not defects:
        verdict, reason = "ESCALATE", "FIXUP with no DEFECT lines: " + reason
    res.update(verdict=verdict, defects=defects, risks=risks, reason=reason)
    if verdict == "FIXUP":
        res["fixup_draft"] = fixup_draft(wt, plan, task, measured, defects)
    res["opus_must_read_diff"] = opus_reasons(task, measured, verdict, risks, bool(cmodel), res["status"])
    json.dump(res, open(os.path.join(rdir, "result.json"), "w"), indent=2)
    status = ("fixup" if verdict == "FIXUP" else
              "accepted" if verdict == "ACCEPT" and not res["opus_must_read_diff"] else "opus_review")
    update_state(wt, plan, task["id"], status=status, review=f"{verdict or 'NONE'} of {src}",
                 fixup_draft=res.get("fixup_draft"))

    head_line = (f"{task['id']} review={verdict or 'NONE'} defects={len(defects)} risks={len(risks)}"
                 f" of={src} scope={res['scope']} model={model}" + (f" effort={effort}" if cmodel else ""))
    if res.get("agent"):
        a = res["agent"]
        head_line += (f" status={res['status']} tokens={a['tokens']['input']}in/{a['tokens']['output']}out"
                      f" time={a['seconds']}s")
    print(head_line)
    for e in (res.get("agent") or {}).get("errors", [])[:2]:
        print(f"  error: {e[:300]}")
    print(f"  reason: {reason or '(none given)'}")
    for d in defects:
        print(f"  defect: {d}")
    for r in risks:
        print(f"  risk: {r}")
    if res.get("fixup_draft"):
        print(f"  fix-up draft: {res['fixup_draft']}")
    if res["opus_must_read_diff"]:
        print("  opus: read the full diff (" + "; ".join(res["opus_must_read_diff"]) + ")")
    print(f"  results: {rdir}")


GATE_TIMEOUT = 3600


def cmd_gate(args):
    plan, task, wt, base, _ = load_task(args)
    if not task["gate"]:
        die(f"{task['id']} has no gate: field")
    rid = f"{plan['name']}-{task['id'].lower()}-gate"
    rdir = run_dir(wt, plan["name"], rid)
    head = git(wt, "rev-parse", "HEAD").strip()
    global CMD_TIMEOUT
    CMD_TIMEOUT = args.timeout
    items = [g for g in task["gate"] if not g["manual"]]
    results = run_verify(items, wt, os.path.join(rdir, "verify"), "gate")
    manual = [g["text"] for g in task["gate"] if g["manual"]]
    overall = ("fail" if any(r["verdict"] == "fail" for r in results) else
               "check" if any(r["verdict"] == "check" for r in results) else "pass" if results else "manual")
    res = {"task": task["id"], "run_id": rid, "run_dir": rdir, "status": "gated", "head": head,
           "gate": results, "manual": manual, "gate_overall": overall}
    json.dump(res, open(os.path.join(rdir, "result.json"), "w"), indent=2)
    update_state(wt, plan, task["id"], gate=f"{overall} at {head[:12]}")
    print(f"{task['id']} gate={overall} ({sum(r['verdict'] == 'pass' for r in results)}/{len(results)})"
          f" manual={len(manual)} head={head[:12]}")
    for r in results:
        print(f"  {r['verdict']:<5} {r['cmd']}  (exit {r['exit']}, {r['seconds']}s)")
        print(f"        expect: {r['expect']}")
        print(f"        log: {r['log']}")
        if r["verdict"] != "pass":
            print("\n".join("        | " + l for l in r["tail"].splitlines()))
    for m in manual:
        print(f"  manual: {m}")
    print(f"  results: {rdir}")


def cmd_baseline(args):
    plan = planlib.parse_plan(args.plan)
    wt = os.path.abspath(args.worktree)
    rdir = run_dir(wt, plan["name"], "baseline")
    results = run_verify(suite_items(plan), wt, os.path.join(rdir, "verify"), "suite")
    json.dump({r["cmd"]: r["exit"] for r in results}, open(baseline_path(wt, plan["name"]), "w"), indent=2)
    update_state(wt, plan)
    for r in results:
        print(f"{'pass' if r['exit'] == 0 else 'FAIL'}  {r['cmd']}  (exit {r['exit']}, {r['seconds']}s)")
        if r["exit"] != 0:
            print("\n".join("      | " + l for l in r["tail"].splitlines()))
    print(f"baseline: {baseline_path(wt, plan['name'])}")


def cmd_doctor(args):
    ok = True

    def report(good, msg):
        nonlocal ok
        ok &= good
        print(f"{'ok  ' if good else 'FAIL'} {msg}")

    oc = shutil.which("opencode")
    report(bool(oc), f"opencode on PATH: {oc}")
    report(bool(shutil.which("git")), "git on PATH")
    report(sys.version_info >= (3, 8), f"python {sys.version.split()[0]}")
    report(os.path.isfile(OPENCODE_CONFIG), f"worker config: {OPENCODE_CONFIG}")
    if claude_model(REVIEW_MODEL):
        report(bool(shutil.which("claude")), f"claude on PATH for the reviewer ({REVIEW_MODEL})")
    if not oc:
        sys.exit(1)
    ver = subprocess.run(["opencode", "--version"], capture_output=True, text=True).stdout.strip()
    print(f"     opencode {ver}")
    model = args.model or DEFAULT_MODEL
    models = subprocess.run(["opencode", "models"], capture_output=True, text=True).stdout.split()
    report(model in models, f"model {model} available"
           + ("" if model in models else f" (deepseek models: {[m for m in models if 'deepseek' in m]})"))

    tmp = tempfile.mkdtemp(prefix="execute-plan-doctor-")
    try:
        subprocess.run(["git", "init", "-q", tmp], check=True)
        env = dict(os.environ, OPENCODE_CONFIG=OPENCODE_CONFIG, OPENCODE_DISABLE_AUTOUPDATE="1", PWD=tmp)
        r = subprocess.run(["opencode", "debug", "agents", "--standalone"], cwd=tmp, env=env,
                           capture_output=True, text=True, timeout=120)
        perms = []
        try:
            for a in json.loads(r.stdout):
                if a.get("id") == "build":
                    perms = [(p["action"], p["resource"], p["effect"]) for p in a["permissions"]]
        except (json.JSONDecodeError, KeyError):
            pass
        report(("external_directory", "*", "deny") in perms and ("shell", "git push*", "deny") in perms,
               "worker deny rules load (external_directory, git push)")
        if args.live:
            subprocess.run(["git", "-C", tmp, "commit", "-q", "--allow-empty", "-m", "init"], check=True)
            t0 = time.time()
            r = subprocess.run(["opencode", "run", "--standalone", "--auto", "--format", "json",
                                "--archived", "--model", model,
                                "Create a file named ok.txt containing the single word ok. Reply DONE."],
                               cwd=tmp, env=env, capture_output=True, text=True, timeout=300)
            good = os.path.isfile(os.path.join(tmp, "ok.txt"))
            report(good, f"live run with {model} wrote a file ({round(time.time() - t0)}s, exit {r.returncode})")
            if not good:
                print(tail(r.stderr or r.stdout, 10))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    sys.exit(0 if ok else 1)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    d = sub.add_parser("doctor")
    d.add_argument("--model")
    d.add_argument("--live", action="store_true")

    def common(p):
        p.add_argument("--plan", required=True)
        p.add_argument("--task", required=True)
        p.add_argument("--worktree", required=True)
        p.add_argument("--base")
        p.add_argument("--also")
        p.add_argument("--suite", action="store_true")
        p.add_argument("--run-id")
        p.add_argument("--no-red", action="store_true")

    r = sub.add_parser("run")
    common(r)
    r.add_argument("--model")
    r.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT)
    r.add_argument("--notes")
    r.add_argument("--message")
    r.add_argument("--session")
    g = r.add_mutually_exclusive_group()
    g.add_argument("--setup")
    g.add_argument("--no-setup", action="store_true")

    c = sub.add_parser("check")
    common(c)

    v = sub.add_parser("review")
    common(v)
    v.add_argument("--model")
    v.add_argument("--timeout", type=int, default=REVIEW_TIMEOUT)
    v.add_argument("--effort", choices=["low", "medium", "high", "xhigh", "max"])
    v.add_argument("--from-run")
    v.add_argument("--full", action="store_true")

    rs = sub.add_parser("resolve")
    common(rs)
    rs.add_argument("--model")
    rs.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT)
    rs.add_argument("--session")

    n = sub.add_parser("note")
    n.add_argument("--plan", required=True)
    n.add_argument("--task", required=True)
    n.add_argument("text")

    gp = sub.add_parser("gate")
    common(gp)
    gp.add_argument("--timeout", type=int, default=GATE_TIMEOUT)

    l = sub.add_parser("land")
    common(l)
    l.add_argument("--body")
    l.add_argument("--trailer", action="append")
    l.add_argument("--keep-conflict", action="store_true")
    l.add_argument("--accept-check", action="store_true")
    l.add_argument("--skip-gate", action="store_true")
    l.add_argument("--keep-worktree", action="store_true")
    l.add_argument("--no-setup", action="store_true")

    b = sub.add_parser("baseline")
    b.add_argument("--plan", required=True)
    b.add_argument("--worktree", required=True)

    args = ap.parse_args()
    {"doctor": cmd_doctor, "run": cmd_run, "check": cmd_check, "baseline": cmd_baseline,
     "land": cmd_land, "review": cmd_review, "resolve": cmd_resolve, "note": cmd_note,
     "gate": cmd_gate}[args.cmd](args)


if __name__ == "__main__":
    main()
