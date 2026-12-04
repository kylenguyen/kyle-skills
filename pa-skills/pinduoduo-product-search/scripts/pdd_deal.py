#!/usr/bin/env python3
"""Turn a PDD card sweep into a same-product price board (deal mode).

Why this exists: on PDD the same SKU is sold by many shops under near-identical
machine-translated titles, and the card price is the *cheapest SKU inside that
listing*. Comparing raw cards therefore mixes products (1 tube vs double pack,
U Grade vs S Grade, base unit vs X20+) and answers the wrong question. This
script filters the sweep to ONE pinned product, splits it by the quantity/grade
tokens that actually change the product, and prints the price spread so you know
what is on the table BEFORE spending SKU-sheet verification time.

    python3 pdd_deal.py --must rsl,ultimate
    python3 pdd_deal.py --must rsl,ultimate --exclude yonex,asics,renewed
    python3 pdd_deal.py --must x20,c101 --cards ~/pdd-sweep/cards.json --min-n 1
    python3 pdd_deal.py --must rsl,supreme --json ~/pdd-sweep/deal.json --no-print

Semantics
  --must      tokens that must ALL appear in the normalised title (AND)
  --exclude   drop any card carrying one of these tokens (mixed-brand trap,
              refurb/used, wrong-device words)
  --sim       near-duplicate collapse: same price + Jaccard(title) >= sim on the
              same screen is one listing parsed twice (grid twins), not two shops
  --trust-store  store volume at or above this counts as trustworthy evidence
  --min-queries / --min-listings  the coverage a sweep needs before the market is
              judged (Kyle: 5 searches, 100 listings). The first line printed is
              COVERAGE ok or COVERAGE THIN, counted over the whole cards file.

Exit is read-only: it never opens the app, it only reads a cards.json written by
pdd_cards.py. Rows with `store=?` are NOT untrusted - they are unknown; confirm
the shop on the PDP/SKU sheet before ranking them.
"""
import argparse
import json
import os
import re
import statistics

DEFAULT_CARDS = os.path.expanduser('~/pdd-sweep/cards.json')

UNITS = r'(?:tube|pack|piece|pc|pair|set|roll|box|bottle|bag|cloth|sheet|blade|filter)'
QTY_RE = re.compile(r'(\d+)\s*' + UNITS + r's?\b', re.I)
MULTI_RE = re.compile(r'\b(\d+\s*' + UNITS + r's?\s*(?:/|or)\s*\d+\s*' + UNITS + r's?)\b', re.I)
DOUBLE_RE = re.compile(r'\b(?:double|twin)\s*pack\b', re.I)
STORE_CN = re.compile(r'(?:本店已拼|全店总售|已拼)\s*([\d.]+)\s*(万)?\+?\s*件')
STORE_EN = re.compile(r'([\d.]+)\s*([KkMm])?\+?\s*items sold', re.I)
SOLD_RE = re.compile(r'([\d.]+)\s*([KkMm万])?\+?\s*(?:Total\s*)?Sold', re.I)


def norm(text):
    t = re.sub(r'\[[^\]]*\]', ' ', text.lower())
    t = re.sub(r'[^a-z0-9\u4e00-\u9fff]+', ' ', t)
    return re.sub(r'\s+', ' ', t).strip()


def tokens(text):
    return set(norm(text).split())


def jaccard(a, b):
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def store_volume(raw):
    if not raw:
        return None
    m = STORE_CN.search(raw)
    if m:
        return float(m.group(1)) * (10000 if m.group(2) else 1)
    m = STORE_EN.search(raw)
    if m:
        mult = {'k': 1e3, 'm': 1e6}.get((m.group(2) or '').lower(), 1)
        return float(m.group(1)) * mult
    return None


def listing_sold(raw):
    if not raw:
        return None
    m = SOLD_RE.search(raw)
    if not m:
        return None
    mult = {'k': 1e3, 'm': 1e6, '万': 1e4}.get((m.group(2) or ''), 1)
    return float(m.group(1)) * mult


def qty_hint(title):
    """Best-effort OUTERMOST count. The SKU sheet is the authority; this only
    stops a 2-tube double pack being read as a 1-tube price."""
    if MULTI_RE.search(title):
        return 'multi'
    if DOUBLE_RE.search(title):
        return '2'
    hits = QTY_RE.findall(title)
    if not hits:
        return '1?' if re.search(r'\b(?:single|one)\b', title, re.I) else '?'
    nums = sorted({h for h in hits}, key=lambda x: int(x))
    return nums[0] if len(nums) == 1 else 'multi'


