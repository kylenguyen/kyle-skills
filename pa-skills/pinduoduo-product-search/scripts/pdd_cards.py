#!/usr/bin/env python3
"""Parse Pinduoduo search-result screens into a priced, deduped card table.

Why this exists: PDD accessory results are a two-column grid whose card `text` truncates to ~10 chars
(`Accessor`, `Compatible with`) while `content-desc` holds the full title, and the price marker `Est. S$`
sits BELOW the title in the same column. Parsing off content-desc + the nearest marker survives ads and chips.

    python3 pdd_cards.py                      # parse the current screen only
    python3 pdd_cards.py --scroll 4 --term "X20 parts"    # sweep 4 screens, append to ~/pdd-sweep/cards.json
    python3 pdd_cards.py --out /tmp/x.json --no-print
    python3 pdd_cards.py --xml /tmp/screen.xml --scroll 4  # reuse a dump the caller already has

Output: one line per card, sorted by price:  S$ 2.34 | title | sold | store-line

Screen reads and scroll waits come from phone_ui.py (the shared helper). A scroll that does not
change the screen is the end of the list: the sweep stops there and says so, rather than
swiping the same page until the screen budget runs out. The parse itself is unchanged.
"""
import argparse
import html
import json
import os
import re
import sys

sys.path.insert(0, os.environ.get('PHONE_UI_DIR') or os.path.expanduser('~/.hermes/skills/phone/scripts'))
import phone_ui  # noqa: E402

DEFAULT_OUT = os.path.expanduser('~/pdd-sweep/cards.json')
UI_STRINGS = {'Branded products prioritized', 'Platform Picks', 'Officially Licensed by Brand',
              'All search results have been displayed', 'Filter'}
SCROLL_ARGS = (540, 1800, 540, 700, 400)     # the grid's own scroll distance/speed


def nodes(xml):
    out = []
    for m in re.finditer(r'<node[^>]*>', xml):
        tag = m.group(0)
        cd = re.search(r'content-desc="([^"]*)"', tag)
        tx = re.search(r'text="([^"]*)"', tag)
        bd = re.search(r'bounds="\[(-?\d+),(-?\d+)\]\[(-?\d+),(-?\d+)\]"', tag)
        if not bd:
            continue
        x1, y1, x2, y2 = map(int, bd.groups())
        if x2 <= x1 or y2 <= y1:
            continue
        out.append({'t': (tx.group(1) if tx else '').strip(),
                    'd': (cd.group(1) if cd else '').strip(),
                    'x': x1, 'y': y1, 'x2': x2, 'y2': y2})
    return out


def parse(xml):
    ns = nodes(xml)
    cards = []
    for n in ns:
        # Two layouts: the two-column accessory grid puts the full title in content-desc
        # (text truncates at ~10 chars); the single-column LAPTOP results put it in `text`
        # on one wide row (~x 553-1047) with the price block below. Either way the title is a
        # full-card-width row, so a width floor drops the spec chips and the left brand rail.
        title = n['d'] if len(n['d']) > 25 else n['t']
        if len(title) <= 25:
            continue                      # truncated text nodes / badges
        if title in UI_STRINGS:
            continue                      # toolbar chips that happen to be wide/long
        if (n['x2'] - n['x']) < 400:
            continue                      # chips, badges, rail labels
        # The card price sits BELOW its title in both layouts (a partial card at the top of a
        # scrolled screen leaves a marker with no title above it -- that row is dropped, by design).
        # The marker is scoped by column (the accessory grid's two columns share a y row), but the
        # number itself sits just right of the marker and can cross the 536 line on the
        # single-column laptop layout, so it is matched by proximity to the marker, not by column.
        left = n['x'] < 536
        mk = [m for m in ns if m['t'] in ('Est. S$', 'Est S$')
              and m['y'] > n['y'] and (m['x'] < 536) == left]
        if not mk:
            continue
        m = min(mk, key=lambda z: z['y'])
        price = None
        nums = [q for q in ns if abs(q['y'] - m['y']) < 30
                and re.fullmatch(r'[\d,]+\.\d+', q['t'] or '')
                and abs(q['x'] - m['x']) < 400]
        if nums:
            price = float(min(nums, key=lambda q: abs(q['x'] - m['x']))['t'].replace(',', ''))
        if price is None:
            continue
        sold = store = ''
        for q in ns:
            # The sold/store line sits on the PRICE row, to the right of the marker -- it crosses
            # the 536 column line on the single-column laptop card, so match it by proximity to
            # the marker (a neighbouring column's line is >500 px away and stays out).
            if not (m['y'] - 25 < q['y'] < m['y'] + 45):
                continue
            if not (m['x'] - 20 <= q['x'] <= m['x'] + 500):
                continue
            if not sold and re.search(r'(Sold$|人想拼|Total Sold)', q['t'] or ''):
                sold = q['t']
            if not store and re.search(r'(本店已拼|全店总售|items sold storewide|品牌热销|该店累计)', q['t'] or ''):
                store = q['t']
        cards.append({'title': html.unescape(title).replace('&#10;', ' '), 'sgd': price,
                      'sold': sold, 'store': store, 'col': 'L' if left else 'R',
                      'cx': (n['x'] + n['x2']) // 2, 'cy': n['y']})
    return cards


def key(c):
    return re.sub(r'\W+', '', c['title'].lower())[:70] + c['col']


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--scroll', type=int, default=0, help='extra screens to capture')
    ap.add_argument('--term', default='', help='query tag stored with each card')
    ap.add_argument('--out', default=DEFAULT_OUT)
    ap.add_argument('--no-print', action='store_true')
    ap.add_argument('--xml', default=None,
                    help='parse this dump first (a caller that already waited for the screen)')
    a = ap.parse_args()

    xml = open(a.xml).read() if a.xml else phone_ui.dump()
    got, seen, screens, end_of_list = [], set(), 0, False
    for i in range(a.scroll + 1):
        for c in parse(xml):
            k = key(c)
            if k in seen:
                continue
            seen.add(k)
            c['screen'] = i
            c['term'] = a.term
            got.append(c)
        screens = i + 1
        if i >= a.scroll:
            break
        r = phone_ui.scroll_and_wait(xml, step=f'{a.term or "pdd"} screen {i + 1}',
                                     swipe_args=SCROLL_ARGS)
        if not r.changed:
            end_of_list = True
            break
        xml = r.xml

    prev = []
    if os.path.exists(a.out):
        try:
            prev = json.load(open(a.out))
        except json.JSONDecodeError:
            prev = []
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    json.dump(prev + got, open(a.out, 'w'), ensure_ascii=False, indent=1)

    if not a.no_print:
        for c in sorted(got, key=lambda z: z['sgd']):
            print(f"{c['sgd']:>7.2f} | {c['title'][:95]} | {c['sold']:<16} | {c['store']}")
        if end_of_list:
            print(f"-- end of list after {screens} screen(s) (scroll changed nothing)", flush=True)
        print(f"-- {len(got)} cards -> {a.out}", flush=True)


if __name__ == '__main__':
    main()
