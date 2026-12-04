#!/usr/bin/env python3
"""Copy the share link off the PDP that is currently on screen and read the ps= token back.

Why a script: PDD's clipboard cannot be read from the shell on this build (`cmd clipboard
get-text` is unimplemented, `dumpsys clipboard` is empty), so the only way to see the token is
to paste it into the app's own search field and dump the screen. Pasting over an existing query
concatenates and mangles the token, so this walks back to HomeActivity, taps the empty
`Search for items you want` field, pastes with keyevent 279, and reads the field back.

    python3 pdd_link.py            # current PDP -> link, 307 target, goods_id, snapshot, short link
    python3 pdd_link.py --no-short # skip the is.gd step
    python3 pdd_link.py --no-resolve

Prints `LINK https://mobile.yangkeduo.com/goods1.html?ps=XXXX`, then (unless --no-resolve) the 307
`TARGET`, `GOODS_ID` and `SNAPSHOT_CENTS`, then (unless --no-short) `SHORT https://is.gd/...` and
`SHORT_OK` or `SHORT_BROKEN`. The short link is followed through both hops (is.gd 301s to the ps=
link, which 307s to goods_id=), and it is OK only when it lands on the same goods_id and snapshot.
"""
import argparse
import os
import re
import subprocess
import sys
import urllib.parse

sys.path.insert(0, os.environ.get('PHONE_UI_DIR') or os.path.expanduser('~/.hermes/skills/phone/scripts'))
import phone_ui as u  # noqa: E402

SHARE_RE = r'^(分享|Share)$'
COPY_RE = r'^(Copy Link|复制链接|复制链接给好友)$'
SEARCH_FIELD_RE = r'^(Search for items you want|搜索你想要的商品)$'
TOKEN_RE = r'https://mobile\.yangkeduo\.com/goods\d?\.html\?ps=[A-Za-z0-9]+'
# PDD's home screen is HomeActivity on current builds; MainFrameActivity is the older name.
# Matching only the old one walked the 6 Back presses past home and failed on a home screen.
HOME_RE = r'pinduoduo.*(HomeActivity|MainFrameActivity)'


def home():
    """Walk back until PDD's home screen is focused, then dump."""
    for _ in range(6):
        f = u.focus()
        if re.search(HOME_RE, f):
            return f
        u.back()
        try:
            u.wait_focus('-', change_from=f, timeout=3)
        except Exception:
            pass
    raise SystemExit('FAILED: could not get back to PDD home (HomeActivity/MainFrameActivity)')


def copy_link():
    x = u.dump()
    n = u.find(SHARE_RE, xml=x)
    if not n:
        raise SystemExit('FAILED: no 分享/Share node on this screen (not a PDP?)')
    u.tap_xy(n.cx, n.cy)
    u.wait_for(COPY_RE, timeout=8, step='share sheet with Copy Link')
    u.tap_text(COPY_RE, step='tap Copy Link')
    u.wait_gone(COPY_RE, timeout=8, step='share sheet closes')


def read_clipboard():
    home()
    u.tap_text(SEARCH_FIELD_RE, step='tap the empty search field')
    u.wait_keyboard(True, timeout=6, step='search field keyboard')
    before = u.dump()
    u.key(279)                      # KEYCODE_PASTE
    try:
        u.wait_changed(before, timeout=6, step='pasted text appears')
    except Exception:
        pass
    x = u.dump()
    m = re.search(TOKEN_RE, x)
    if not m:
        # some nodes put it in content-desc; re-scan the raw xml
        m = re.search(r'goods\d?\.html\?ps=[A-Za-z0-9]+', x)
        if not m:
            raise SystemExit('FAILED: no ps= token in the search field after paste')
        return 'https://mobile.yangkeduo.com/' + m.group(0)
    return m.group(0)


UA = 'Mozilla/5.0 (Linux; Android 12)'


def curl(*args):
    r = subprocess.run(['curl', '-sS', '--max-time', '40', '-A', UA, *args],
                       capture_output=True, text=True, timeout=45)
    return r.stdout.strip()


def resolve(link):
    """One hop: the ps= link 307s to the goods page."""
    return curl('-o', '/dev/null', '-w', '%{redirect_url}', link)


def ids(url):
    gid = re.search(r'goods_id=(\d+)', url)
    snap = re.search(r'_oak_share_snapshot_num=(\d+)', url)
    return (gid.group(1) if gid else None), (snap.group(1) if snap else None)


def shorten(link):
    short = curl('https://is.gd/create.php?format=simple&url=' + urllib.parse.quote(link, safe=''))
    return short if re.fullmatch(r'https://is\.gd/\w+', short) else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--no-resolve', action='store_true')
    ap.add_argument('--no-short', action='store_true')
    a = ap.parse_args()
    copy_link()
    link = read_clipboard()
    print('LINK', link)
    if a.no_resolve:
        return
    tgt = resolve(link)
    print('TARGET', tgt)
    gid, snap = ids(tgt)
    print('GOODS_ID', gid or '?')
    print('SNAPSHOT_CENTS', snap or '?')
    if not gid:
        print('WARNING: link did not resolve to a goods_id (dirty paste?) - not shortening it')
        return
    if a.no_short:
        return
    short = shorten(link)
    if not short:
        print('SHORT_BROKEN is.gd did not return a short link')
        return
    print('SHORT', short)
    end = curl('-L', '--max-redirs', '5', '-o', '/dev/null', '-w', '%{url_effective}', short)
    if ids(end) == (gid, snap):
        print('SHORT_OK same goods_id and snapshot')
    else:
        print('SHORT_BROKEN lands on', end or '?')


if __name__ == '__main__':
    main()
