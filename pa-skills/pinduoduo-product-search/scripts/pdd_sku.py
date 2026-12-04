#!/usr/bin/env python3
"""Drive the Pinduoduo SKU/style sheet by text and read the price it re-quotes.

PDD does not print a price on each style row: tapping a row rewrites `Est S$…(¥…)` and `Selected: …`
at the top of the sheet. So the tap must be followed by a dump, and the dump is the only proof.

    python3 pdd_sku.py list                 # show price, Selected:, and every visible style row
    python3 pdd_sku.py tap "Mop Cloths - 4 pieces"   # tap that exact row, print new price + Selected
    python3 pdd_sku.py scroll down 1        # scroll the list (stays clear of the OK button)

Keep taps above y=2080: the OK button occupies ~y2105-2160 and fires Buy Now -> checkout.

Screens come from phone_ui.py. After a tap the sheet is read only once the header has actually
re-priced (wait_changed): a tap that changed nothing prints NOCHANGE instead of a price you
would be tempted to trust, and there is no fixed sleep guessing how long the re-price takes.
"""
import os
import re
import sys

sys.path.insert(0, os.environ.get('PHONE_UI_DIR') or os.path.expanduser('~/.hermes/skills/phone/scripts'))
import phone_ui  # noqa: E402

OK_TOP = 2080


def xml():
    return phone_ui.dump()


def find(text, x):
    """Exact-text match on the node's text attribute, first top-to-bottom (unchanged rule:
    style rows are exact labels; a substring match would hit a longer sibling row)."""
    for n in phone_ui.text_nodes(x):
        if n.text == text:
            return n.cx, n.cy
    return None


def state(x):
    price = re.findall(r'text="(Est S\$[\d.,]+)"', x)
    yuan = re.findall(r'text="\((¥[\d.,]+)\)"', x)
    sel = re.findall(r'text="(Selected: [^"]*)"', x)
    return (price[0] if price else '?'), (yuan[0] if yuan else '?'), (sel[0] if sel else '?')


UNIT_RE = re.compile(
    r'(\d+)\s*(?:x\s*)?(?:[a-z]+\s+){0,2}?'
    r'(piece|pc|cloth|filter|brush|pad|tube|pack|bag|roll|set|pair)(?:es|s)?\b',
    re.I)


def unit_price(sel, price):
    """Per-unit price for a consumable SKU row, e.g. 4 cloths at S$2.34 -> S$0.59/cloth.

    Why: best-deal comparison across shops is only fair at unit price - a 10-pack
    at S$4.68 beats a 4-pack at S$2.34 per piece, but the bigger number looks
    worse in a bullet list. A MIXED set (4 cloths + 2 brushes) gets no per-unit
    figure because the units are not interchangeable - print the composition
    instead of inventing a number.
    """
    q = re.sub(r'^Selected:\s*', '', sel or '')
    hits = [(int(n), u.lower()) for n, u in UNIT_RE.findall(q)]
    if not hits or price in ('', '?'):
        return ''
    m = re.search(r'([\d.,]+)', price)
    if not m:
        return ''
    total = float(m.group(1).replace(',', ''))
    kinds = {u for _, u in hits}
    if len(hits) == 1 and len(kinds) == 1:
        n, u = hits[0]
        if n < 2:
            return ''
        # a stray unit word the regex could not pair with a number means the row
        # is a mixed bundle ("2 side brush"), so a per-unit figure would lie
        stray = re.findall(r'\b(?:cloth|brush|filter|pad|tube|bag)(?:es|s)?\b', q, re.I)
        if len(stray) > len(hits):
            return f'| mixed set ({q}) - no per-unit price'
        return f'| S${total / n:.2f}/{u} ({n} {u}{"" if n == 1 else "s"})'
    if len(kinds) == 1:
        n = sum(c for c, _ in hits)
        u = kinds.pop()
        return f'| S${total / n:.2f}/{u} ({n} {u}s)'
    parts = '+'.join(f'{c} {u}' for c, u in hits)
    return f'| mixed set {parts} - no per-unit price'


def rows(x, selected):
    out = []
    for n in phone_ui.text_nodes(x):
        txt = n.text.strip()
        if not (2 <= len(txt) <= 80):
            continue
        if txt in ('Select specs', 'OK') or txt in selected:
            continue
        if re.match(r'^(Est S\$|\(¥|Style \(|Selected:|[\d.,]+$)', txt):
            continue
        if re.search(r'(折|即将恢复|满\d|New Buyer|Almost Gone|Hurry)', txt):
            continue
        if n.y1 < 800 or n.y1 > OK_TOP:
            continue
        if not re.search(r'[A-Za-z\u4e00-\u9fff]', txt) or len(txt) > 80:
            continue
        out.append((n.y1, txt))
    seen, res = set(), []
    for y, txt in sorted(out):
        if txt in seen:
            continue
        seen.add(txt)
        res.append(txt)
    return res


def main(argv):
    if not argv or argv[0] == 'help':
        print(__doc__)
        return 0
    cmd = argv[0]
    x = xml()
    if cmd == 'list':
        p, y, s = state(x)
        print(f'PRICE {p} {y} | {s}')
        u = unit_price(s, p)
        if u:
            print('UNIT ', u)
        for r in rows(x, [s.replace('Selected: ', '')]):
            print(' -', r)
        return 0
    if cmd == 'tap':
        want = ' '.join(argv[1:])
        xy = find(want, x)
        if not xy:
            print('NOT FOUND:', want)
            return 1
        if xy[1] > OK_TOP:
            print(f'REFUSED: "{want}" sits at y={xy[1]}, that is the OK/checkout bar')
            return 1
        phone_ui.tap_xy(xy[0], xy[1])
        try:
            x = phone_ui.wait_changed(x, timeout=phone_ui.DEFAULT_WAIT,
                                      step=f'SKU row {want!r} re-price')
        except phone_ui.UiTimeout:
            print(f'NOCHANGE {want} (sheet did not re-price: the tap missed - do not quote this)')
            return 1
        p, y, s = state(x)
        print(f'tap {xy} {want}\nPRICE {p} {y} | {s}')
        u = unit_price(s, p)
        if u:
            print('UNIT ', u)
        return 0
    if cmd == 'scroll':
        direction = argv[1] if len(argv) > 1 else 'down'
        n = int(argv[2]) if len(argv) > 2 else 1
        swipe_args = ((540, 1950, 540, 1450, 500) if direction == 'down'
                      else (540, 1400, 540, 1900, 500))
        for _ in range(n):
            r = phone_ui.scroll_and_wait(x, step=f'SKU sheet scroll {direction}',
                                         swipe_args=swipe_args)
            if not r.changed:
                print(f'END sheet stopped scrolling {direction}')
                break
            x = r.xml
        p, y, s = state(x)
        print(f'scrolled {direction} x{n}\nPRICE {p} {y} | {s}')
        return 0
    print('unknown command')
    return 2


if __name__ == '__main__':
    raise SystemExit(main(sys.argv[1:]))
