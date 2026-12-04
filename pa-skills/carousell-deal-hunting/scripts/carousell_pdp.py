#!/usr/bin/env python3
"""Read one Carousell listing page into a structured result, optionally opening it from the results first.

    python3 carousell_pdp.py --open '<title regex>' [--scroll 3]   # from a results screen: open, then read
    python3 carousell_pdp.py                                       # read the listing page that is up now
    python3 carousell_pdp.py --xml page1.xml --xml page2.xml       # offline, from saved screens

Prints TITLE, PRICE, CONDITION / TYPE / CATEGORY, TAGS, STATUS (available or RESERVED), SELLER with
rating, reviews, years on Carousell and the Professional badge, MEETUP, a one-line DESCRIPTION, and WARN
lines for phrases that change the deal: per-stick pricing, barebone, iCloud lock, battery cycles, "not for
sale" and the like. The seller box ("About this seller") is on the listing page itself, so no profile
visit is needed.

The page scrolls; reading stops at the seller box or when the "similar listings" grid starts (it reuses
the result-card ids, which is why results are only read in the results window). Ads (`ad_container`,
`rv_partner_ads`) are skipped.
"""
import argparse
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import carousell_ui as cu  # noqa: E402

phone_ui = cu.phone_ui
SWIPE = (540, 1800, 540, 700, 500)
SKIP = {'card_product', 'ad_container', 'rv_partner_ads', 'compose_bottom_bar', 'toolbar', 'rvPreview'}
WARN = [
    (r'\b(each|per (stick|piece|pc|unit)|price is for (one|1|each))\b', 'per-stick or per-unit price'),
    (r'\b(barebone|bare bone|no ram|without ram|ram not included|no ssd|without ssd|no os)\b', 'barebone or missing parts'),
    (r'\b(icloud|activation lock|mdm|apple id)\b', 'iCloud / activation lock mentioned'),
    (r'\b(cycle count|cycles?\b|battery health|\d{2}% battery)', 'battery cycles or health stated: check them'),
    (r'\b(not for sale|nfs|just sharing|price check)\b', 'not for sale'),
    (r'\b(wtb|want to buy|looking to buy|we buy|buying)\b', 'a buyer, not a seller'),
    (r'\b(faulty|spoil|spoilt|defect|for parts|not working|dead|cracked|screen replaced|no display)\b', 'fault or repair'),
    (r'\b(no charger|without charger|charger not included)\b', 'no charger'),
    (r'\b(sold|reserved)\b', 'description says sold or reserved'),
    (r'\b(\d{1,2}\s*/\s*\d{1,2}\s*gb|clearance|assorted|various|mix)\b', 'several variants: the card shows the cheapest'),
]


def _nodes(xml):
    """(rid, text, desc) in document order, outside cards, ads and fixed bars."""
    root = cu._root(xml)
    out = []

    def walk(e):
        r = cu._rid(e)
        if r in SKIP:
            return
        t, d = (e.get('text') or '').strip(), (e.get('content-desc') or '').strip()
        if t or d:
            out.append((r, t, d))
        for ch in e:
            walk(ch)
    if root is not None:
        walk(root)
    return out


def parse(xmls):
    p = {'title': '', 'price': '', 'details': {}, 'tags': [], 'description': '', 'meetup': '', 'age': '',
         'reserved': False, 'seller': '', 'rating': '', 'reviews': '', 'tenure': '', 'professional': False,
         'seller_box': False}
    for xml in xmls:
        ns = _nodes(xml)
        header = None
        after_desc = after_seller = False
        for i, (r, t, d) in enumerate(ns):
            if r == 'tvServiceTag' and t not in p['tags']:
                p['tags'].append(t)
            elif r == 'tvInfo':
                after_desc = t == 'Description'
                if t in ('Details', 'Description'):
                    continue
                if re.match(r'^S\$', t) and not p['price']:
                    p['price'] = t
                elif not p['title'] and not re.match(r'^S\$', t):
                    p['title'] = t
            elif r == 'tvHeader':
                header = t
            elif r == 'tvLinkText' and header:
                p['details'].setdefault(header, t)
                header = None
            elif after_desc and not r and t and not p['description']:
                p['description'] = t
                after_desc = False
            elif t.startswith('Meet-up:') and not p['meetup']:
                p['meetup'] = t[len('Meet-up:'):].strip()
            elif t == 'Reserved':
                p['reserved'] = True
            elif r == 'text_caption' and t == 'About this seller':
                after_seller = p['seller_box'] = True
            elif after_seller:
                if d == 'Seller profile icon' and i + 1 < len(ns) and not p['seller']:
                    p['seller'] = ns[i + 1][1]
                elif t == 'Professional Seller':
                    p['professional'] = True
                elif re.match(r'^\d(\.\d)?$', t) and not p['rating']:
                    p['rating'] = t
                elif re.match(r'^[\d,]+ reviews?$', t) and not p['reviews']:
                    p['reviews'] = t.split()[0]
                elif re.match(r'^\d+ (years?|months?|weeks?|days?)$', t) and not p['tenure']:
                    p['tenure'] = t
                elif re.match(r'^No reviews', t, re.I):
                    p['reviews'] = p['reviews'] or '0'
            m = re.search(r'\b(\d+|an?) (minute|hour|day|week|month|year)s? ago\b', t)
            if m and not p['age'] and r != 'text_above_fold':
                p['age'] = m.group(0)
    return p


