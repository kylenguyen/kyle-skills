#!/usr/bin/env python3
"""Read a build-plan plan.md: task fields as JSON, worker briefs, and run status.

Usage:
  plan.py info   <plan.md> [T<n>]                       JSON for the plan, or for one task
  plan.py brief  <plan.md> T<n> [--out FILE]            Fill the worker brief for one task
  plan.py status <plan.md> [--branch REF]               Done / in flight / ready / waiting tasks: done from
                                                        git, in flight from state.json (status and reason)

Exit codes: 0 ok, 1 plan or task problem, 2 bad usage.
"""
import json
import os
import re
import subprocess
import sys

SKILL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKER_BRIEF = os.path.join(SKILL_DIR, "prompts", "worker-brief.md")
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


ORCHESTRATOR_FIELDS = ("gate", "review")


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


LOOKS_LIKE_PATH = re.compile(r"/|\.[A-Za-z0-9]+$")


def parse_test_names(value):
    """Test names from test_cases bullets: every double-quoted name before the bullet's first
    colon (several per bullet are allowed), or a leading backticked name that isn't a file path."""
    if value.strip().lower().startswith("none"):
        return []
    names = []
    for line in value.splitlines():
        m = re.match(r"^\s*-\s+(.*)$", line)
        if not m:
            continue
        item = m.group(1)
        # The name part ends at the first colon outside quotes and backticks.
        head = re.match(r'^(?:"[^"]*"|`[^`]*`|[^:"`])*', item).group(0)
        quoted = re.findall(r'"([^"]+)"', re.sub(r"`[^`]*`", "", head))
        if quoted:
            names.extend(quoted)
            continue
        m2 = re.match(r"^`([^`]+)`", item)
        if m2 and not LOOKS_LIKE_PATH.search(m2.group(1)):
            names.append(m2.group(1))
    return names


def parse_plan(path):
    text = read(path)
    plan = {"path": os.path.abspath(path), "dir": os.path.dirname(os.path.abspath(path))}
    for key, label in (("name", "Plan"), ("base", "Base branch"), ("feature_branch", "Feature branch"),
                       ("worker_model", "Worker model"), ("max_parallel", "Max parallel"),
                       ("verify_timeout", "Verify timeout")):
        m = re.search(rf"^- {label}: `([^`]+)`", text, re.M)
        plan[key] = m.group(1) if m else None
    if not plan["name"]:
        plan["name"] = os.path.basename(plan["dir"])
    if not plan["feature_branch"]:
        plan["feature_branch"] = f"feature/{plan['name']}"

    try:
        plan["max_parallel"] = int(plan["max_parallel"])
    except (TypeError, ValueError):
        plan["max_parallel"] = 3
    try:
        plan["verify_timeout"] = int(plan["verify_timeout"])
    except (TypeError, ValueError):
        plan["verify_timeout"] = None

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
        if "model" in f:
            die(f"{path}: {m.group(1)}: model: is no longer supported; every worker task runs on the Worker model in the plan header")
        # gate and review are for the orchestrator; the worker's brief leaves them out.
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
            "spec": f.get("spec", "").strip().strip("`") or "full",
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


def fill_brief(plan, task):
    template = read(WORKER_BRIEF)
    files = [f["path"] for f in task["files"]]
    section = task["section"]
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
        die(f"unfilled placeholders in brief from {WORKER_BRIEF}: {', '.join(left)}")

    material, missing = read_first_material(plan, task)
    if missing:
        die(f"{task['id']}: read_first not found: {', '.join(missing)}")
    if material:
        out = out.rstrip() + ("\n\n---\n\n## Reference material (the task's read_first, inlined)\n\n"
                              + "\n".join(material))
    return out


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


def main(argv):
    if len(argv) < 3 or argv[1] not in ("info", "brief", "status"):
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
        out_file = None
        if rest[1:]:
            if rest[1] != "--out" or len(rest) != 3:
                die(f"unknown arguments {' '.join(rest[1:])}", 2)
            out_file = rest[2]
        text = fill_brief(plan, task)
        if out_file:
            os.makedirs(os.path.dirname(os.path.abspath(out_file)), exist_ok=True)
            with open(out_file, "w", encoding="utf-8") as f:
                f.write(text)
            print(f"brief: {out_file} ({len(text.encode())} bytes)")
        else:
            sys.stdout.write(text)
        if len(text.encode()) > BRIEF_WARN_BYTES:
            print(f"WARN: brief is {len(text.encode())} bytes; trim read_first or split the task",
                  file=sys.stderr)

    elif cmd == "status":
        branch = plan["feature_branch"]
        if len(rest) >= 2 and rest[0] == "--branch":
            branch = rest[1]
        done = done_tasks(plan, branch)
        if done is None:
            print(f"branch {branch} not found: nothing done yet")
            done = set()
        sdir = state_dir(plan)
        sp = os.path.join(sdir, "state.json") if sdir else ""
        st = json.load(open(sp)).get("tasks", {}) if sp and os.path.isfile(sp) else {}
        rows = []
        for t in plan["tasks"]:
            s = st.get(t["id"], {})
            if t["id"] in done:
                state = "done"
            elif s.get("status") and s["status"] != "merged":
                # needs_opus carries auto's reason; a land stop after that carries its own.
                why = s.get("reason") if s["status"] == "needs_opus" else s.get("land_reason") or s.get("reason")
                state = f"{s['status']}" + (f" ({why})" if why else "")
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
