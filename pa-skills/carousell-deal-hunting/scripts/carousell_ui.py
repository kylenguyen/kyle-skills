#!/usr/bin/env python3
"""Shared Carousell screen knowledge for the skill's scripts: which window is which, how a result card
is laid out, how an age reads, and a screen read that survives a killed dump. No taps here except
`results_back()`.

Card layout (Carousell 2.482.6): every result is a `card_product` node holding
  text_attribute_1  title (content-desc `listing_spotlighted` on a promoted card)
  text_attribute_2  price "S$1,138"
  text_attribute_addition / text_attribute_3   condition " · Like new"
  text_user         seller name
  text_above_fold   age "17 minutes ago" (promoted cards have none)
  ivSpotlight       the promoted-listing badge
The listing page's "similar listings" reuse the same ids, so cards are only read while the results
window (BrowseActivity) has the focus.
"""
import os
import re
import sys
import time
import xml.etree.ElementTree as ET

sys.path.insert(0, os.environ.get('PHONE_UI_DIR') or os.path.expanduser('~/.hermes/skills/phone/scripts'))
import phone_ui  # noqa: E402

PKG = 'com.thecarousell.Carousell'
RESULTS = 'BrowseActivity'
LISTING = 'ListingDetailsActivity'
FILTER = 'FilterActivity'
SHARE = 'CustomShareActivity'
HIGHLIGHT = 'FeatureHighlightActivity'
FIELD_RID = 'csv_et_input'
SEARCH_URL = 'https://www.carousell.sg/search/'
SORT_IDS = {'best': '1', 'recent': '3', 'price-high': '5', 'price-low': '4', 'nearby': '6'}

AGE_RX = re.compile(r'^(over\s+)?(an?|\d+)\s*(minutes?|mins?|m|hours?|hrs?|h|days?|d|weeks?|wk|w|months?|mo|years?|yr|y)'
                    r'\s+ago$', re.I)
UNIT_DAYS = {'m': 1 / 1440, 'h': 1 / 24, 'd': 1, 'w': 7, 'mo': 30, 'y': 365}
BOUNDS = re.compile(r'\[(-?\d+),(-?\d+)\]\[(-?\d+),(-?\d+)\]')


def age_days(text):
    """Days since listing from a card or page age: "17 minutes ago", "2 days ago", "1w ago" (the app switches to
    the short form after a week), "a month ago", "over a year ago".
    None when unknown: no age, "Bumped" (an old listing moved back up), or a format not seen before.
    "over N units" counts as N+1, so it is never mistaken for fresh."""
    m = AGE_RX.match((text or '').strip())
    if not m:
        return None
    n = 1 if m.group(2).lower() in ('a', 'an') else int(m.group(2))
    if m.group(1):
        n += 1
    u = m.group(3).lower()
    unit = 'mo' if u.startswith('mo') else 'm' if u.startswith('m') else u[0]
    return round(n * UNIT_DAYS[unit], 3)


def price_value(text):
    """S$1,138 -> 1138.0; S$0.90 -> 0.9; None if no S$ amount."""
    m = re.search(r'S\$\s?([\d,]+(?:\.\d+)?)', text or '')
    return float(m.group(1).replace(',', '')) if m else None


def _root(xml):
    i = xml.find('<hierarchy')
    if i < 0:
        return None
    try:
        return ET.fromstring(xml[i:xml.rfind('</hierarchy>') + len('</hierarchy>')])
    except ET.ParseError:
        return None


def _rid(e):
    return (e.get('resource-id') or '').rsplit('/', 1)[-1]


def _box(e):
    m = BOUNDS.search(e.get('bounds') or '')
    return tuple(map(int, m.groups())) if m else (0, 0, 0, 0)


