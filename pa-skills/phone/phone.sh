#!/usr/bin/env bash
# phone: small adb wrapper for pa1's agent phone. Installed by hosts/pa1/install.sh into
# ~pa/.hermes/skills/phone/. Usage: see SKILL.md, or phone.sh --help.
set -euo pipefail

ADB=${ADB:-adb}
usage() {
  cat <<'USAGE'
usage: phone.sh devices
       phone.sh sms [--limit N] [--from ADDRESS] [--since TIME]
       phone.sh open PACKAGE
       phone.sh screenshot [FILE]
       phone.sh wake
       phone.sh home
USAGE
}
die() { printf 'phone.sh: %s\n' "$*" >&2; exit 1; }
# -d: the USB device only.
# </dev/null: adb shell reads stdin, which would eat the input of a `while read` loop around it.
adb_d() { "$ADB" -d "$@" </dev/null; }

cmd_devices() { "$ADB" devices -l; }

# Rows from `content query` look like "Row: 0 address=..., date=<ms>, body=...". A body may span several lines,
# so lines that do not start a row belong to the previous one.
parse_sms() { # parse_sms <limit> <from> <since-ms>
  awk -v limit="$1" -v from="$2" -v since="$3" '
    function flush() {
      if (row == "") return
      a = row; sub(/^Row: [0-9]+ address=/, "", a)
      i = index(a, ", date="); if (i == 0) { row = ""; return }
      addr = substr(a, 1, i - 1); rest = substr(a, i + 7)
      j = index(rest, ", body="); if (j == 0) { row = ""; return }
      d = substr(rest, 1, j - 1); body = substr(rest, j + 7)
      row = ""
      if (from != "" && addr != from) return
      if (since != "" && d + 0 < since + 0) return
      if (n >= limit) return
      n++
      printf "%s | %s | %s\n", strftime("%Y-%m-%d %H:%M:%S", int(d / 1000)), addr, body
    }
    /^Row: [0-9]+ / { flush(); row = $0; next }
    { if (row != "") row = row "\n" $0 }
    END { flush() }'
}

cmd_sms() {
  local limit=5 from="" since="" since_ms=""
  while [ $# -gt 0 ]; do
    case $1 in
      --limit) limit=${2:?--limit needs a number}; shift ;;
      --from)  from=${2:?--from needs an address}; shift ;;
      --since) since=${2:?--since needs a time}; shift ;;
      *) usage >&2; exit 2 ;;
    esac
    shift
  done
  [[ $limit =~ ^[0-9]+$ ]] || die "--limit must be a number"
  if [ -n "$since" ]; then
    since_ms=$(date -d "$since" +%s 2>/dev/null) || die "cannot read --since '$since'"
    since_ms=$((since_ms * 1000))
  fi
  adb_d shell content query --uri content://sms/inbox --projection address:date:body --sort "'date DESC'" |
    parse_sms "$limit" "$from" "$since_ms"
}

PKG_RE='^[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z0-9_]+)+$'

# wake: turn the screen on if it is off (home turns it off), so input and screencap work.
cmd_wake() {
  adb_d shell 'dumpsys power | grep "mWakefulness=Awake" >/dev/null || { input keyevent KEYCODE_WAKEUP; wm dismiss-keyguard; sleep 1; }'
}

# Recent tasks from `dumpsys activity recents`, as "<task id> <package>", apps only (type=standard, so never
# the launcher). Each task is a block that starts "* Recent #1: Task{1a2b #12 type=standard A=... U=0 ...}".
# A= there is the task's affinity, not its package (Settings shows com.android.settings.root), so the package
# comes from the block's "mActivityComponent=<package>/<activity>", else its intent's cmp=, else the header's I=.
parse_recents() {
  tr -d '\r' | awk '
    function flush(  pkg) {
      pkg = comp != "" ? comp : (cmp != "" ? cmp : ipkg)
      if (std && id != "" && pkg != "") print id, pkg
      std = 0; id = ""; comp = ""; cmp = ""; ipkg = ""
    }
    /Recent #[0-9]+: Task\{/ {
      flush()
      std = / type=standard /
      for (i = 1; i <= NF; i++) {
        if ($i ~ /^#[0-9]+$/) id = substr($i, 2)
        else if ($i ~ /^I=/) { ipkg = substr($i, 3); sub(/\/.*/, "", ipkg) }
      }
      next
    }
    /^ *mActivityComponent=/ { comp = $0; sub(/^ *mActivityComponent=/, "", comp); sub(/\/.*/, "", comp) }
    /^ *intent=\{.* cmp=/ { cmp = $0; sub(/.* cmp=/, "", cmp); sub(/[\/ }].*/, "", cmp) }
    END { flush() }'
}

# home: go to the home screen, close every app in Recents (as "clear all" does), then turn the screen off.
cmd_home() {
  local id pkg
  adb_d shell input keyevent KEYCODE_HOME
  adb_d shell dumpsys activity recents | parse_recents | while read -r id pkg; do
    # What the phone prints is untrusted: only a task number and a package name reach its shell.
    [[ $id =~ ^[0-9]+$ && $pkg =~ $PKG_RE ]] || continue
    adb_d shell am stack remove "$id" >/dev/null 2>&1 || true
    adb_d shell am force-stop "$pkg"
    echo "closed $pkg"
  done
  adb_d shell input keyevent KEYCODE_SLEEP
  echo "home, screen off"
}

cmd_open() {
  local pkg=${1:?usage: phone.sh open PACKAGE}
  [[ $pkg =~ $PKG_RE ]] || die "not a package name: $pkg"
  cmd_wake
  adb_d shell monkey -p "$pkg" -c android.intent.category.LAUNCHER 1 >/dev/null
  echo "opened $pkg"
}

cmd_screenshot() {
  local file=${1:-$HOME/phone-screenshots/$(date +%Y%m%d-%H%M%S).png}
  mkdir -p "$(dirname "$file")"
  cmd_wake
  adb_d exec-out screencap -p > "$file"
  [ -s "$file" ] || die "empty screenshot"
  echo "$file"
}

case ${1:-} in
  devices)    shift; cmd_devices ;;
  sms)        shift; cmd_sms "$@" ;;
  open)       shift; cmd_open "$@" ;;
  screenshot) shift; cmd_screenshot "$@" ;;
  wake)       shift; cmd_wake ;;
  home)       shift; cmd_home ;;
  -h|--help)  usage ;;
  *)          usage >&2; exit 2 ;;
esac