def dedupe_twins(rows, sim):
    """Collapse cards that are one listing read twice.

    On PDD's two-column grid the parser returns the same listing twice (a
    container node plus its title node, sometimes with AI-paraphrased alt text).
    Identical `sold` count on the same screen is decisive - two different shops
    do not have byte-identical sold counts - so collapse on
    (screen, price, sold) first, then fall back to near-identical titles for
    cards whose sold line is missing. Titles identical across screens are the
    same listing captured in a scroll overlap.
    """
    out, twins = [], 0

    def merge(o, r, why):
        nonlocal twins
        o['twins'] += 1
        o.setdefault('why', set()).add(why)
        twins += 1

    seen_title = {}
    for r in sorted(rows, key=lambda r: r['sgd']):
        nt = ' '.join(sorted(r['tok']))
        if nt in seen_title:
            merge(seen_title[nt], r, 'same-title')
            continue
        hit = None
        for o in out:
            if o['screen'] != r['screen'] or abs(o['sgd'] - r['sgd']) > 1e-9:
                continue
            if r['sold_raw'] and o['sold_raw'] == r['sold_raw']:
                hit = (o, 'same-price+sold')
                break
            if r['store_raw'] and o['store_raw'] == r['store_raw']:
                hit = (o, 'same-price+store')
                break
            if not r['sold_raw'] and jaccard(o['tok'], r['tok']) >= sim:
                hit = (o, 'near-title')
                break
        if hit:
            merge(hit[0], r, hit[1])
            continue
        r = dict(r)
        r['twins'] = 0
        out.append(r)
        seen_title[nt] = r
    return out, twins


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--must', default='', help='comma tokens that must all appear')
    ap.add_argument('--exclude', default='', help='comma tokens that disqualify a card')
    ap.add_argument('--cards', default=DEFAULT_CARDS)
    ap.add_argument('--sim', type=float, default=0.62)
    ap.add_argument('--min-n', type=int, default=1)
    ap.add_argument('--trust-store', type=float, default=10000)
    ap.add_argument('--min-queries', type=int, default=5)
    ap.add_argument('--min-listings', type=int, default=100)
    ap.add_argument('--json', default='')
    ap.add_argument('--no-print', action='store_true')
    a = ap.parse_args()

    raw = json.load(open(a.cards, encoding='utf-8'))
    must = [t for t in (norm(x) for x in a.must.split(',')) if t]
    drop = [t for t in (norm(x) for x in a.exclude.split(',')) if t]

    kept, dropped = [], 0
    for c in raw:
        tk = tokens(c.get('title', ''))
        if any(m not in tk for m in must):
            continue
        if any(d in tk for d in drop):
            dropped += 1
            continue
        kept.append({'title': re.sub(r'\s+', ' ', c['title']).strip(),
                     'sgd': float(c['sgd']),
                     'sold_raw': c.get('sold', '') or '',
                     'sold': listing_sold(c.get('sold', '')),
                     'store_raw': c.get('store', '') or '',
                     'store': store_volume(c.get('store', '')),
                     'term': c.get('term', ''),
                     'screen': c.get('screen', -1),
                     'tok': tk,
                     'qty': qty_hint(c.get('title', ''))})

    kept, twins = dedupe_twins(kept, a.sim)
    groups = {}
    for r in kept:
        groups.setdefault(r['qty'], []).append(r)

    board = []
    for qty, rows in groups.items():
        if len(rows) < a.min_n:
            continue
        prices = sorted(r['sgd'] for r in rows)
        trusted = [r for r in rows if (r['store'] or 0) >= a.trust_store]
        board.append({'qty': qty, 'rows': rows,
                      'n': len(rows), 'min': prices[0],
                      'med': statistics.median(prices), 'max': prices[-1],
                      'trusted': trusted})

    board.sort(key=lambda b: b['min'])
    if a.json:

        def ser(r):
            return {k: (sorted(v) if isinstance(v, set) else v)
                    for k, v in r.items() if k not in ('tok', 'trusted')}

        json.dump([{'qty': b['qty'], 'n': b['n'], 'twins_collapsed_total': twins,
                    'min': b['min'], 'median': b['med'], 'max': b['max'],
                    'cheapest_trusted': (min(b['trusted'], key=lambda r: r['sgd'])['sgd']
                                         if b['trusted'] else None),
                    'rows': [ser(r) for r in b['rows']]}
                   for b in board], open(a.json, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

    if a.no_print:
        return
    # Coverage over the whole sweep, before any filter: searches run and distinct listings read (the same
    # listing seen by two searches counts once).
    queries = len({c.get('term', '') for c in raw})
    listings = len({(norm(c.get('title', ''))[:60], c.get('sgd')) for c in raw})
    if queries >= a.min_queries and listings >= a.min_listings:
        print(f'COVERAGE ok: {queries} searches, {listings} listings')
    else:
        print(f'COVERAGE THIN: {queries} searches, {listings} listings (need {a.min_queries} and '
              f'{a.min_listings}) - add searches before judging; not a finished sweep')
    print(f'cards={len(raw)} matched={len(kept)} twins_collapsed={twins} excluded={dropped} '
          f'(must={must or "*"} exclude={drop or "-"})')
    if not board:
        print('no group survived -- loosen --must / lower --min-n, or sweep another query')
        return
    for b in board:
        spread = (b['max'] / b['min'] - 1) * 100 if b['min'] else 0
        unit = ''
        if b['qty'] not in ('?', 'multi', '1?') and b['qty'].isdigit() and int(b['qty']) > 1:
            unit = f" | per-unit S${b['min'] / int(b['qty']):.2f}"
        print(f"\n== qty {b['qty']}  n={b['n']}  S${b['min']:.2f}-S${b['max']:.2f} "
              f"(median S${b['med']:.2f}, spread {spread:.0f}%){unit}")
        for r in sorted(b['rows'], key=lambda r: r['sgd']):
            st = f"store={int(r['store']):,}" if r['store'] else 'store=?'
            sv = f"sold={int(r['sold']):,}" if r['sold'] else 'sold=?'
            mark = 'TRUST' if (r['store'] or 0) >= a.trust_store else '     '
            print(f"  {mark} S${r['sgd']:>7.2f} {st:<18} {sv:<14} | {r['title'][:78]}")
        if b['trusted']:
            best = min(b['trusted'], key=lambda r: r['sgd'])
            print(f"  -> cheapest TRUSTED copy S${best['sgd']:.2f} "
                  f"(store {int(best['store']):,} sold): {best['title'][:60]}")
        else:
            print('  -> no card carries store-volume evidence; open the cheapest 2-3 PDPs to rank the shops')


if __name__ == '__main__':
    main()
