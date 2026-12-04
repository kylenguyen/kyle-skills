# A fake adb that plays the Carousell app for install-test.sh: a search link opens results screen 1 (holding
# the query), a swipe moves to screen 2, the Filter button opens the sheet, a sort chip tap selects it and the
# sheet's bottom button applies it; Back closes the sheet. On the listing page (screen "listing"), Share opens the
# share sheet, Copy Link fills the clipboard, Back goes share -> listing -> results; on the results, a tap on the
# search field raises the keyboard, CTRL+A/DEL empty the field, and paste (keyevent 279) puts the clipboard in it. State lives in files under $CS_STATE, every call is
# logged to $CS_LOG, screens come from $CS_FIX/carousell-*.xml. All titles and sellers in them are made up.
import os
import re
import sys
import urllib.parse

st, fix = os.environ['CS_STATE'], os.environ['CS_FIX']
args = sys.argv[1:]
if args[:1] == ['-d']:
    args = args[1:]
cmd = ' '.join(args)
with open(os.environ['CS_LOG'], 'a') as f:
    f.write(cmd + '\n')


def get(k, d=''):
    try:
        return open(os.path.join(st, k)).read()
    except OSError:
        return d


def put(k, v):
    with open(os.path.join(st, k), 'w') as f:
        f.write(v)


screen = get('screen', 'home')
pkg = 'com.thecarousell.Carousell'
act = {'home': 'com.miui.home/.launcher.Launcher', 'filter': pkg + '/' + pkg + '.screens.filter.FilterActivity',
       'listing': pkg + '/' + pkg + '.screens.listing.details.ListingDetailsActivity',
       'share': pkg + '/com.thecarousell.feature.share.custom_share.CustomShareActivity'}
SHARE_XML = ('<?xml version="1.0" ?><hierarchy rotation="0"><node index="0" text="Copy Link" resource-id="" '
             'class="android.widget.TextView" package="%s" content-desc="" selected="false" bounds="[300,1700][500,1800]" />'
             '</hierarchy>' % pkg)
chips = {'1': (44, 394, 416, 505), '3': (460, 394, 725, 505), '5': (44, 549, 597, 660), '4': (44, 704, 597, 815)}
if cmd == 'shell dumpsys window':
    print('  mCurrentFocus=Window{1 u0 %s}' % act.get(screen, pkg + '/' + pkg + '.screens.product.browse.BrowseActivity'))
elif cmd.startswith('shell am start'):
    m = re.search(r"-d '?https://www\.carousell\.sg/search/([^' ]+)", cmd)
    put('query', urllib.parse.unquote(m.group(1)))
    put('field', get('query'))
    put('screen', 'results1')
elif cmd == 'exec-out uiautomator dump /dev/tty':
    if screen.startswith('results'):
        x = open(os.path.join(fix, 'carousell-results-%s.xml' % screen[-1])).read()
        sys.stdout.write(x.replace('@QUERY@', get('field', get('query'))))
    elif screen == 'listing':
        sys.stdout.write(open(os.path.join(fix, 'carousell-listing.xml')).read())
    elif screen == 'share':
        sys.stdout.write(SHARE_XML)
    elif screen == 'filter':
        sel = get('sort', '1')
        pend = get('pending', sel)
        x = open(os.path.join(fix, 'carousell-filter.xml')).read()
        for d in '13456':
            x = x.replace('@SEL%s@' % d, 'true' if d == pend else 'false')
        sys.stdout.write(x.replace('@BUTTON@', 'Apply' if pend != sel else 'See filtered results'))
    else:
        sys.stdout.write("<?xml version='1.0' ?><hierarchy rotation=\"0\"></hierarchy>")
elif cmd == 'shell dumpsys input_method':
    print('  mInputShown=%s' % ('true' if get('kb') == '1' else 'false'))
elif cmd.startswith('shell input tap'):
    x, y = int(args[3]), int(args[4])
    if screen == 'listing' and 837 <= x <= 969 and 91 <= y <= 223:
        put('screen', 'share')
    elif screen == 'share' and 300 <= x <= 500 and 1700 <= y <= 1800:
        put('clip', "Check out 'Fake listing', available at S$60 on #Carousell: https://carousell.app.link/FakeLnk01")
    elif screen.startswith('results') and 198 <= x <= 684 and 127 <= y <= 231:
        put('kb', '1')
    elif screen.startswith('results') and 795 <= x <= 1047 and 295 <= y <= 398:
        put('screen', 'filter')
        put('pending', get('sort', '1'))
    elif screen == 'filter':
        for d, (x1, y1, x2, y2) in chips.items():
            if x1 <= x <= x2 and y1 <= y <= y2:
                put('pending', d)
        if 2061 <= y <= 2160:
            put('sort', get('pending', get('sort', '1')))
            put('screen', 'results1')
elif cmd.startswith('shell input swipe') and screen == 'results1':
    put('screen', 'results2')
elif cmd == 'shell input keyevent 4' and screen in ('filter', 'listing', 'share'):
    put('screen', {'share': 'listing'}.get(screen, 'results1'))
elif cmd == 'shell input keyevent 4' and get('kb') == '1':
    put('kb', '0')
elif cmd in ('shell input keycombination 113 29', 'shell input keyevent 67') and get('kb') == '1':
    put('field', 'Search Carousell')                   # the app shows its hint as the field's text
elif cmd == 'shell input keyevent 279' and get('kb') == '1':
    put('field', get('clip'))
elif cmd == 'shell ls /data/local/tmp/u2.jar':
    sys.exit(1)
