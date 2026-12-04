#!/usr/bin/env bash
# Tests for the pa1 Hermes skills, run on any Linux host with bash, Python 3 and shellcheck: lint, the phone skill's
# SMS and Recents parsing, the Pinduoduo and Carousell scripts against a fake adb, and a personal-data scan (this
# repo is public). Touches nothing outside a temporary folder.
#   bash pa-skills/tests/run.sh
# Single quotes passed to bash -c are expanded there, not here:
# shellcheck disable=SC2016
set -uo pipefail
SK=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
FIX=$SK/tests/fixtures

PASSED=0 FAILED=0
ok()   { PASSED=$((PASSED + 1)); printf 'ok    %s\n' "$1"; }
bad()  { FAILED=$((FAILED + 1)); printf 'FAIL  %s\n' "$1"; [ -z "${2:-}" ] || printf '%s\n' "$2" | sed 's/^/      /'; }
t() { # t <name> <command...>
  local name=$1 out; shift
  if out=$("$@" 2>&1); then ok "$name"; else bad "$name" "$out"; fi
}
nt() { # nt <name> <command...>: passes when the command fails
  local name=$1 out; shift
  if out=$("$@" 2>&1); then bad "$name" "$out"; else ok "$name"; fi
}
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT

# --- lint -------------------------------------------------------------------------------------------------------
PDD=$SK/pinduoduo-product-search
CS=$SK/carousell-deal-hunting
SCRIPTS=("$SK/phone/phone.sh" "$PDD/scripts/pdd_search.sh" "$PDD/scripts/pdd_sweep.sh" "$SK/tests/run.sh")
for f in "${SCRIPTS[@]}"; do t "bash -n ${f#"$SK"/}" bash -n "$f"; done
if command -v shellcheck >/dev/null; then
  t "shellcheck scripts" shellcheck -x "${SCRIPTS[@]}"
else
  bad "shellcheck installed"
