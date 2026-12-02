#!/usr/bin/env python3
"""Read a build-plan plan.md: task fields as JSON, worker briefs, and run status.

Usage:
  plan.py info   <plan.md> [T<n>]                       JSON for the plan, or for one task
  plan.py brief  <plan.md> T<n> [--notes FILE] [--out FILE]
                                                        Fill the worker brief for one task
  plan.py status <plan.md> [--branch REF]               Done / ready / waiting tasks, from git
  plan.py resume <plan.md> [--branch REF]               Short handoff for a fresh orchestrator session:
                                                        status, in-flight tasks with their last run and
                                                        review, ready tasks, Gotchas, notes, handoff.md

Exit codes: 0 ok, 1 plan or task problem, 2 bad usage.
"""
import json
import os
import re
import subprocess
import sys

SKILL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FALLBACK_BRIEF = os.path.join(SKILL_DIR, "prompts", "worker-brief.md")
BRIEF_WARN_BYTES = 80_000

SHARED_COMMANDS = {
    "install": r"Install",
    "build": r"Build",
    "typecheck": r"Typecheck",
    "lint": r"Lint",
    "test_suite": r"Test, whole suite",
    "test_one": r"Test, one file",
}


def die(msg, code=1):
    print(f"plan.py: {msg}", file=sys.stderr)
    sys.exit(code)


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def sections(text, level):
    """Split markdown into {heading: body} at one heading level, keeping order."""
    marker = "#" * level + " "
    out, cur, buf = [], None, []
    for line in text.splitlines():
        if line.startswith(marker) and not line.startswith(marker + "#"):
            if cur is not None:
                out.append((cur, "\n".join(buf)))
            cur, buf = line[len(marker):].strip(), []
        elif cur is not None:
            buf.append(line)
    if cur is not None:
        out.append((cur, "\n".join(buf)))
    return out


def backticked(s):
    return re.findall(r"`([^`]+)`", s)


def parse_fields(body):
    """Top-level '- field: value' bullets, with indented continuation lines."""
    fields, cur = {}, None
    for line in body.splitlines():
        m = re.match(r"^- ([a-z_]+):(.*)$", line)
        if m:
            cur = m.group(1)
            fields[cur] = [m.group(2).strip()] if m.group(2).strip() else []
        elif cur and (line.startswith((" ", "\t")) or not line.strip()):
            fields[cur].append(line)
        elif line.strip():
            cur = None
    return {k: "\n".join(v).strip("\n") for k, v in fields.items()}


ORCHESTRATOR_FIELDS = ("gate", "review", "model")


def strip_fields(body, names):
    """body without the named top-level '- field:' bullets and their continuation lines."""
    out, skipping = [], False
    for line in body.splitlines():
        m = re.match(r"^- ([a-z_]+):", line)
        if m:
            skipping = m.group(1) in names
        elif line.strip() and not line.startswith((" ", "\t")):
            skipping = False
        if not skipping:
            out.append(line)
    return "\n".join(out)


def parse_files(value):
    files = []
    for part in re.split(r",\s*(?=`)", value):
        names = backticked(part)
        if names:
            files.append({"path": names[0], "new": "(new)" in part})
    return files


def parse_verify(value):
    steps = []
    for line in value.splitlines():
        m = re.match(r"^\s*(?:\d+\.|-)\s+(.*)$", line)
        if not m:
            if steps and line.strip():
                steps[-1]["expect"] += " " + line.strip()
            continue
        item = m.group(1)
        manual = item.lower().startswith("manual")
        if manual and re.match(r"^manual:\s*none\.?\s*$", item, re.I):
            continue
        cmd = None
        if not manual:
            m2 = re.match(r"^`([^`]+)`", item)
            cmd = m2.group(1) if m2 else None
            if cmd is None:
                manual = True
        expect = item.split("expect:", 1)[1].strip() if "expect:" in item else ""
        steps.append({"cmd": cmd, "expect": expect, "manual": manual, "text": item})
    return steps