def cards(xml, query=''):
    """Result cards on one results screen, top-to-bottom then left-to-right. A card the screen cuts
    through still comes back: `top_cut` when its top is off screen (no age, and no promoted badge
    except through the title's content-desc), and with no price when its bottom is off screen."""
    root = _root(xml)
    if root is None:
        return []
    grid = next((e for e in root.iter('node') if _rid(e) == 'grid_product'), None)
    gy1 = _box(grid)[1] if grid is not None else 0
    out = []
    for e in root.iter('node'):
        if _rid(e) != 'card_product':
            continue
        c = {'q': query, 'title': '', 'price_text': '', 'cond': '', 'seller': '', 'age': '',
             'promoted': False, 'tags': []}
        for d in e.iter('node'):
            r, t = _rid(d), (d.get('text') or '').strip()
            if r == 'ivSpotlight':
                c['promoted'] = True
            elif r == 'text_attribute_1':
                c['title'] = t
                if (d.get('content-desc') or '') == 'listing_spotlighted':
                    c['promoted'] = True
            elif r == 'text_attribute_2':
                c['price_text'] = t
            elif r in ('text_attribute_addition', 'text_attribute_3') and t and not c['cond']:
                c['cond'] = t.lstrip(' ·').strip()
            elif r == 'text_user':
                c['seller'] = t
            elif r == 'text_above_fold':
                c['age'] = t
            elif r == 'iconChipListingTag' and t:
                c['tags'].append(t)
        x1, y1, x2, y2 = _box(e)
        c['price'] = price_value(c['price_text'])
        c['age_days'] = age_days(c['age'])
        c['col'] = 'L' if (x1 + x2) // 2 < 540 else 'R'
        c['top_cut'] = y1 <= gy1 and not c['age'] and not c['promoted']
        c['y'] = y1
        out.append(c)
    out.sort(key=lambda c: (c['y'], c['col']))
    return out


def card_key(c):
    """One listing, whichever query or screen found it."""
    return (re.sub(r'\s+', ' ', c.get('title') or '').strip().lower(), c.get('price'),
            (c.get('seller') or '').lower())


def selected_sort(xml):
    """The sort chip the Filter sheet shows as selected: 'best', 'recent', ... or None."""
    root = _root(xml)
    if root is None:
        return None
    for g in root.iter('node'):
        if (g.get('content-desc') or '') != 'sort_by':
            continue
        for d in g.iter('node'):
            if d is not g and d.get('selected') == 'true':
                ids = {v: k for k, v in SORT_IDS.items()}
                return ids.get(d.get('content-desc') or '', (d.get('text') or '?').lower())
    return None


def sort_chip(xml, name):
    """The Filter sheet's chip for sort `name` as a phone_ui-style (cx, cy), or None."""
    root = _root(xml)
    if root is None:
        return None
    for g in root.iter('node'):
        if (g.get('content-desc') or '') != 'sort_by':
            continue
        for d in g.iter('node'):
            if d is not g and (d.get('content-desc') or '') == SORT_IDS[name]:
                x1, y1, x2, y2 = _box(d)
                return (x1 + x2) // 2, (y1 + y2) // 2
    return None


def read(retries=2):
    """A fresh screen. A dump killed mid-way ("Killed", no XML) is transient on this phone, so it is
    retried twice after phone_ui's own retry before giving up."""
    for i in range(retries + 1):
        try:
            return phone_ui.dump()
        except phone_ui.DumpError:
            if i == retries:
                raise
            time.sleep(1)         # let the killed uiautomator process go before the next one


def focus():
    return phone_ui.focus() or ''


def on(activity, f=None):
    f = focus() if f is None else f
    return PKG in f and activity in f


def dismiss_highlight():
    """One-off "Got it" overlays fire on a first search or filter; tap them away if one is up."""
    if on(HIGHLIGHT):
        try:
            phone_ui.tap_text(r'^Got it', timeout=4, step='carousell: dismiss the feature highlight')
            phone_ui.wait_focus(HIGHLIGHT, timeout=4, change_from=focus())
        except phone_ui.UiTimeout:
            phone_ui.back()


def results_back(limit=3):
    """Back out to the results window, one press at a time, waiting for each window change."""
    for _ in range(limit):
        f = focus()
        if on(RESULTS, f):
            return True
        if PKG not in f:
            return False
        phone_ui.back()
        try:
            phone_ui.wait_focus(None, timeout=4, change_from=f)
        except phone_ui.UiTimeout:
            pass
    return on(RESULTS)