fi
for f in "$PDD"/scripts/*.py "$CS"/scripts/*.py "$SK/phone/scripts/phone_ui.py"; do
  t "${f#"$SK"/} compiles" python3 -I -c 'import ast, sys; ast.parse(open(sys.argv[1]).read())' "$f"
done
t "phone.sh is executable" test -x "$SK/phone/phone.sh"

# --- phone skill ------------------------------------------------------------------------------------------------
PHONE=$SK/phone/phone.sh
printf '#!/bin/sh\ncase "$*" in *"content query"*) cat "%s" ;; *) echo "fake adb: $*" ;; esac\n' \
  "$FIX/sms-content-query.txt" > "$TMP/adb"
chmod 755 "$TMP/adb"
sms() { ADB=$TMP/adb TZ=UTC "$PHONE" sms "$@"; }
t "phone sms: newest first, limit 1" bash -c '[ "$(ADB=$1 TZ=UTC "$2" sms --limit 1)" = "2025-11-08 00:00:00 | FakeBank | Your code is 111111" ]' _ "$TMP/adb" "$PHONE"
t "phone sms: --from keeps one sender" bash -c '[ "$(ADB=$1 "$2" sms --from FakeBank | grep -c FakeBank)" = 2 ] && ! ADB=$1 "$2" sms --from FakeBank | grep -q FakeShop' _ "$TMP/adb" "$PHONE"
t "phone sms: multi-line body stays one message" bash -c 'ADB=$1 "$2" sms --from FakeShop | grep -qz "Line one.line two, with a comma"' _ "$TMP/adb" "$PHONE"
t "phone sms: --since drops older messages" bash -c '[ "$(ADB=$1 TZ=UTC "$2" sms --since "2025-11-07 22:00 UTC" | wc -l)" = 1 ]' _ "$TMP/adb" "$PHONE"
nt "phone open: rejects a non-package argument" env ADB="$TMP/adb" "$PHONE" open 'x; reboot'
# A fake adb that logs each call and answers the recents and power queries, for home, wake and open.
printf '#!/bin/sh\necho "$*" >> "%s"\ncase "$*" in *"activity recents"*) cat "%s" ;; esac\n' \
  "$TMP/adb-home.log" "$FIX/recents-dumpsys.txt" > "$TMP/adb-home"
chmod 755 "$TMP/adb-home"
ADB=$TMP/adb-home "$PHONE" home > "$TMP/home.out"
HL=$TMP/adb-home.log
t "phone home: closes each app in Recents, package from the activity, not the affinity" bash -c \
  'grep -qx -- "-d shell am force-stop com.android.settings" "$1" && grep -qx -- "-d shell am stack remove 499" "$1" &&
   grep -qx -- "-d shell am force-stop com.whatsapp" "$1" && grep -qx -- "-d shell am stack remove 12" "$1" &&
   grep -qx -- "-d shell am force-stop com.example.notes" "$1" && grep -qx -- "-d shell am stack remove 15" "$1"' _ "$HL"
t "phone home: never closes the launcher or an affinity, drops a hostile package name" bash -c \
  '! grep -E "com\.miui\.home|stack remove (8|17)$|settings\.root|reboot|com\.evil" "$1"' _ "$HL"
t "phone home: HOME first, screen off last" bash -c \
  '[ "$(head -1 "$1")" = "-d shell input keyevent KEYCODE_HOME" ] && [ "$(tail -1 "$1")" = "-d shell input keyevent KEYCODE_SLEEP" ]' _ "$HL"
: > "$HL"
ADB=$TMP/adb-home "$PHONE" open com.whatsapp >/dev/null
t "phone open: wakes the screen before launching" bash -c \
  'head -1 "$1" | grep -q "KEYCODE_WAKEUP" && sed -n 2p "$1" | grep -q "monkey -p com.whatsapp"' _ "$HL"
skill_frontmatter() {
  local f=$SK/phone/SKILL.md
  [ "$(sed -n 1p "$f")" = --- ] && [ "$(sed -n 2p "$f")" = "name: phone" ] &&
    sed -n 3p "$f" | grep -qE '^description: .{20,}' && [ "$(sed -n 4p "$f")" = --- ]
}
t "phone skill: SKILL.md frontmatter (name, description)" skill_frontmatter

# --- pinduoduo skill --------------------------------------------------------------------------------------------
pdd_frontmatter() {
  local f=$PDD/SKILL.md
  [ "$(sed -n 1p "$f")" = --- ] && [ "$(sed -n 2p "$f")" = "name: pinduoduo-product-search" ] &&
    sed -n 3p "$f" | grep -qE '^description: .{20,}'
}
t "pdd skill: SKILL.md frontmatter (name, description)" pdd_frontmatter
pdd_refs_exist() { # every $S/<script> and references/<file> SKILL.md names is in the skill
  local f
  while read -r f; do test -f "$PDD/scripts/${f#\$S/}" || return 1; done < <(grep -oE '\$S/[a-z_]+\.(py|sh)' "$PDD/SKILL.md")
  while read -r f; do test -f "$PDD/$f" || return 1; done < <(grep -oE 'references/[a-z-]+\.md' "$PDD/SKILL.md")
}
t "pdd skill: every script and reference SKILL.md names exists" pdd_refs_exist
t "pdd skill: shell scripts executable, Python not" bash -c \
  'for f in "$1"/scripts/*.sh; do test -x "$f" || exit 1; done; for f in "$1"/scripts/*.py; do test ! -x "$f" || exit 1; done' _ "$PDD"
# A fake adb: logs each call, says PDD's PDP has focus until a Back press, then HomeActivity, and answers every
# screen dump with the fixture results screen. pdd_search.sh must press Back only while it is not on home.
mkdir -p "$TMP/pdd-bin"
cat > "$TMP/pdd-bin/adb" <<'EOF'
#!/bin/sh
echo "$*" >> "$PDD_ADB_LOG"
case "$*" in
  "shell dumpsys window")
    if [ -f "$PDD_ADB_HOME" ]; then a=com.xunmeng.pinduoduo.ui.activity.HomeActivity; else a=com.xunmeng.pinduoduo.activity.NewPageActivity; fi
    echo "  mCurrentFocus=Window{1 u0 com.xunmeng.pinduoduo/$a}" ;;
  "shell input keyevent 4") : > "$PDD_ADB_HOME" ;;
  "shell ls /data/local/tmp/u2.jar") exit 1 ;;
  "exec-out uiautomator dump /dev/tty") cat "$PDD_ADB_XML" ;;
esac
EOF
chmod 755 "$TMP/pdd-bin/adb"
# phone_ui.py, with the same fake adb.
t "phone_ui: start() quotes the URI for the phone's shell and passes -W, clear-task and the package" env \
  PATH="$TMP/pdd-bin:$PATH" PDD_ADB_LOG="$TMP/start.log" PDD_ADB_XML=/dev/null /usr/bin/python3 -I -c '
import sys
sys.path.insert(0, sys.argv[1])
import phone_ui as u
u.start("https://x.test/search/a%20b?c=1&d=2", package="com.example", clear_task=True, wait=True)
line = open(sys.argv[2]).read().strip()
assert line == "shell am start -W --activity-clear-task -a android.intent.action.VIEW -p com.example -d '"'"'https://x.test/search/a%20b?c=1&d=2'"'"'", line' \
  "$SK/phone/scripts" "$TMP/start.log"
t "phone_ui: a second phone_lock is refused and names the holder, then free once released" env \
  PHONE_LOCK="$TMP/phone.lock" /usr/bin/python3 -I -c '
import subprocess, sys
sys.path.insert(0, sys.argv[1])
import phone_ui as u
probe = ("import sys; sys.path.insert(0, sys.argv[1]); import phone_ui as u\n"
         "try:\n with u.phone_lock(\"probe\"): print(\"got\")\nexcept u.PhoneBusy as e: print(e)")
def other():
    return subprocess.run([sys.executable, "-I", "-c", probe, sys.argv[1]], capture_output=True, text=True).stdout.strip()
with u.phone_lock("carousell sweep"):
    held = other()
assert held.startswith("phone busy: held by carousell sweep pid "), held
assert other() == "got"' "$SK/phone/scripts"
pdd_search() { # pdd_search <log> <outfile> <term>
  env PATH="$TMP/pdd-bin:$PATH" TMPDIR="$TMP" PDD_ADB_LOG="$1" PDD_ADB_HOME="$TMP/pdd-home" \
    PDD_ADB_XML="$FIX/pdd-results.xml" PHONE_UI="$SK/phone/scripts/phone_ui.py" \
    PHONE_UI_DIR="$SK/phone/scripts" bash "$PDD/scripts/pdd_search.sh" "$3" "$2" 0
}
rm -f "$TMP/pdd-home"
pdd_search "$TMP/pdd1.log" "$TMP/pdd1.json" "小米X20 配件" > "$TMP/pdd1.out" 2>&1
pdd_search "$TMP/pdd2.log" "$TMP/pdd2.json" "C101" > "$TMP/pdd2.out" 2>&1
t "pdd_search: one Back from a PDP, then stops at HomeActivity" bash -c '[ "$(grep -cx "shell input keyevent 4" "$1")" = 1 ]' _ "$TMP/pdd1.log"
t "pdd_search: no Back when already on HomeActivity" bash -c '! grep -qx "shell input keyevent 4" "$1"' _ "$TMP/pdd2.log"
t "pdd_search: deeplinks the URL-encoded term" grep -qF \
  "search_result.html?search_key=%E5%B0%8F%E7%B1%B3X20%20%E9%85%8D%E4%BB%B6" "$TMP/pdd1.log"
t "pdd_search: taps the Brand toggle by its own bounds" grep -qx "shell input tap 830 272" "$TMP/pdd1.log"
t "pdd_search: BRAND_OK and both cards, price-sorted" bash -c \
  'grep -q "^BRAND_OK " "$1" && grep -A1 "^   1.51 |" "$1" | grep -q "^   2.34 | Fake Xiaomi X20 C101" && grep -q -- "-- 2 cards" "$1"' _ "$TMP/pdd1.out"
t "pdd_cards: sold and store lines kept with the card" /usr/bin/python3 -I -c '
import json, sys
c = {x["sgd"]: x for x in json.load(open(sys.argv[1]))}
assert c[2.34]["sold"] == "1.2K Sold" and c[2.34]["store"].startswith("本店已拼") and c[1.51]["sold"] == "32 Sold"
assert c[2.34]["col"] == "L" and c[1.51]["col"] == "R"' "$TMP/pdd1.json"
t "pdd_deal: filters, collapses twins, names the cheapest trusted copy" bash -c '
  out=$(/usr/bin/python3 -I "$1" --cards "$2" --must rsl,ultimate --exclude yonex) &&
  grep -q "cards=4 matched=2 twins_collapsed=1 excluded=1" <<<"$out" &&
  grep -q "cheapest TRUSTED copy S\$32.70" <<<"$out" && grep -q "== qty 2 " <<<"$out"' _ "$PDD/scripts/pdd_deal.py" "$FIX/pdd-cards.json"
t "pdd_deal: a sweep under 5 searches or 100 listings says COVERAGE THIN first" bash -c \
  '[ "$(/usr/bin/python3 -I "$1" --cards "$2" | head -1)" = "COVERAGE THIN: 2 searches, 4 listings (need 5 and 100) - add searches before judging; not a finished sweep" ]' \
  _ "$PDD/scripts/pdd_deal.py" "$FIX/pdd-cards.json"
t "pdd_deal: COVERAGE ok once the minimums are met, THIN one listing short" bash -c \
  '[ "$(/usr/bin/python3 -I "$1" --cards "$2" --min-queries 2 --min-listings 4 | head -1)" = "COVERAGE ok: 2 searches, 4 listings" ] &&
   /usr/bin/python3 -I "$1" --cards "$2" --min-queries 2 --min-listings 5 | head -1 | grep -q "^COVERAGE THIN"' \
  _ "$PDD/scripts/pdd_deal.py" "$FIX/pdd-cards.json"
t "pdd_link: reads goods_id and snapshot, accepts only an is.gd short link" env \
  PHONE_UI_DIR="$SK/phone/scripts" /usr/bin/python3 -I -c '
import sys
sys.path.insert(0, sys.argv[1])
import pdd_link as l
assert l.ids("https://mobile.yangkeduo.com/goods.html?goods_id=123&_oak_share_snapshot_num=461900") == ("123", "461900")
assert l.ids("https://mobile.yangkeduo.com/") == (None, None)
l.curl = lambda *a: "Error: Please enter a valid URL to shorten"
assert l.shorten("x") is None
l.curl = lambda *a: "https://is.gd/Ab12_c"
assert l.shorten("x") == "https://is.gd/Ab12_c"' "$PDD/scripts"
nt "pdd_open: needs a term and title, or --goods-id" env PHONE_UI_DIR="$SK/phone/scripts" \
  /usr/bin/python3 -I "$PDD/scripts/pdd_open.py"

# --- carousell skill --------------------------------------------------------------------------------------------
cs_frontmatter() {
  local f=$CS/SKILL.md
  [ "$(sed -n 1p "$f")" = --- ] && [ "$(sed -n 2p "$f")" = "name: carousell-deal-hunting" ] &&
    sed -n 3p "$f" | grep -qE '^description: .{20,}'
}
t "carousell skill: SKILL.md frontmatter (name, description)" cs_frontmatter
cs_refs_exist() { # every $S/<script> and references/<file> SKILL.md names is in the skill
  local f
  while read -r f; do test -f "$CS/scripts/${f#\$S/}" || return 1; done < <(grep -oE '\$S/[a-z_]+\.(py|sh)' "$CS/SKILL.md")
  while read -r f; do test -f "$CS/$f" || return 1; done < <(grep -oE 'references/[a-z-]+\.md' "$CS/SKILL.md")
}
t "carousell skill: every script and reference SKILL.md names exists" cs_refs_exist
t "carousell skill: references/categories.md names every search the sweep runs" env \
  PHONE_UI_DIR="$SK/phone/scripts" /usr/bin/python3 -I -c '
import sys
sys.path.insert(0, sys.argv[1])
import carousell_deal as d
doc = open(sys.argv[2]).read()
missing = [q for c in d.CATEGORIES.values() for q in c["queries"] if "`%s`" % q not in doc]
assert not missing, missing
assert set(d.DAILY) == set(d.CATEGORIES)' "$CS/scripts" "$CS/references/categories.md"
t "carousell skill: no script is executable (all run as python3 <file>)" bash -c \
  'for f in "$1"/scripts/*.py; do test ! -x "$f" || exit 1; done' _ "$CS"
# The fake Carousell (fixtures/carousell-adb.py): search link, two results screens, the Filter sheet.
mkdir -p "$TMP/cs-bin" "$TMP/cs-state" "$TMP/cs-home"
printf '#!/bin/sh\nexec /usr/bin/python3 -I "%s" "$@"\n' "$FIX/carousell-adb.py" > "$TMP/cs-bin/adb"
chmod 755 "$TMP/cs-bin/adb"
cs() { # cs <log> <script> [args...]: a skill script against the fake Carousell
  local log=$1 script=$2; shift 2
  env PATH="$TMP/cs-bin:$PATH" HOME="$TMP/cs-home" TMPDIR="$TMP" CS_STATE="$TMP/cs-state" CS_FIX="$FIX" CS_LOG="$log" \
    PHONE_LOCK="$TMP/cs-phone.lock" PHONE_UI_DIR="$SK/phone/scripts" \
    /usr/bin/python3 -I "$CS/scripts/$script" "$@"
}
t "carousell_ui: cards by resource id: promoted flagged, seller and age read, a bottom-cut card kept priceless" \
  env PHONE_UI_DIR="$SK/phone/scripts" /usr/bin/python3 -I -c '
import sys
sys.path.insert(0, sys.argv[1])
import carousell_ui as cu
c = cu.cards(open(sys.argv[2]).read(), "q")
assert [x["price"] for x in c] == [99.0, 60.0, 90.0, None], c
assert c[0]["promoted"] and not c[1]["promoted"] and c[1]["seller"] == "fake_seller_b" and c[1]["cond"] == "Like new"
assert c[1]["age_days"] == 0.007 and c[3]["age"] == "1 day ago" and not c[3]["title"]
assert cu.age_days("over a year ago") == 730 and cu.age_days("Bumped") is None and cu.age_days("a month ago") == 30
assert cu.age_days("1w ago") == 7 and cu.age_days("3w ago") == 21 and cu.age_days("5mo ago") == 150' \
  "$CS/scripts" "$FIX/carousell-results-1.xml"
cs "$TMP/cs1.log" carousell_sweep.py --category ddr5 --min-queries 1 --min-listings 1 --lock-wait 0 > "$TMP/cs1.out" 2>&1
CSFILE=$(find "$TMP/cs-home/carousell-scan" -name '*-ddr5.jsonl' 2>/dev/null | head -1)
t "carousell_sweep: opens the search link with clear-task and the package, URL-encoded" grep -qF \
  "shell am start -W --activity-clear-task -a android.intent.action.VIEW -p com.thecarousell.Carousell -d https://www.carousell.sg/search/ddr5%20sodimm" "$TMP/cs1.log"
t "carousell_sweep: sets Recent through the Filter sheet, then restores Best Match" bash -c \
  'grep -q "^SORT recent (was best)$" "$1" && grep -q "^SORT best (restored)$" "$1" && [ "$(cat "$2/sort")" = 1 ] &&
   grep -qx "shell input tap 592 449" "$3" && grep -qx "shell input tap 230 449" "$3"' _ "$TMP/cs1.out" "$TMP/cs-state" "$TMP/cs1.log"
t "carousell_sweep: stops past 14 days, skips the promoted card; one search meets this minimum" bash -c \
  'grep -q "^SCAN .ddr5 sodimm.: 6 listings (3 fresh, 0 undated), 1 promoted skipped, 2 screens, stop: past 14 days" "$1" &&
   grep -q "^ddr5: minimum met (1 searches, 3 fresh listings)" "$1" && [ "$(grep -c "shell am start" "$2")" = 1 ]' \
  _ "$TMP/cs1.out" "$TMP/cs1.log"
t "carousell_scan: a card cut across two screens gets its age from the first" /usr/bin/python3 -I -c '
import json, sys
rows = {r["seller"]: r for r in map(json.loads, open(sys.argv[1]))}
assert rows["fake_seller_d"]["age"] == "1 day ago" and rows["fake_seller_d"]["price"] == 85
assert rows["fake_seller_c"]["age"] == "2 hours ago" and rows["fake.shop"]["promoted"] and len(rows) == 7' "$CSFILE"
t "carousell_sweep: prints the board; the cheapest 16GB DDR5 SODIMM is a candidate" bash -c \
  'grep -q "^== DDR5 SODIMM: COVERAGE ok: 1 searches, 3 fresh listings" "$1" && grep -q "CANDIDATE 29% < S\$85 " "$1"' _ "$TMP/cs1.out"
cs "$TMP/cs2.log" carousell_sweep.py --category ddr5 --min-queries 1 --min-listings 1 --lock-wait 0 > "$TMP/cs2.out" 2>&1
t "carousell_sweep: a re-run the same day resumes from the day's file and repeats no search" bash -c \
  '! grep -q "shell am start" "$1" && grep -q "^ddr5: minimum met" "$2" && ! grep -q "^SORT" "$2"' _ "$TMP/cs2.log" "$TMP/cs2.out"
cs_busy() {
  local rc
  flock "$TMP/cs-phone.lock" sleep 20 &
  local holder=$!
  sleep 0.5
  cs "$TMP/cs3.log" carousell_sweep.py --query x --lock-wait 0 > "$TMP/cs3.out" 2>&1
  rc=$?
  kill "$holder" 2>/dev/null
  wait "$holder" 2>/dev/null
  [ "$rc" = 3 ] && grep -q "^PHONE BUSY: phone busy" "$TMP/cs3.out" && ! grep -q "shell am start" "$TMP/cs3.log" 2>/dev/null
}
t "carousell_sweep: exit 3 and no tap while another job holds the phone lock" cs_busy
t "carousell_sort: status reads the sheet and leaves the sort alone" bash -c \
  "$(declare -f cs); TMP='$TMP' FIX='$FIX' SK='$SK' CS='$CS'; [ \"\$(cs '$TMP/cs4.log' carousell_sort.py status)\" = 'SORT best' ]"
t "carousell_search: lands by link and proves the field holds the query" bash -c \
  "$(declare -f cs); TMP='$TMP' FIX='$FIX' SK='$SK' CS='$CS'; cs '$TMP/cs5.log' carousell_search.py 'ddr5 sodimm' | head -1 | grep -qE '^SEARCH ok link [0-9.]+s$'"
t "carousell_deal: coverage, drops and like-for-like sets per category" bash -c '
  out=$(/usr/bin/python3 -I "$1" --cards "$2") &&
  grep -qx "== mini PC: COVERAGE THIN: 3 searches, 3 fresh listings (need 5 and 50) - add searches before judging; not a finished sweep" <<<"$out" &&
  grep -q "dropped: 1 promoted, 1 older than 14 days, 0 undated, 1 buyer/junk, 1 off-category; 0 unparsed" <<<"$out" &&
  grep -q "^-- 8845H 32GB/1TB (n=2)$" <<<"$out" && grep -q "CANDIDATE 31% < S\$900 .*@fake_a" <<<"$out" &&
  grep -q "no comparable .*BAREBONE" <<<"$out" && grep -q "cheapest 7% < S\$1,400" <<<"$out" &&
  grep -q "INTEL? (no 15-inch M-series Pro exists)" <<<"$out" && grep -q "^-- DDR5 SODIMM 32GB (n=2)$" <<<"$out" &&
  grep -q "CANDIDATE 42% < S\$260 .*PER-STICK?" <<<"$out" &&
  grep -q "0 buyer/junk, 2 off-category" <<<"$out" && ! grep -q "Gaming laptop" <<<"$out"' _ "$CS/scripts/carousell_deal.py" "$FIX/carousell-sweep.jsonl"
t "carousell_deal: COVERAGE ok once a category meets the minimum" bash -c \
  '/usr/bin/python3 -I "$1" --cards "$2" --category ddr5 --min-queries 2 --min-listings 2 | head -1 | grep -qx "== DDR5 SODIMM: COVERAGE ok: 2 searches, 2 fresh listings"' \
  _ "$CS/scripts/carousell_deal.py" "$FIX/carousell-sweep.jsonl"
t "carousell_deal: title noise is not a size; kits, mixed-capacity and price-each RAM titles are caught" \
  /usr/bin/python3 -I -c '
import sys
sys.path.insert(0, sys.argv[1])
import carousell_deal as d
k = lambda t: d.classify({"title": t, "price": 500}, "minipc")[1]
assert k("Fake Beelink SER8 Ryzen 7 8745HS, 16GB DDR5-5600MHz 512GB PCIe4.0 SSD, USB4.0/WiFi6/BT5.2/2.5Gbps LAN") == ("8745H", "16GB/512GB")
assert k("Fake Beelink S12 Intel N100 (4C/4T, up to 3.4GHz), 16GB DDR4 500GB M.2 2280 SSD") == ("N100", "16GB/512GB")
assert k("Fake Lenovo ThinkCentre M720q Tiny i5-8500T 16GB 256GB SSD") == ("i5-8th", "16GB/256GB")
assert k("Fake Minisforum UM790 7940HS 32G 1T") == ("7940H", "32GB/1TB")
assert d.classify({"title": "Fake Tiny Anime Figure Mini Desk Toy 1pc", "price": 9}, "minipc")[0] == "off"
assert d.classify({"title": "Fake Gaming laptop i5-12450H 16GB DDR5 512GB SSD", "price": 9}, "ram", "DDR5")[0] == "off"
assert d.ram("Fake Samsung 16GB DDR5 RAM for Lenovo ThinkPad")["form"] == "SODIMM"
v = lambda t: (d.ram(t)["gb"], d.ram(t)["kit"], d.ram(t)["variant"])
assert v("Fake DDR4 16GB & 8GB, DDR3L 4GB SODIMM laptop ram")[2] and v("Fake DDR4 8/16/32GB sodimm")[2]
assert v("Fake 64 GB 2 x Crucial 32GB DDR4 3200 SODIMM") == (64, True, False)
assert v("Fake Micron 4GB DDR4 3200 SODIMM laptop RAM x2") == (8, True, False)
assert v("Fake 32GB (16X2) DDR4 3200 laptop ram") == (32, True, False)
assert "PRICE EACH" in d.classify({"title": "Fake $50 EACH Crucial DDR4-3200 8gb SODIMM", "price": 50}, "ram", "DDR4")[3]' "$CS/scripts"
cs_seen() {
  local d=$CS/scripts/carousell_deal.py out
  printf '%s\n' '{"key": "fake crucial ddr5 32gb sodimm 5600|fake_m", "price": 300, "first": "2026-11-01", "last": "2026-11-20"}' > "$TMP/seen.jsonl"
  out=$(/usr/bin/python3 -I "$d" --cards "$FIX/carousell-sweep.jsonl" --category ddr5 --seen "$TMP/seen.jsonl" --record-seen) || return 1
  if ! grep -q "@fake_l .*\[NEW PER-STICK?" <<<"$out" || ! grep -q "@fake_m .*\[DROP from S\$300 " <<<"$out"; then
    echo "$out"; return 1
  fi
  # Same day again: fake_l was first seen today, so it stays NEW for a resumed sweep; fake_m is now SEEN at S$260.
  out=$(/usr/bin/python3 -I "$d" --cards "$FIX/carousell-sweep.jsonl" --category ddr5 --seen "$TMP/seen.jsonl")
  grep -q "@fake_l .*\[NEW PER-STICK?" <<<"$out" && grep -q "@fake_m .*\[SEEN " <<<"$out"
}
t "carousell_deal: the seen list tags NEW, DROP and SEEN, and --record-seen saves the sweep" cs_seen
t "shortlist.py: the cron prompt's old name prints the same board" bash -c \
  '[ "$(/usr/bin/python3 -I "$1/shortlist.py" "$2" | head -3)" = "$(/usr/bin/python3 -I "$1/carousell_deal.py" --cards "$2" | head -3)" ]' \
  _ "$CS/scripts" "$FIX/carousell-sweep.jsonl"
t "carousell_pdp: listing fields, seller box, reserved, warnings; ads and similar listings ignored" bash -c '
  out=$(PHONE_UI_DIR="$3" /usr/bin/python3 -I "$1" --xml "$2") &&
  grep -qx "TITLE Fake Kingston DDR5 16GB SODIMM 5600" <<<"$out" && grep -qx "PRICE S\$60" <<<"$out" &&
  grep -qx "CONDITION Like new | TYPE Memory RAM" <<<"$out" && grep -q "^STATUS RESERVED" <<<"$out" &&
  grep -qx "SELLER fake_seller_b  rating=4.8 reviews=23 on_carousell=3 years professional=no" <<<"$out" &&
  grep -qx "DESCRIPTION Fake listing for tests. / Two sticks, price is for each." <<<"$out" &&
  grep -qx "WARN per-stick or per-unit price" <<<"$out" && ! grep -qE "Loan|Similar" <<<"$out"' \
  _ "$CS/scripts/carousell_pdp.py" "$FIX/carousell-listing.xml" "$SK/phone/scripts"
cs_link() { # listing page -> Copy Link -> paste into the results field -> the same search reopened by link
  local out st=$TMP/cs-state
  printf listing > "$st/screen"; printf 'fake ddr5 query' | tee "$st/query" > "$st/field"; rm -f "$st/kb"
  : > "$TMP/cs6.log"
  out=$(cs "$TMP/cs6.log" carousell_link.py 2>&1) || { echo "$out"; return 1; }
  if ! { grep -qx "LINK https://carousell.app.link/FakeLnk01" <<<"$out" && grep -qx "RESULTS 'fake ddr5 query'" <<<"$out" &&
    grep -q "shell input keyevent 279" "$TMP/cs6.log" &&
    [ "$(sed -n '/keyevent 279/,$p' "$TMP/cs6.log" | grep -c "search/fake%20ddr5%20query")" = 1 ] &&
    [ "$(cat "$st/field")" = "fake ddr5 query" ] && [ "$(cat "$st/screen")" = results1 ]; }; then
    echo "$out"; return 1
  fi
  printf listing > "$st/screen"; printf 'Search Carousell' > "$st/field"; printf '' > "$st/query"   # a blank grid behind
  out=$(cs "$TMP/cs7.log" carousell_link.py 2>&1) || { echo "$out"; return 1; }
  grep -q "^NOTE no results screen behind the listing; searching 'fake kingston ddr5 16gb sodimm'" <<<"$out" &&
    grep -qx "LINK https://carousell.app.link/FakeLnk01" <<<"$out" && grep -qx "RESULTS 'fake kingston ddr5 16gb sodimm'" <<<"$out"
}
t "carousell_link: reads the pasted link, then reopens the search the paste emptied (or the title's, if none)" cs_link
t "carousell_link: takes only a carousell.app.link URL from the pasted text" env \
  PHONE_UI_DIR="$SK/phone/scripts" /usr/bin/python3 -I -c '
import sys
sys.path.insert(0, sys.argv[1])
import carousell_link as l
m = l.LINK.search("Check out \"Fake\", available at S$60 on #Carousell: https://carousell.app.link/AbC12_x")
assert m and m.group(0) == "https://carousell.app.link/AbC12_x"
assert not l.LINK.search("https://www.carousell.sg/search/ddr5")' "$CS/scripts"

# --- personal data and secrets ----------------------------------------------------------------------------------
# This repo is public: no email address, phone number, private address or token outside tests/fixtures, which
# holds obviously fake values.
pii_scan() {
  local files hits=""
  files=$(find "$SK" -type f -not -path "$SK/tests/*" -not -name '*.pyc')
  # shellcheck disable=SC2086 # file list
  hits+=$(grep -noE '[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}' $files)
  # shellcheck disable=SC2086
  hits+=$(grep -nE '\+[0-9][0-9 ]{7,}|(^|[^0-9A-Za-z._/:-])[0-9]{8,15}([^0-9A-Za-z._]|$)' $files)
  # shellcheck disable=SC2086
  hits+=$(grep -nE '(^|[^0-9.])(10|192\.168|100\.(6[4-9]|[7-9][0-9]|1[01][0-9]|12[0-7]))\.[0-9]{1,3}\.[0-9]{1,3}([^0-9.]|$)|ts\.net' $files)
  # shellcheck disable=SC2086
  hits+=$(grep -nE 'sk-[A-Za-z0-9]{16,}|AIza[0-9A-Za-z_-]{20,}|GOCSPX-[A-Za-z0-9_-]+|ya29\.[A-Za-z0-9_-]{10,}|gh[pousr]_[A-Za-z0-9]{20,}|tskey-[A-Za-z0-9-]+|xox[abp]-|-----BEGIN [A-Z ]*PRIVATE KEY' $files)
  [ -z "$hits" ] || { echo "$hits"; return 1; }
}
t "no email address, phone number, private address or token (fixtures excluded)" pii_scan

echo
echo "$PASSED passed, $FAILED failed"
[ "$FAILED" = 0 ]