def parse_test_names(value):
    if value.strip().lower().startswith("none"):
        return []
    names = []
    for line in value.splitlines():
        m = re.match(r'^\s*-\s+"([^"]+)"', line) or re.match(r"^\s*-\s+`([^`]+)`", line)
        if m:
            names.append(m.group(1))
    return names


def parse_plan(path):
    text = read(path)
    plan = {"path": os.path.abspath(path), "dir": os.path.dirname(os.path.abspath(path))}
    for key, label in (("name", "Plan"), ("base", "Base branch"),
                       ("feature_branch", "Feature branch"), ("worker_model", "Worker model")):
        m = re.search(rf"^- {label}: `([^`]+)`", text, re.M)
        plan[key] = m.group(1) if m else None
    if not plan["name"]:
        plan["name"] = os.path.basename(plan["dir"])
    if not plan["feature_branch"]:
        plan["feature_branch"] = f"feature/{plan['name']}"

    top = dict(sections(text, 2))
    shared = top.get("Shared context")
    if shared is None:
        die(f"{path}: no '## Shared context' section")
    plan["shared_context"] = shared.strip("\n")
    cmds = {}
    for key, label in SHARED_COMMANDS.items():
        m = re.search(rf"^- {label}: (.*)$", shared, re.M)
        if m:
            ticks = backticked(m.group(1))
            if ticks and ticks[0].strip().lower() != "none":
                cmds[key] = ticks[0]
    plan["commands"] = cmds
    plan["e2e"] = top.get("End-to-end verification", "").strip("\n")

    tasks_body = top.get("Tasks")
    if tasks_body is None:
        die(f"{path}: no '## Tasks' section")
    tasks = []
    for heading, body in sections(tasks_body, 3):
        m = re.match(r"^(T\d+):\s*(.+)$", heading)
        if not m:
            continue
        f = parse_fields(body)
        # gate, review and model are for the orchestrator; the worker's brief leaves them out.
        brief_body = strip_fields(body, ORCHESTRATOR_FIELDS)
        deps = re.findall(r"T\d+", f.get("depends_on", ""))
        tasks.append({
            "id": m.group(1),
            "title": m.group(2).strip(),
            "depends_on": deps,
            "executor": f.get("executor", "worker").strip() or "worker",
            "files": parse_files(f.get("files", "")),
            "read_first": backticked(f.get("read_first", "")),
            "verify": parse_verify(f.get("verify", "")),
            "test_names": parse_test_names(f.get("test_cases", "")),
            "gate": parse_verify(f.get("gate", "")),
            "review": f.get("review", "").strip() or None,
            "model": f.get("model", "").strip().strip("`") or None,
            "section": f"### {heading}\n{brief_body.strip(chr(10))}",
            "full_section": f"### {heading}\n{body.strip(chr(10))}",
        })
    if not tasks:
        die(f"{path}: no '### T<n>: <title>' tasks under '## Tasks'")
    plan["tasks"] = tasks
    return plan


def find_task(plan, tid):
    for t in plan["tasks"]:
        if t["id"] == tid:
            return t
    die(f"no task {tid} in {plan['path']}")


def repo_root(start):
    try:
        return subprocess.check_output(["git", "-C", start, "rev-parse", "--show-toplevel"],
                                       text=True, stderr=subprocess.DEVNULL).strip()
    except subprocess.CalledProcessError:
        return start


def heading_slug(h):
    s = h.strip().lower()
    s = re.sub(r"[^\w\- ]", "", s)
    return s.replace(" ", "-")


def extract_anchor(text, anchor):
    """Return the section whose heading slug matches anchor, down to the next heading of
    the same or higher level."""
    lines = text.splitlines()
    for i, line in enumerate(lines):
        m = re.match(r"^(#{1,6})\s+(.*)$", line)
        if m and heading_slug(m.group(2)) == anchor.lower():
            level = len(m.group(1))
            out = [line]
            for nxt in lines[i + 1:]:
                m2 = re.match(r"^(#{1,6})\s", nxt)
                if m2 and len(m2.group(1)) <= level:
                    break
                out.append(nxt)
            return "\n".join(out).strip("\n")
    return None


