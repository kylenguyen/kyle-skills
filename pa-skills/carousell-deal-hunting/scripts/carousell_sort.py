#!/usr/bin/env python3
"""Set Carousell's result sort through the Filter sheet, from a results screen.

    python3 carousell_sort.py recent     # newest first: what a sweep uses
    python3 carousell_sort.py best       # back to Best Match, the app's default
    python3 carousell_sort.py status     # print the current sort, change nothing

Prints `SORT <name> (was <old>)`, or `SORT <name> unchanged`. Search links ignore sort parameters, so
this sheet is the only way, and the choice PERSISTS: later searches, by link or typed, even after the app
is cleared, keep it. A sweep sets Recent once and must put Best Match back when it ends, or every later
Carousell use (Kyle's chats included) inherits newest-first.

The sheet ("Filter and Sort", FilterActivity) marks the chosen chip selected=true, and each chip's
content-desc is its sort id (Best Match 1, Recent 3, High-Low 5, Low-High 4, Nearby 6). The bottom
button reads "See filtered results" until something changes, then "Apply" (rid btn_filter either way).
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import carousell_ui as cu  # noqa: E402

phone_ui = cu.phone_ui


def open_sheet():
    if not cu.on(cu.RESULTS):
        raise phone_ui.UiTimeout(f'carousell sort: not on a results screen ({cu.focus()})')
    n = phone_ui.find_rid(r'filter_button$', xml=cu.read())
    if n is None:
        raise phone_ui.UiTimeout('carousell sort: no Filter button on the results screen')
    phone_ui.tap_xy(n.cx, n.cy)
    phone_ui.wait_focus(cu.FILTER, timeout=8, step='carousell sort: Filter sheet')
    phone_ui.wait_for_rid(r'btn_filter$', timeout=8, step='carousell sort: Filter sheet drawn')
    return cu.read()


def close_unchanged():
    """Leave the sheet without applying (nothing changed, so nothing is lost)."""
    phone_ui.back()
    phone_ui.wait_focus(cu.RESULTS, timeout=6, step='carousell sort: back to results')


def set_sort(name):
    """Returns (old, new). Raises UiTimeout naming the step that did not happen."""
    xml = open_sheet()
    old = cu.selected_sort(xml)
    if old == name:
        close_unchanged()
        return old, name
    xy = cu.sort_chip(xml, name)
    if xy is None:
        raise phone_ui.UiTimeout(f'carousell sort: no {name!r} chip in the sheet')
    phone_ui.tap_xy(*xy)
    for _ in range(12):                       # each loop is one screen read (~2.5 s)
        xml = cu.read()
        if cu.selected_sort(xml) == name:
            break
    else:
        raise phone_ui.UiTimeout(f'carousell sort: {name!r} never showed as selected')
    btn = phone_ui.find_rid(r'btn_filter$', xml=xml)
    phone_ui.tap_xy(btn.cx, btn.cy)
    phone_ui.wait_focus(cu.RESULTS, timeout=10, step='carousell sort: results after Apply')
    return old, name


def status():
    xml = open_sheet()
    cur = cu.selected_sort(xml)
    close_unchanged()
    return cur


def main():
    if len(sys.argv) != 2 or sys.argv[1] not in ('recent', 'best', 'status'):
        print('usage: carousell_sort.py recent|best|status', file=sys.stderr)
        return 2
    try:
        if sys.argv[1] == 'status':
            print(f'SORT {status()}')
            return 0
        old, new = set_sort(sys.argv[1])
    except phone_ui.PhoneUIError as e:
        print(f'SORT FAILED: {e}', file=sys.stderr)
        return 1
    print(f'SORT {new} unchanged' if old == new else f'SORT {new} (was {old})')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