def warnings(p):
    text = ' '.join((p['title'], p['description'])).lower()
    return [why for rx, why in WARN if re.search(rx, text, re.I)]


def report(p):
    det = ' | '.join(f'{k.upper()} {v}' for k, v in p['details'].items())
    print(f"TITLE {p['title']}")
    print(f"PRICE {p['price']}")
    if det:
        print(det)
    print(f"TAGS {', '.join(p['tags']) or '-'}")
    print(f"AGE {p['age'] or '? (not on the page: use the card age)'}")
    print(f"STATUS {'RESERVED (not buyable: evidence only, never a pick)' if p['reserved'] else 'available'}")
    if p['seller_box']:
        print(f"SELLER {p['seller'] or '?'}  rating={p['rating'] or '-'} reviews={p['reviews'] or '0'} "
              f"on_carousell={p['tenure'] or '?'} professional={'yes' if p['professional'] else 'no'}")
    else:
        print('SELLER ? (the seller box was not reached)')
    print(f"MEETUP {p['meetup'] or '-'}")
    print('DESCRIPTION ' + re.sub(r'\s*\n\s*', ' / ', p['description'])[:700])
    for w in warnings(p):
        print(f'WARN {w}')


def open_card(pattern, scrolls=0):
    if not cu.on(cu.RESULTS):
        raise phone_ui.UiTimeout(f'carousell pdp: not on a results screen ({cu.focus()})')
    rx = re.compile(pattern, re.I)
    xml = cu.read()
    for s in range(scrolls + 1):
        root = cu._root(xml)
        for e in (root.iter('node') if root is not None else ()):
            if cu._rid(e) == 'text_attribute_1' and rx.search(e.get('text') or ''):
                x1, y1, x2, y2 = cu._box(e)
                print(f"OPEN {e.get('text')}")
                phone_ui.tap_xy((x1 + x2) // 2, (y1 + y2) // 2)
                phone_ui.wait_focus(cu.LISTING, timeout=10, step=f'carousell pdp: open {pattern!r}')
                return
        if s == scrolls:
            break
        r = phone_ui.scroll_and_wait(xml, step=f'carousell pdp: find {pattern!r}', swipe_args=SWIPE)
        if not r.changed:
            break
        xml = r.xml
    raise phone_ui.UiTimeout(f'carousell pdp: no card titled like {pattern!r}')


def read_page(max_screens=7):
    if not cu.on(cu.LISTING):
        raise phone_ui.UiTimeout(f'carousell pdp: not on a listing page ({cu.focus()})')
    xmls = [cu.read()]
    for _ in range(max_screens - 1):
        p = parse(xmls)
        if p['seller_box'] and p['rating'] or 'card_product' in xmls[-1]:
            break
        r = phone_ui.scroll_and_wait(xmls[-1], step='carousell pdp: scroll the listing', swipe_args=SWIPE)
        if not r.changed:
            break
        xmls.append(r.xml)
    return parse(xmls)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--open', help='title regex of the result card to open first')
    ap.add_argument('--scroll', type=int, default=0, help='results screens to scroll looking for it')
    ap.add_argument('--xml', action='append', help='read saved screens instead of the phone')
    a = ap.parse_args()
    try:
        if a.xml:
            p = parse([open(f, encoding='utf-8').read() for f in a.xml])
        else:
            if a.open:
                open_card(a.open, a.scroll)
            p = read_page()
    except phone_ui.PhoneUIError as e:
        print(f'PDP FAILED: {e}', file=sys.stderr)
        return 1
    report(p)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