def read_first_material(plan, task):
    root = repo_root(plan["dir"])
    parts, missing = [], []
    for ref in task["read_first"]:
        rel, _, anchor = ref.partition("#")
        path = rel if os.path.isabs(rel) else os.path.join(root, rel)
        if not os.path.isfile(path):
            alt = os.path.join(plan["dir"], rel)
            path = alt if os.path.isfile(alt) else None
        if path is None:
            missing.append(ref)
            continue
        content = read(path)
        if anchor:
            sec = extract_anchor(content, anchor)
            if sec is None:
                missing.append(ref)
                continue
            content = sec
        parts.append(f"### `{ref}`\n\n{content.strip()}\n")
    return parts, missing


def brief_template(plan):
    exe = os.path.join(plan["dir"], "execution.md")
    if os.path.isfile(exe):
        m = re.search(r"^## 6\. Worker brief.*?^````markdown\n(.*?)^````\s*$", read(exe), re.S | re.M)
        if m:
            return m.group(1), exe
    return read(FALLBACK_BRIEF), FALLBACK_BRIEF


def fill_brief(plan, task, notes):
    template, source = brief_template(plan)
    files = [f["path"] for f in task["files"]]
    section = task["section"]
    if notes:
        section += ("\n\n#### Changes from upstream tasks during this run\n\n"
                    "These override anything above that disagrees.\n\n" + notes.strip())
    values = {
        "TASK_ID": task["id"],
        "TITLE": task["title"],
        "FILES": ", ".join(f"`{p}`" for p in files),
        "FILES_SPACE_SEPARATED": " ".join(files),
        "SHARED_CONTEXT": plan["shared_context"],
        "TASK_SECTION": section,
        "PLAN_NAME": plan["name"],
    }

    def sub(m):
        key = m.group(1)
        return values.get(key, m.group(0))

    out = re.sub(r"<<([A-Z_]+)(?::[^>]*)?>>", sub, template)
    out = out.replace("{plan-name}", plan["name"])
    left = sorted(set(re.findall(r"<<[A-Z_]+[^>]*>>", out)))
    if left:
        die(f"unfilled placeholders in brief from {source}: {', '.join(left)}")

    material, missing = read_first_material(plan, task)
    if missing:
        die(f"{task['id']}: read_first not found: {', '.join(missing)}")
    if material:
        out = out.rstrip() + ("\n\n---\n\n## Reference material (the task's read_first, inlined)\n\n"
                              + "\n".join(material))
    return out, source


def done_tasks(plan, branch):
    try:
        log = subprocess.check_output(
            ["git", "-C", plan["dir"], "log", branch, f"--grep=^Plan: {plan['name']}$", "--format=%s"],
            text=True, stderr=subprocess.DEVNULL)
    except subprocess.CalledProcessError:
        return None
    done = set()
    for line in log.splitlines():
        m = re.match(r"^(T\d+):", line)
        if m:
            done.add(m.group(1))
    return done


def state_dir(plan):
    try:
        common = subprocess.check_output(["git", "-C", plan["dir"], "rev-parse", "--path-format=absolute",
                                          "--git-common-dir"], text=True, stderr=subprocess.DEVNULL).strip()
    except subprocess.CalledProcessError:
        return None
    return os.path.join(common, "execute-plan", plan["name"])


def gotchas(shared):
    out, on = [], False
    for line in shared.splitlines():
        if re.match(r"^- Gotchas:", line):
            on = True
        elif on and re.match(r"^- ", line):
            break
        elif on and line.strip():
            out.append(line)
    return out


