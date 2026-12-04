#!/usr/bin/env python3
"""A Carousell sweep in one call: search each query of a category by link, newest first, read the cards
until they pass 2 weeks old, and print the deal board.

    python3 carousell_sweep.py --category minipc                  # the category's searches, in order
    python3 carousell_sweep.py --category ddr5 --query "ddr5 6400 sodimm"   # plus a one-off search
    python3 carousell_sweep.py --query "rog ally" --label ally    # one-off searches, no category
    python3 carousell_sweep.py --category macbook --keep-sort     # leave Recent on for the next call

Runs until the category meets Kyle's minimum (5 searches and 50 fresh listings) or runs out of searches,
within --budget seconds (Hermes stops a command at 180 s). When the budget ends first it prints
`RESUME: run the same command again`: the sweep file is per day and label
(~/carousell-scan/<YYYY-MM-DD>-<label>.jsonl), and a re-run skips the searches already in it.

On the phone: takes the phone lock (exit 3 if someone else holds it), wakes the screen, sets the sort to
Recent once through the Filter sheet, and puts Best Match back at the end unless --keep-sort, because the
sort persists across every later search. Exit 0 when every search ran, 1 when one failed, 2 on usage,
3 when the phone is busy.
"""
import argparse
import datetime
import json
import os
import signal
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import carousell_deal as deal  # noqa: E402
import carousell_scan as scan  # noqa: E402
import carousell_search as search  # noqa: E402
import carousell_sort as sort  # noqa: E402
import carousell_ui as cu  # noqa: E402

phone_ui = cu.phone_ui
PER_QUERY = 45          # seconds to keep in hand before starting another search (a slow one takes ~40)


def wake():
    sh = os.path.join(os.path.dirname(phone_ui.__file__), '..', 'phone.sh')
    if os.path.exists(sh):
        subprocess.run(['bash', sh, 'wake'], capture_output=True, timeout=30)
    else:
        phone_ui.key(224)


def sweep_file(path):
    return deal.load(path) if os.path.exists(path) else ([], {})


def plan(a):
    """[(cat, [queries])] in run order."""
    out = []
    for cat in a.category or []:
        out.append((cat, list(deal.CATEGORIES[cat]['queries'])))
    if a.query:
        if out:
            out[0][1][:0] = a.query          # one-offs first, so the budget cannot squeeze them out
        else:
            out.append(('', list(a.query)))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--category', action='append', choices=list(deal.CATEGORIES))
    ap.add_argument('--query', action='append', help='a one-off search (added to the first --category)')
    ap.add_argument('--label', help='names the sweep file (default: the categories, or "adhoc")')
    ap.add_argument('--out', help='sweep file (default ~/carousell-scan/<SGT date>-<label>.jsonl)')
    ap.add_argument('--budget', type=float, default=120, help='seconds before it stops starting searches')
    ap.add_argument('--screens', type=int, default=6, help='screen cap per search')
    ap.add_argument('--max-age', type=float, default=scan.MAX_AGE)
    ap.add_argument('--min-queries', type=int, default=5)
    ap.add_argument('--min-listings', type=int, default=50)
    ap.add_argument('--keep-sort', action='store_true', help='leave Recent on (another sweep call follows)')
    ap.add_argument('--typed', action='store_true', help='type the searches instead of using links')
    ap.add_argument('--record-seen', action='store_true', help='save this sweep into the seen list')
    ap.add_argument('--no-board', action='store_true')
    ap.add_argument('--lock-wait', type=float, default=30, help='seconds to wait for the phone lock')
    a = ap.parse_args()
    if not a.category and not a.query:
        ap.error('give --category and/or --query')
    label = a.label or ('-'.join(a.category) if a.category else 'adhoc')
    today = datetime.datetime.now(scan.SGT).date().isoformat()
    out = a.out or os.path.expanduser(f'~/carousell-scan/{today}-{label}.jsonl')
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)

    def on_term(signum, frame):
        raise SystemExit(f'stopped by signal {signum}')
    signal.signal(signal.SIGTERM, on_term)

    t0 = time.time()
    failed = consecutive = 0
    sorted_recent = resume = False
    print(f'SWEEP {label} -> {out}')
    try:
        with phone_ui.phone_lock(f'carousell sweep {label}', timeout=a.lock_wait):
            wake()
            for cat, queries in plan(a):
                rows, have = sweep_file(out)
                done = have.get(cat, set())
                known = {cu.card_key(r) for r in rows if r.get('cat') == cat}
                for q in queries:
                    if q in done:
                        continue
                    if cat and q in deal.CATEGORIES.get(cat, {}).get('queries', ()) and q not in (a.query or ()):
                        nq, fresh = deal.coverage(*sweep_file(out), cat, a.max_age)
                        if nq >= a.min_queries and fresh >= a.min_listings:
                            print(f'{cat}: minimum met ({nq} searches, {fresh} fresh listings)')
                            break
                    if time.time() - t0 > a.budget - PER_QUERY:
                        resume = True
                        break
                    try:
                        state, how, xml = search.search(q, typed=a.typed)
                        if not sorted_recent and state == 'ok':
                            old, _ = sort.set_sort('recent')
                            sorted_recent = True
                            print(f'SORT recent (was {old})')
                            xml = cu.read()
                        if state == 'empty':
                            print(f'SCAN {q!r}: no listings match ({how})')
                            with open(out, 'a') as f:      # record the search so coverage and resume count it
                                f.write(json.dumps({'q': q, 'cat': cat, 'title': '', 'price': None,
                                                    'empty': True}) + '\n')
                            continue
                        s = scan.scan(q, out, a.screens, a.max_age, recent=sorted_recent, xml=xml,
                                      known=known, cat=cat)
                        print(scan.summary(s) + f' [{how}, {time.time() - t0:.0f}s]')
                        consecutive = 0
                    except phone_ui.PhoneUIError as e:
                        failed += 1
                        consecutive += 1
                        print(f'FAILED {q!r}: {e}')
                        if consecutive >= 2:
                            print('ABORT: two searches in a row failed; check the phone (focus: %s)' % cu.focus())
                            raise
                if resume:
                    break
    except phone_ui.PhoneBusy as e:
        print(f'PHONE BUSY: {e}. Wait and run the same command again.')
        return 3
    except (phone_ui.PhoneUIError, SystemExit) as e:
        print(f'STOPPED: {e}')
        failed += 1
    finally:
        if sorted_recent and not a.keep_sort:
            try:
                with phone_ui.phone_lock(f'carousell sweep {label} (sort reset)', timeout=5):
                    if cu.results_back():
                        sort.set_sort('best')
                        print('SORT best (restored)')
                    else:
                        raise phone_ui.UiTimeout(f'not on a results screen ({cu.focus()})')
            except phone_ui.PhoneUIError as e:
                print(f'WARNING sort may still be Recent ({e}): run carousell_sort.py best')
        elif sorted_recent:
            print('SORT left at Recent (--keep-sort): the last sweep call of this session must restore it')
    print(f'DONE in {time.time() - t0:.0f}s')
    if resume:
        print('RESUME: budget used up before the minimum; run the same command again to continue')
    if not a.no_board and os.path.exists(out):
        rows, queries = deal.load(out)
        seen_path = os.path.expanduser('~/carousell-scan/seen.jsonl')
        seen = deal.load_seen(seen_path)
        shown = []
        for cat, _ in plan(a):
            lines, rs = deal.board(rows, queries, cat, a.max_age, a.min_queries, a.min_listings, seen)
            print('\n'.join(lines))
            shown += rs
        if a.record_seen:
            deal.save_seen(seen_path, seen, shown, deal.today_sgt())
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
