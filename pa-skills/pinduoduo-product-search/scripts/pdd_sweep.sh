#!/bin/bash
# Batch sweep for one product: run pdd_search.sh over several query terms and append them all to
# one cards file, so pdd_deal.py can compare every shop's copy of the same SKU.
#
#   scripts/pdd_sweep.sh ~/pdd-sweep/rsl.json "rsl ultimate" "rsl ultimate c101" "rsl s grade shuttle"
#
# Each term goes through the full per-query path (back-out, deeplink, Brand toggle, chip proof,
# 5 screens) - the same one scripts/pdd_search.sh runs, so a term can never inherit the previous
# query's grid. PDD_SCREENS changes the screens per term; PDD_MUST / PDD_EXCLUDE (comma lists, ASCII)
# go to pdd_deal.py's --must / --exclude so the board at the end is already filtered.
set -u
out="${1:?usage: pdd_sweep.sh OUTFILE \"term1\" [\"term2\" ...]}"
shift
[ $# -gt 0 ] || { echo "usage: pdd_sweep.sh OUTFILE \"term1\" [\"term2\" ...]" >&2; exit 2; }
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SCREENS="${PDD_SCREENS:-5}"
rc=0
for q in "$@"; do
  echo "=== $q"
  bash "$HERE/pdd_search.sh" "$q" "$out" "$SCREENS" || rc=1
done
python3 "$HERE/pdd_deal.py" --cards "$out" --must "${PDD_MUST:-}" --exclude "${PDD_EXCLUDE:-}" 2>/dev/null | head -60
exit $rc
