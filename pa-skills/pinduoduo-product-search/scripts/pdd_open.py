#!/usr/bin/env python3
"""Open a known listing by TITLE from a search query, then prove the PDP is up.

Why: the results grid reshuffles on every identical search and 价格 sort is block-ordered, so a
card captured minutes ago is very often not on screen 1 any more. Hunting it by remembered y
coordinates lands on the wrong card; hunting it by title text does not.

    python3 pdd_open.py "<search term>" "<title regex>" [--sort-price] [--screens 6]
    python3 pdd_open.py "<search term>" "<title regex>" --brand
    python3 pdd_open.py --goods-id <n>     # re-open a listing you already resolved (pdd_link.py's GOODS_ID)

Steps: back out to PDD's home (HomeActivity / MainFrameActivity) -> deeplink the search -> (--brand
taps the Brand toggle by its own bounds and waits for the chip) -> (--sort-price taps 价格/Price) -> scan screens with
scroll_and_wait until a node whose text matches the title regex is found -> tap it -> wait for the
share icon / buy bar that only a PDP has. Prints OPEN <title> and the screen it was on.
"""
import argparse
import os
import re
import sys
import urllib.parse

sys.path.insert(0, os.environ.get('PHONE_UI_DIR') or os.path.expanduser('~/.hermes/skills/phone/scripts'))
import phone_ui as u  # noqa: E402

SHARE_RE = r'^(分享|Share)$'
HOME_RE = r'pinduoduo.*(HomeActivity|MainFrameActivity)'   # current builds / older builds


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('term', nargs='?')
    ap.add_argument('title', nargs='?')
    ap.add_argument('--goods-id', type=int, help='open this listing directly, no search')
    ap.add_argument('--brand', action='store_true')
    ap.add_argument('--sort-price', action='store_true')
    ap.add_argument('--screens', type=int, default=6)
    a = ap.parse_args()
    if a.goods_id is None and not (a.term and a.title):
        ap.error('give a search term and a title regex, or --goods-id')

    for _ in range(6):
        f = u.focus()
        if re.search(HOME_RE, f):
            break
        u.back()
        try:
            u.wait_focus('-', change_from=f, timeout=3)
        except Exception:
            pass

    if a.goods_id is not None:
        # The grid reshuffles on every search, so a listing already identified is re-opened by id.
        u.start(f'pinduoduo://com.xunmeng.pinduoduo/goods.html?goods_id={a.goods_id}')
        u.wait_for(SHARE_RE, timeout=15, step='PDP share icon')
        print(f'OPEN goods_id={a.goods_id}')
        return

    u.start('pinduoduo://com.xunmeng.pinduoduo/search_result.html?search_key='
            + urllib.parse.quote(a.term))
    # Some queries come back without the Brand toggle (a narrower term renders only
    # Relevance/Price/Sales/Filter); the price markers are the layout-independent proof that a
    # results grid is up, so wait for either rather than failing the whole open.
    def results_up(t):
        # A results GRID is proven by the sort chip row and the absence of the suggestions
        # affordances: the search-suggestion page also renders product cards with Est. S$ markers,
        # so a price marker alone taps the search field and never opens a PDP.
        try:
            u.wait_for(r'^(Relevance|Sales|综合|销量)$', timeout=t, step='sort chip row')
        except Exception:
            return False
        x = u.dump()
        if u.find(r'^(Clear recent searches|清除搜索)$', xml=x):
            return False
        return True

    if not results_up(8):
        # A mixed CJK/ASCII term with a space can land on the SEARCH SUGGESTIONS page instead of
        # the grid (the deeplink fills the field but does not submit it). Enter submits it.
        print('NOTE: landed on the search-entry page; submitting the field with Enter')
        x = u.dump()
        f = u.find(re.escape(a.term), xml=x) or u.find(r'^(Search|搜索)$', xml=x)
        if f:
            u.tap_xy(f.cx, f.cy)
        u.key(66)
        if not results_up(12):
            raise SystemExit(f'FAILED: no results grid for {a.term!r}')
    if a.brand:
        u.tap_text(r'^(Brand|品牌)$', step='Brand toggle')
        u.wait_for(r'Branded products prioritized', timeout=12, step='brand chip')
    if a.sort_price:
        before = u.dump()
        u.tap_text(r'^(Price|价格)$', step='price sort')
        try:
            u.wait_changed(before, timeout=8, step='grid re-sorts')
        except Exception:
            print('NOTE: grid did not visibly re-sort on the Price tap (already sorted?)')

    xml = u.dump()
    for screen in range(a.screens):
        # min_y skips the search bar row: the query text sits at y~148 and matches a title
        # regex, so tapping it re-opens the suggestion page instead of a product card.
        n = u.find(a.title, xml=xml, min_y=330)
        if n:
            u.tap_xy(n.cx, n.cy)
            u.wait_for(SHARE_RE, timeout=15, step='PDP share icon')
            print(f'OPEN screen={screen} title={n.label[:90]!r}')
            return
        r = u.scroll_and_wait(xml, step=f"scan screen {screen + 1}")
        if not r.changed:
            break
        xml = r.xml
    raise SystemExit(f'FAILED: no card matching {a.title!r} in {a.screens} screens of {a.term!r}')


if __name__ == '__main__':
    main()