def last_result(sdir, plan, tid, kinds):
    pat = re.compile(rf"^{re.escape(plan['name'])}-{tid.lower()}{kinds}$")
    best = None
    for d in os.listdir(sdir) if os.path.isdir(sdir) else []:
        p = os.path.join(sdir, d, "result.json")
        if pat.match(d) and os.path.isfile(p) and (best is None or os.path.getmtime(p) > os.path.getmtime(best)):
            best = p
    if not best:
        return None
    try:
        with open(best) as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return None


def task_worktrees(plan):
    try:
        out = subprocess.check_output(["git", "-C", plan["dir"], "worktree", "list", "--porcelain"], text=True)
    except subprocess.CalledProcessError:
        return {}
    found, path = {}, None
    for line in out.splitlines():
        if line.startswith("worktree "):
            path = line[9:]
        elif line == f"branch refs/heads/{plan['feature_branch']}":
            found["integration"] = path
        elif line.startswith("branch ") and path:
            m = re.search(r"-t0*(\d+)$", line[7:], re.I)
            if m:
                found[int(m.group(1))] = path
    return found


def resume(plan, branch):
    done = done_tasks(plan, branch) or set()
    sdir = state_dir(plan) or ""
    state = {}
    if sdir and os.path.isfile(os.path.join(sdir, "state.json")):
        with open(os.path.join(sdir, "state.json")) as f:
            state = json.load(f)
    st = state.get("tasks", {})
    wts = task_worktrees(plan)
    lines = [f"plan {plan['name']}, branch {branch}, integration worktree "
             f"{state.get('integration_worktree') or wts.get('integration', '?')}: {len(done)}/{len(plan['tasks'])} merged"]
    g = gotchas(plan["shared_context"])
    if g:
        lines += ["Gotchas:"] + g
    inflight, ready, waiting = [], [], []
    for t in plan["tasks"]:
        tid = t["id"]
        if tid in done:
            continue
        s = st.get(tid, {})
        wt = wts.get(int(tid[1:]))
        run = last_result(sdir, plan, tid, r"(-fix\d+|-conflict\d+|-check)?")
        if wt or run or s.get("status") not in (None, "pending"):
            row = [f"  {tid} {s.get('status', '?')}: {t['title']}"]
            row.append(f"    worktree={wt or 'none'} session={s.get('session')} rounds={s.get('fixup_rounds', 0)}"
                       f" model={s.get('model', t.get('model') or 'default')}")
            if run:
                m = run.get("measure") or {}
                row.append(f"    last run {run['run_id']}: status={run.get('status')} verify={m.get('verify_summary')}"
                           f" flags={len(m.get('flags', []))} head={str(m.get('head'))[:10]}")
            rev = last_result(sdir, plan, tid, "-review")
            if rev and (not run or rev.get("head") == (run.get("measure") or {}).get("head")):
                row.append(f"    review: {rev.get('verdict')} defects={len(rev.get('defects', []))}"
                           + (f" opus: {'; '.join(rev['opus_must_read_diff'])}" if rev.get("opus_must_read_diff") else ""))
            for kind in ("land", "gate"):
                r = last_result(sdir, plan, tid, f"-{kind}")
                if r and kind == "land" and r.get("status") != "landed":
                    row.append(f"    land: {r.get('status')}: {r.get('reason', '')}")
                if r and kind == "gate":
                    row.append(f"    gate: {r.get('gate_overall')} at {str(r.get('head'))[:10]}")
            if s.get("notes"):
                row.append(f"    notes: {s['notes']}")
            inflight += row
        elif all(d in done for d in t["depends_on"]):
            tags = "".join([" gate" if t["gate"] else "", " review:opus" if t["review"] == "opus" else ""])
            ready.append(f"  {tid} {t['executor']}{tags}: {t['title']}")
        else:
            waiting.append(f"  {tid} on {','.join(d for d in t['depends_on'] if d not in done)}: {t['title']}")
    lines += ["In flight:"] + (inflight or ["  none"])
    lines += ["Ready to launch:"] + (ready or ["  none"])
    if waiting:
        lines += [f"Waiting: {len(waiting)}"] + waiting
    pending = {t["id"].lower() for t in plan["tasks"] if t["id"] not in done}
    notes = sorted(f for f in (os.listdir(sdir) if os.path.isdir(sdir) else [])
                   for m in [re.match(r"^(?:notes|fix)-(t\d+)", f)] if m and m.group(1) in pending)
    if notes:
        lines.append(f"Notes and fix-up files in {sdir}: " + ", ".join(notes))
    hp = os.path.join(sdir, "handoff.md")
    if os.path.isfile(hp):
        lines += ["Handoff from the last session (handoff.md):", read(hp).rstrip()]
    else:
        lines.append("No handoff.md: the last session ended without a wave boundary; check git and worktrees.")
    return "\n".join(lines)


