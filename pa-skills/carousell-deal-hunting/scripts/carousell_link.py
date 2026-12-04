#!/usr/bin/env python3
"""Copy the share link of the Carousell listing page that is up now.

    python3 carousell_link.py              # prints LINK https://carousell.app.link/XXXX
    python3 carousell_link.py --resolve    # also RESOLVED <the listing URL it redirects to>, for the log

Share (menu_share_listing) -> Copy Link puts "Check out '<title>' ... https://carousell.app.link/XXXX" on
the clipboard. Android 13 has no shell command to read the clipboard, and the MIUI share sheet ("Others")
shows no text preview, so the link is read by pasting it into the results screen's search field
(keyevent 279) and reading the field back.

Editing that field empties the results grid (hint "Search Carousell", no cards), so the script then opens the
same search again by link (~5 s; the sort persists in the app) and ends on those results, ready for the next
`carousell_pdp.py --open`. When Back does not lead to a results screen (the listing was opened by link, or the
grid was already blank), it lands on one by searching the listing's title. ~25 s, so only for listings that go
in the report. Quote the short link; never a search page.
"""
import argparse
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import carousell_pdp  # noqa: E402
import carousell_search  # noqa: E402
import carousell_ui as cu  # noqa: E402

phone_ui = cu.phone_ui
LINK = re.compile(r'https://carousell\.app\.link/[A-Za-z0-9_-]+')
HINT = re.compile(r'^\s*(search carousell.*)?$', re.I)     # an empty field shows its hint as its text


def clear_field():
    phone_ui.adb('shell', 'input', 'keycombination', '113', '29')   # CTRL+A
    phone_ui.key(67)                                                # DEL


def title_query(title, words=5):
    """A search that finds the listing again: the first few words of its title."""
    w = re.findall(r'[A-Za-z0-9][A-Za-z0-9.+-]*', title or '')
    return ' '.join(w[:words]).lower() or 'carousell'


def field_query():
    """The query the results screen shows, or None if it is not a results screen with a query."""
    if not cu.on(cu.RESULTS):
        return None
    f = phone_ui.find_rid(cu.FIELD_RID, xml=cu.read())
    return None if f is None or HINT.match(f.text or '') else f.text.strip()


def land(query, why):
    """Open `query` by search link; raise if no results screen comes up."""
    state, _ = carousell_search.by_link(query)
    if not state:
        raise phone_ui.UiTimeout(f'carousell link: {why}: no results screen for {query!r} ({cu.focus()})')


def copy_link():
    """(link, query): copy the share link of the listing that is up, read it, and end on `query`'s results."""
    if not cu.on(cu.LISTING):
        raise phone_ui.UiTimeout(f'carousell link: not on a listing page ({cu.focus()})')
    xml = cu.read()
    title = carousell_pdp.parse([xml])['title']
    n = phone_ui.find_rid(r'menu_share_listing$', xml=xml)
    if n is None:
        raise phone_ui.UiTimeout('carousell link: no Share button on the listing page')
    phone_ui.tap_xy(n.cx, n.cy)
    phone_ui.wait_focus(cu.SHARE, timeout=8, step='carousell link: share sheet')
    phone_ui.tap_text(r'^Copy Link$', timeout=8, step='carousell link: Copy Link')
    # Copy Link leaves the share sheet up: Back to the listing, Back to the results it was opened from.
    cu.results_back(limit=4)
    query = field_query()
    if query is None:
        query = title_query(title)
        print(f'NOTE no results screen behind the listing; searching {query!r} to paste the link', file=sys.stderr)
        land(query, 'paste target')
    f = phone_ui.wait_for_rid(cu.FIELD_RID, timeout=8, step='carousell link: search field')
    phone_ui.tap_xy(f.cx, f.cy)
    phone_ui.wait_keyboard(shown=True, timeout=5, step='carousell link: keyboard')
    clear_field()
    phone_ui.clipboard_paste()
    text = ''
    for _ in range(4):                                  # each loop is one screen read
        f = phone_ui.find_rid(cu.FIELD_RID, xml=cu.read())
        text = f.text if f is not None else ''
        if LINK.search(text):
            break
    clear_field()
    phone_ui.back()                                     # keyboard down
    m = LINK.search(text)
    try:
        land(query, 'restoring the results')            # the edit emptied the grid: put the search back
    except phone_ui.PhoneUIError as e:
        if not m:
            raise
        print(f'WARN {e}', file=sys.stderr)             # the link is what matters; say the screen is off
    if not m:
        raise phone_ui.UiTimeout(f'carousell link: the pasted text holds no app.link URL ({text[:80]!r})')
    return m.group(0), query


def resolve(url):
    p = subprocess.run(['curl', '-sS', '-o', '/dev/null', '-m', '15', '-w', '%{redirect_url}', url],
                       capture_output=True, text=True)
    return p.stdout.strip() or None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--resolve', action='store_true', help='follow the short link once (curl) and print where it goes')
    a = ap.parse_args()
    try:
        url, query = copy_link()
    except phone_ui.PhoneUIError as e:
        print(f'LINK FAILED: {e}', file=sys.stderr)
        return 1
    print(f'LINK {url}')
    print(f"RESULTS '{query}'")
    if a.resolve:
        print(f'RESOLVED {resolve(url) or "?"}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
