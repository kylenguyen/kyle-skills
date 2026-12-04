#!/usr/bin/env python3
"""Land on Carousell's results for a query, by search link first and by typing if the link fails.

    python3 carousell_search.py "mini pc"            # prints SEARCH ok|empty <how> <seconds> and FIELD='...'
    python3 carousell_search.py "mini pc" --typed    # skip the link (for a build that stops honouring it)
    python3 carousell_search.py "mini pc" --save F   # also write the results screen's XML to F

The link (`am start -W --activity-clear-task -p <pkg> -d https://www.carousell.sg/search/<q>`) reaches the
results in ~5-7 s; typing takes 10-14 s because the IME drops characters unless each gets 0.1 s. The
clear-task flag matters: a link fired at a running results screen is otherwise swallowed and the old grid
reads as the new query. The link ignores sort and price parameters: sort is the Filter sheet's job
(carousell_sort.py), price is filtered in code.

Either way the search is proved, not assumed: the results window has the focus, the search field holds the
query, and a card or an explicit "did not match" is on screen. Exit 0 with results or a proven empty search,
1 when neither path landed.
"""
import argparse
import os
import sys
import time
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import carousell_ui as cu  # noqa: E402

phone_ui = cu.phone_ui
NO_RESULTS = r'(did not match any listings|no (results|listings)|nothing found|0 results)'


def landed(q, timeout=15):
    """Wait for the results window showing `q`; return ('ok'|'empty', xml) or (None, xml)."""
    deadline = time.time() + timeout
    xml = ''
    while time.time() < deadline:
        cu.dismiss_highlight()
        if cu.on(cu.RESULTS):
            xml = cu.read()
            field = phone_ui.find_rid(cu.FIELD_RID, xml=xml)
            if field is not None and field.text.strip().lower() == q.strip().lower():
                if cu.cards(xml):
                    return 'ok', xml
                if phone_ui.find(NO_RESULTS, xml=xml) is not None:
                    return 'empty', xml
        time.sleep(phone_ui.POLL)  # poll gap; the reads above are the signal
    return None, xml


def by_link(q):
    phone_ui.start(cu.SEARCH_URL + urllib.parse.quote(q, safe=''), package=cu.PKG, clear_task=True, wait=True)
    return landed(q)


def type_query(q, per_char=0.1):
    for ch in q:
        phone_ui.input_text('%s' if ch == ' ' else ch)
        time.sleep(per_char)       # the IME drops characters when the phone is busy; read back below


def by_typing(q):
    """The old path: open the app, tap the field by resource-id, clear, type, read back, Enter."""
    if cu.PKG not in cu.focus():
        phone_ui.open_app(cu.PKG)
        phone_ui.wait_focus(cu.PKG, timeout=10, step='carousell: app in front')
    cu.dismiss_highlight()
    n = phone_ui.wait_for_rid(cu.FIELD_RID, timeout=8, step=f'carousell: search field for {q!r}')
    phone_ui.tap_xy(n.cx, n.cy)
    phone_ui.wait_keyboard(shown=True, timeout=5, step=f'carousell: keyboard for {q!r}')
    got = None
    for _ in (1, 2):
        phone_ui.adb('shell', 'input', 'keycombination', '113', '29')   # CTRL+A
        phone_ui.key(67)                                                # DEL
        type_query(q)
        f = phone_ui.find_rid(cu.FIELD_RID, xml=cu.read())
        got = f.text if f is not None else None
        if got == q:
            break
    if got != q:
        raise phone_ui.UiTimeout(f'carousell: field holds {got!r} instead of {q!r} after two attempts')
    phone_ui.key(66)                                                    # Enter
    return landed(q)


def search(q, typed=False):
    """('ok'|'empty', how, xml). Raises UiTimeout when neither path lands."""
    if not typed:
        state, xml = by_link(q)
        if state:
            return state, 'link', xml
        print(f'LINK MISSED {q!r} (focus {cu.focus()}); typing instead', file=sys.stderr)
    state, xml = by_typing(q)
    if state:
        return state, 'typed', xml
    raise phone_ui.UiTimeout(f'carousell: no results screen for {q!r} by link or typing')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('query')
    ap.add_argument('--typed', action='store_true', help='type the query instead of opening a search link')
    ap.add_argument('--save', help='write the results screen XML here')
    a = ap.parse_args()
    t0 = time.time()
    try:
        state, how, xml = search(a.query, typed=a.typed)
    except phone_ui.PhoneUIError as e:
        print(f'SEARCH FAILED {a.query!r}: {e}', file=sys.stderr)
        return 1
    if a.save:
        with open(a.save, 'w') as f:
            f.write(xml)
    print(f'SEARCH {state} {how} {time.time() - t0:.1f}s')
    print(f"FIELD='{a.query}'")
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
