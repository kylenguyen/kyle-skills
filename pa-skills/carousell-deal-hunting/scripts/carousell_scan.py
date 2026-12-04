#!/usr/bin/env python3
"""Read the result cards of the Carousell results screen that is up now, scrolling, and append them to a
JSONL sweep file (one listing per line).

    python3 carousell_scan.py "<query>" --out ~/carousell-scan/<file>.jsonl [--screens 6] [--recent]

Cards are read by resource id (carousell_ui.cards), so each row carries title, price, condition, seller,
age and the promoted flag. Promoted cards are kept in the file, flagged, but never count as a listing.
A card the screen cuts in two is joined up: its age is on the bottom of one screen and its title and price
on the top of the next, in the same column. With --recent, a card with no age between two fresh ones is
marked fresh (`age_inferred`).

The scan stops, and says why, at the first of:
- `past N days`: with --recent (newest first), the last three dated cards are all older than --max-age;
  everything below them is older still.
- `nothing new`: two screens in a row added no listing this sweep had not already seen (overlapping
  queries such as `mini pc` then `minisforum`).
- `end of list`: a swipe changed nothing.
- `screens`: the --screens cap.
"""
import argparse
import datetime
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import carousell_ui as cu  # noqa: E402

phone_ui = cu.phone_ui
SWIPE = (540, 2000, 540, 420, 700)       # ~1.5 card rows; slow enough not to fling past a row
MAX_AGE = 14.0                           # Kyle: only listings from the last 2 weeks count
SGT = datetime.timezone(datetime.timedelta(hours=8))


def merge(old, new):
    for k in ('age', 'age_days', 'cond', 'seller'):
        if not old.get(k) and new.get(k):
            old[k] = new[k]
    old['promoted'] = old.get('promoted') or new.get('promoted')


def infer_ages(real, max_age):
    """Newest first, a card with no age line that sits between two fresh dated cards is fresh too: give it
    the older neighbour's age, marked `age_inferred`, so it counts instead of vanishing as undated."""
    for i, r in enumerate(real):
        if r['age_days'] is not None:
            continue
        before = next((x for x in reversed(real[:i]) if x['age_days'] is not None and not x.get('age_inferred')), None)
        after = next((x for x in real[i + 1:] if x['age_days'] is not None and not x.get('age_inferred')), None)
        if before and after and max(before['age_days'], after['age_days']) <= max_age:
            r.update(age='~' + after['age'], age_days=after['age_days'], age_inferred=True)


def scan(query, out, screens=6, max_age=MAX_AGE, recent=False, xml=None, known=None, cat=''):
    """Scan the results on screen into `out`. `known` is the set of card keys the sweep already holds
    (updated in place). Returns a dict of counts and the stop reason."""
    known = set() if known is None else known
    if not cu.on(cu.RESULTS):
        raise phone_ui.UiTimeout(f'carousell scan {query!r}: not on a results screen ({cu.focus()})')
    xml = xml or cu.read()
    rows, order, dated = {}, [], []
    carry = {}                               # column -> age of a card cut at the bottom of the last screen
    quiet, stop, n = 0, 'screens', 0
    ts = datetime.datetime.now(SGT).isoformat(timespec='seconds')
    for n in range(1, screens + 1):
        added = 0
        cs = cu.cards(xml, query)
        nxt = {}
        for c in cs:
            if not c['price_text']:
                if c['age']:
                    nxt[c['col']] = c['age']        # bottom cut: the age is on this screen, the price on the next
                continue
            if c['top_cut'] and c['col'] in carry:
                c['age'] = carry.pop(c['col'])
                c['age_days'] = cu.age_days(c['age'])
            if not c['title']:
                continue
            k = cu.card_key(c)
            if k in rows:
                merge(rows[k], c)
                continue
            c.update(screen=n, ts=ts, cat=cat)
            for drop in ('y', 'top_cut', 'col'):
                c.pop(drop, None)
            rows[k] = c
            order.append(k)
            if not c['promoted'] and c['age_days'] is not None:
                dated.append(c['age_days'])
            if k not in known and not c['promoted']:
                known.add(k)
                added += 1
        carry = nxt
        quiet = quiet + 1 if added == 0 else 0
        if recent and len(dated) >= 3 and min(dated[-3:]) > max_age:
            stop = f'past {max_age:g} days'
            break
        if quiet >= 2:
            stop = 'nothing new'
            break
        if n == screens:
            break
        r = phone_ui.scroll_and_wait(xml, step=f'carousell {query!r} screen {n}', swipe_args=SWIPE)
        if not r.changed:
            stop = 'end of list'
            break
        xml = r.xml
    if recent:
        infer_ages([rows[k] for k in order if not rows[k]['promoted']], max_age)
    with open(out, 'a') as f:
        for k in order:
            f.write(json.dumps(rows[k], ensure_ascii=False) + '\n')
    real = [rows[k] for k in order if not rows[k]['promoted']]
    fresh = [r for r in real if r['age_days'] is not None and r['age_days'] <= max_age]
    return {'query': query, 'screens': n, 'cards': len(order), 'listings': len(real), 'fresh': len(fresh),
            'promoted': len(order) - len(real), 'undated': sum(r['age_days'] is None for r in real),
            'stop': stop}


def summary(s):
    return (f"SCAN {s['query']!r}: {s['listings']} listings ({s['fresh']} fresh, {s['undated']} undated), "
            f"{s['promoted']} promoted skipped, {s['screens']} screens, stop: {s['stop']}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('query')
    ap.add_argument('--out', required=True)
    ap.add_argument('--screens', type=int, default=6)
    ap.add_argument('--max-age', type=float, default=MAX_AGE)
    ap.add_argument('--recent', action='store_true', help='results are sorted newest first: stop past --max-age')
    ap.add_argument('--xml', help='the first screen, already read (carousell_search.py --save)')
    a = ap.parse_args()
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    xml = open(a.xml).read() if a.xml else None
    t0 = time.time()
    try:
        s = scan(a.query, a.out, a.screens, a.max_age, a.recent, xml)
    except phone_ui.PhoneUIError as e:
        print(f'SCAN FAILED {a.query!r}: {e}', file=sys.stderr)
        return 1
    print(summary(s) + f' ({time.time() - t0:.0f}s)')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
