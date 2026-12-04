#!/bin/bash
# Per-query PDD sweep in one call: back to PDD's home -> deeplink search -> Brand toggle ->
# prove the "Branded products prioritized" chip -> parse the cards.
#
#   scripts/pdd_search.sh "<term>" ~/pdd-sweep/<product>.json [scroll_screens] [brand_x] [brand_y]
#
# Why the back-out: a search deeplink fired while a results screen is top-most is swallowed silently
# ("intent delivered to currently running top-most instance") and the old grid then reads as the new query.
# The Brand tap uses the toggle's own bounds from a fresh dump (still overridable with args 4/5 for a
# layout that moves) because a coordinate printed for that row by a text helper can land on a product
# card and open a PDP.
#
# Every wait is a screen signal, not a guess: the window must change after a back press, the results
# screen must show the Brand toggle before the tap, and the chip must appear before the cards are read.
# A step that never shows up fails with its own name, so a stale screen is never parsed as a new query.
set -u
q="$(printf '%s' "${1:?usage: pdd_search.sh TERM OUTFILE [SCREENS] [BRAND_X BRAND_Y]}")"
out="${2:?usage: pdd_search.sh TERM OUTFILE [SCREENS] [BRAND_X BRAND_Y]}"
scroll="${3:-5}"; bx="${4:-}"; by="${5:-}"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
UI="${PHONE_UI:-$HOME/.hermes/skills/phone/scripts/phone_ui.py}"
BRAND_RE='^(Brand|品牌)$'
FIRST_DUMP="$(mktemp "${TMPDIR:-/tmp}/pdd-first-XXXXXX.xml")"
trap 'rm -f "$FIRST_DUMP"' EXIT

enc=$(python3 -c 'import urllib.parse,sys;print(urllib.parse.quote(sys.argv[1]))' "$q")

# back out to PDD's home (HomeActivity on current builds, MainFrameActivity on older ones), waiting for each
# window change instead of sleeping
for _ in 1 2 3 4; do
  cur=$(python3 "$UI" focus)
  case "$cur" in *pinduoduo*HomeActivity*|*pinduoduo*MainFrameActivity*) break ;; esac
  python3 "$UI" back
  python3 "$UI" wait-focus - --changed-from "$cur" --timeout 3 >/dev/null 2>&1 || true
done

adb shell am start -a android.intent.action.VIEW \
  -d "pinduoduo://com.xunmeng.pinduoduo/search_result.html?search_key=$enc" >/dev/null 2>&1

if [ -n "$bx" ]; then
  adb shell input tap "$bx" "$by"
else
  # one dump does both jobs: it waits for the results screen (the Brand toggle is the proof the
  # search landed) and gives the toggle's own bounds to tap, so the tap is never a remembered x/y
  python3 "$UI" tap "$BRAND_RE" --timeout 10 \
    --step "search '$q': results screen with the Brand toggle" >/dev/null || {
    echo "FAILED search '$q': results screen never showed the Brand toggle" >&2; exit 1; }
fi

if python3 "$UI" wait 'Branded products prioritized' --timeout 10 \
     --step "search '$q': brand toggle applied" --save "$FIRST_DUMP" >/dev/null; then
  echo "BRAND_OK $q"
  python3 "$HERE/pdd_cards.py" --scroll "$scroll" --term "$q" --out "$out" --xml "$FIRST_DUMP"
else
  echo "BRAND_MISS $q  (re-dump for the Brand node and re-tap its own bounds before trusting these cards)"
  python3 "$HERE/pdd_cards.py" --scroll "$scroll" --term "$q" --out "$out"
fi