def main(argv):
    if len(argv) < 3 or argv[1] not in ("info", "brief", "status", "resume"):
        print(__doc__, file=sys.stderr)
        sys.exit(2)
    cmd, path = argv[1], argv[2]
    if not os.path.isfile(path):
        die(f"no such plan: {path}", 2)
    plan = parse_plan(path)
    rest = argv[3:]

    if cmd == "info":
        if rest:
            t = dict(find_task(plan, rest[0]))
            t["plan"] = {k: plan[k] for k in ("name", "base", "feature_branch", "worker_model", "dir", "path")}
            t["commands"] = plan["commands"]
            print(json.dumps(t, indent=2))
        else:
            out = {k: v for k, v in plan.items() if k not in ("shared_context", "e2e")}
            out["tasks"] = [{k: v for k, v in t.items() if k not in ("section", "full_section")}
                            for t in plan["tasks"]]
            print(json.dumps(out, indent=2))

    elif cmd == "brief":
        if not rest:
            die("brief needs a task id", 2)
        task = find_task(plan, rest[0])
        notes_file = out_file = None
        i = 1
        while i < len(rest):
            if rest[i] == "--notes" and i + 1 < len(rest):
                notes_file = rest[i + 1]; i += 2
            elif rest[i] == "--out" and i + 1 < len(rest):
                out_file = rest[i + 1]; i += 2
            else:
                die(f"unknown argument {rest[i]}", 2)
        notes = read(notes_file) if notes_file else ""
        text, source = fill_brief(plan, task, notes)
        if out_file:
            os.makedirs(os.path.dirname(os.path.abspath(out_file)), exist_ok=True)
            with open(out_file, "w", encoding="utf-8") as f:
                f.write(text)
            print(f"brief: {out_file} ({len(text.encode())} bytes, template {source})")
        else:
            sys.stdout.write(text)
        if len(text.encode()) > BRIEF_WARN_BYTES:
            print(f"WARN: brief is {len(text.encode())} bytes; trim read_first or split the task",
                  file=sys.stderr)

    elif cmd in ("status", "resume"):
        branch = plan["feature_branch"]
        if len(rest) >= 2 and rest[0] == "--branch":
            branch = rest[1]
        if cmd == "resume":
            print(resume(plan, branch))
            return
        done = done_tasks(plan, branch)
        if done is None:
            print(f"branch {branch} not found: nothing done yet")
            done = set()
        rows = []
        for t in plan["tasks"]:
            if t["id"] in done:
                state = "done"
            elif all(d in done for d in t["depends_on"]):
                state = "ready"
            else:
                state = "waiting on " + ",".join(d for d in t["depends_on"] if d not in done)
            tags = "".join([" gate" if t["gate"] else "", " review:opus" if t["review"] == "opus" else ""])
            rows.append(f"{t['id']}\t{t['executor']}{tags}\t{state}\t{t['title']}")
        print(f"plan {plan['name']}, branch {branch}: {len(done)}/{len(plan['tasks'])} done")
        print("\n".join(rows))


if __name__ == "__main__":
    main(sys.argv)
