#!/usr/bin/env bash
# Lint a build-plan plan.md: required task fields, unique ids, dependency graph,
# overview table, executor and spec values, file lists, and the backticked code pointers in plan.md
# and its sibling docs (`path:12`, `path:12-30`, `:40-52` after a path on the same line,
# `path::name`). Warns when the Value section or its Added complexity rows are missing.
# Prints the parallel waves.
# A `:N` pointer after a path that is not a file in the repo is skipped.
#
# Usage: check-plan.sh <path/to/plan.md> [--table]
#   --table  print the Task overview table rows instead of the report
#
# Exit codes: 0 no errors (warnings allowed), 1 errors found, 2 bad usage.
# Works with bash 3.2 and POSIX awk (macOS defaults).

set -eu

if [ $# -lt 1 ] || [ ! -f "$1" ]; then
  echo "usage: check-plan.sh <plan.md> [--table]" >&2
  exit 2
fi
plan=$1
mode=${2:-report}
[ "$mode" = "--table" ] && mode=table

plan_dir=$(cd "$(dirname "$plan")" && pwd)
root=$(cd "$plan_dir" && git rev-parse --show-toplevel 2>/dev/null || echo "$plan_dir")

# Code pointers: the file must exist (unless a task creates it), the lines must be in range,
# and a `path::name` symbol must appear in the file (a warning, since a task may add it).
created=$(grep '^- files:' "$plan" | grep -oE '`[^`]+` *\(new\)' | sed -E 's/^`([^`]+)`.*/\1/' || true)
ptr_prog='
FNR == 1 { fence = 0 }
/^[ \t]*```/ { fence = !fence; next }
fence { next }
{
  last = ""; s = $0
  while (match(s, /`[^`]+`/)) {
    t = substr(s, RSTART + 1, RLENGTH - 2); s = substr(s, RSTART + RLENGTH)
    if (t ~ /^[A-Za-z0-9_.\/-]+\.[A-Za-z0-9]+::[A-Za-z_][A-Za-z0-9_]*(::[A-Za-z_][A-Za-z0-9_]*)*$/) {
      p = substr(t, 1, index(t, "::") - 1); n = substr(t, index(t, "::") + 2); sub(/.*::/, "", n)
      print "sym\t" FILENAME "\t" FNR "\t" p "\t" n "\t" t; last = p
    } else if (t ~ /^[A-Za-z0-9_.\/-]+\.[A-Za-z0-9]+:[0-9]+(-[0-9]+)?$/) {
      p = substr(t, 1, index(t, ":") - 1); r = substr(t, index(t, ":") + 1)
      print "line\t" FILENAME "\t" FNR "\t" p "\t" r "\t" t; last = p
    } else if (t ~ /^:[0-9]+(-[0-9]+)?$/) {
      if (last != "") print "rel\t" FILENAME "\t" FNR "\t" last "\t" substr(t, 2) "\t" t
    } else if (t ~ /^[A-Za-z0-9_.\/-]*\/[A-Za-z0-9_.-]+\.[A-Za-z0-9]+$/) {
      last = t
    }
  }
}'
ptr_errors=""; ptr_warnings=""
if [ "$mode" = report ]; then
  docs=$plan
  for d in "$plan_dir"/*.md; do
    [ "$d" -ef "$plan" ] || [ "$(basename "$d")" = execution.md ] || docs="$docs $d"
  done
  tab=$(printf '\t')
  # shellcheck disable=SC2086
  ptrs=$(awk "$ptr_prog" $docs)
  while IFS="$tab" read -r kind doc ln p arg tok; do
    [ -n "$kind" ] || continue
    where="$(basename "$doc"):$ln: \`$tok\`"
    if printf '%s\n' "$created" | grep -qxF "$p"; then continue; fi
    f="$root/$p"
    if [ ! -f "$f" ]; then
      # `:N` after a path that is not a repo file (a work-dir or output path) is not a code pointer.
      [ "$kind" = rel ] && continue
      ptr_errors="$ptr_errors$where: $p does not exist and no task marks it (new)
"
      continue
    fi
    if [ "$kind" = sym ]; then
      grep -qw -- "$arg" "$f" || ptr_warnings="$ptr_warnings$where: $arg not found in $p (fine only if a task adds it)
"
      continue
    fi
    a=${arg%%-*}; b=${arg#*-}
    n=$(awk 'END { print NR }' "$f")
    if [ "$a" -lt 1 ] || [ "$b" -lt "$a" ] || [ "$b" -gt "$n" ]; then
      ptr_errors="$ptr_errors$where: lines $arg out of range ($p has $n lines)
"
    fi
  done <<EOF_PTRS
$ptrs
EOF_PTRS
fi
export PTR_ERRORS="$ptr_errors" PTR_WARNINGS="$ptr_warnings"

prog='
function trim(s) { sub(/^[ \t]+/, "", s); sub(/[ \t]+$/, "", s); return s }
function err(m) { errors[++ne] = m }
function warn(m) { warnings[++nw] = m }

BEGIN {
  nreq = split("depends_on executor files context steps test_cases verify", req, " ")
  nt = 0; ne = 0; nw = 0; cur = ""; section = ""
}

/^## / {
  section = trim(substr($0, 4)); cur = ""
  if (section == "Value") hasvalue = 1
  next
}

section == "Value" && /^\|/ {
  if ($0 !~ /^\| *Item *\|/ && $0 !~ /^\|[-: |]+$/) valuerows++
  next
}

/^### / {
  cur = ""
  if (section != "Tasks") next
  h = substr($0, 5)
  if (h !~ /^T[0-9]+: ./) { err("task heading not in form \"### T<n>: <title>\": " $0); next }
  id = substr(h, 1, index(h, ":") - 1)
  title = trim(substr(h, index(h, ":") + 1))
  if (id in seen) { err(id ": duplicate task id"); next }
  seen[id] = 1; order[++nt] = id; titles[id] = title; cur = id
  if (length(title) > 60) warn(id ": title over 60 characters (it becomes the commit subject)")
  next
}

/^\| *T[0-9]+ *\|/ {
  if (section == "Task overview") {
    split($0, cells, "|"); tid = trim(cells[2]); intable[tid] = 1; tablecount++
  }
  next
}

cur != "" && /^- [a-z_]+:/ {
  f = substr($0, 3, index($0, ":") - 3)
  v = trim(substr($0, index($0, ":") + 1))
  has[cur, f] = 1
  if (f == "depends_on") deps[cur] = v
  else if (f == "executor") execs[cur] = v
  else if (f == "files") filesv[cur] = v
  else if (f == "review") reviews[cur] = v
  else if (f == "model") models[cur] = v
  else if (f == "spec") specs[cur] = v
  else if (v != "") body[cur, f] = 1
  next
}

cur != "" && /^[ \t]+[^ \t]/ {
  if (f != "") body[cur, f] = 1
  next
}

END {
  if (nt == 0) err("no task sections found under \"## Tasks\" (headings must be \"### T<n>: <title>\")")

  for (i = 1; i <= nt; i++) {
    id = order[i]
    for (r = 1; r <= nreq; r++) {
      fld = req[r]
      if (!((id, fld) in has)) err(id ": missing field \"" fld "\"")
      else if (fld != "depends_on" && fld != "executor" && fld != "files" && !((id, fld) in body))
        err(id ": field \"" fld "\" is empty")
    }

    e = execs[id]
    if ((id, "executor") in has && e != "worker" && e != "opus")
      err(id ": executor must be \"worker\" or \"opus\", got \"" e "\"")

    if ((id, "review") in has && reviews[id] != "opus")
      err(id ": review must be \"opus\" (or leave the field out), got \"" reviews[id] "\"")
    if ((id, "spec") in has && specs[id] != "outcome")
      err(id ": spec must be \"outcome\" (or leave the field out), got \"" specs[id] "\"")
    if (specs[id] == "outcome" && e == "opus")
      warn(id ": spec outcome on an opus task has no effect; it is for worker tasks")
    if ((id, "model") in has && models[id] !~ /^`?[^ \/`]+\/[^ `]+`?$/)
      err(id ": model must be a full provider/model id, got \"" models[id] "\"")
    if ((id, "gate") in has && !((id, "gate") in body))
      err(id ": field \"gate\" is empty (leave it out if the task has no gate)")
    if ((id, "gate") in has && e == "opus")
      warn(id ": executor opus with a gate; a gate usually means the code itself can go to a worker")

    d = deps[id]
    if ((id, "depends_on") in has && d !~ /^\[[^]]*\]$/)
      err(id ": depends_on must look like [] or [T1, T2], got \"" d "\"")
    gsub(/[][ ]/, "", d)
    ndep[id] = (d == "") ? 0 : split(d, tmp, ",")
    for (k = 1; k <= ndep[id]; k++) {
      dep[id, k] = tmp[k]
      if (tmp[k] == id) err(id ": depends on itself")
      else if (!(tmp[k] in seen)) err(id ": depends on unknown task " tmp[k])
    }

    v = filesv[id]; nf = 0
    while (match(v, /`[^`]+`/)) {
      p = substr(v, RSTART + 1, RLENGTH - 2)
      rest = substr(v, RSTART + RLENGTH)
      isnew = (rest ~ /^[ \t]*\(new\)/) ? 1 : 0
      nf++
      fpath[id, nf] = p; fnew[id, nf] = isnew
      if (isnew) created[p] = 1
      v = rest
    }
    nfiles[id] = nf
    if ((id, "files") in has && nf == 0)
      err(id ": files lists no backticked paths (one line: `a`, `b` (new))")
    maxf = (specs[id] == "outcome") ? 8 : 5
    if (nf > maxf) warn(id ": lists " nf " files; " ((maxf == 8) ? "outcome tasks" : "tasks") " over about " maxf " files should be split")

    if (tablecount > 0 && !(id in intable)) err(id ": missing from the Task overview table")
  }
  for (t in intable) if (!(t in seen)) err("Task overview lists " t " but there is no section for it")
  if (!hasvalue) warn("no \"## Value\" section; add it from templates/plan.md, with an Added complexity row per new moving part")
  else if (valuerows == 0) warn("\"## Value\" has no Added complexity rows; add one per new moving part, or one row reading \"None\"")
  if (tablecount == 0 && mode != "table") warn("Task overview table is empty; paste the --table output into it")

  # Files that do not exist yet and that no task creates.
  for (i = 1; i <= nt; i++) {
    id = order[i]
    for (k = 1; k <= nfiles[id]; k++) {
      p = fpath[id, k]
      if (fnew[id, k] || (p in created) || p ~ /[*?]/) continue
      gsub(/"/, "", p)
      if (system("test -e \"" root "/" p "\"") != 0)
        warn(id ": " p " does not exist and no task marks it (new)")
    }
  }

  # Waves: wave = 1 + max(wave of dependencies). Unresolved after nt passes means a cycle.
  for (pass = 1; pass <= nt + 1; pass++) {
    changed = 0
    for (i = 1; i <= nt; i++) {
      id = order[i]
      if (id in wave) continue
      w = 1; ok = 1
      for (k = 1; k <= ndep[id]; k++) {
        x = dep[id, k]
        if (!(x in seen) || x == id) continue
        if (!(x in wave)) { ok = 0; break }
        if (wave[x] + 1 > w) w = wave[x] + 1
      }
      if (ok) { wave[id] = w; changed = 1; if (w > maxw) maxw = w }
    }
    if (!changed) break
  }
  cyc = ""
  for (i = 1; i <= nt; i++) if (!(order[i] in wave)) cyc = cyc " " order[i]
  if (cyc != "") err("dependency cycle among:" cyc)

  # A dependency listed later than the task breaks the "T-numbers are a valid order" rule.
  for (i = 1; i <= nt; i++) {
    id = order[i]
    for (k = 1; k <= ndep[id]; k++) {
      x = dep[id, k]
      for (j = i + 1; j <= nt; j++) if (order[j] == x) warn(id ": depends on " x ", which is listed after it")
    }
  }

  if (mode == "table") {
    print "| Task | Title | Depends on | Wave | Executor |"
    print "|---|---|---|---|---|"
    for (i = 1; i <= nt; i++) {
      id = order[i]; d = deps[id]; gsub(/[][]/, "", d); d = trim(d); if (d == "") d = "-"
      print "| " id " | " titles[id] " | " d " | " ((id in wave) ? wave[id] : "?") " | " execs[id] " |"
    }
    exit (ne > 0) ? 1 : 0
  }

  print "Tasks: " nt
  for (w = 1; w <= maxw; w++) {
    line = ""
    for (i = 1; i <= nt; i++) if (wave[order[i]] == w) line = line " " order[i]
    print "Wave " w ":" line
  }
  np = split(ENVIRON["PTR_WARNINGS"], pw, "\n")
  for (i = 1; i <= np; i++) if (pw[i] != "") warn("pointer " pw[i])
  np = split(ENVIRON["PTR_ERRORS"], pe, "\n")
  for (i = 1; i <= np; i++) if (pe[i] != "") err("pointer " pe[i])
  for (i = 1; i <= nw; i++) print "WARN  " warnings[i]
  for (i = 1; i <= ne; i++) print "ERROR " errors[i]
  print (ne > 0) ? "FAIL: " ne " error(s), " nw " warning(s)" : "OK: 0 errors, " nw " warning(s)"
  exit (ne > 0) ? 1 : 0
}
'

awk -v root="$root" -v mode="$mode" "$prog" "$plan"
