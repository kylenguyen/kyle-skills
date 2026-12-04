#!/usr/bin/env python3
"""phone_ui.py — the one shared way every skill reads and waits on the phone's screen.

Why this file exists: every app script used to open a dump with
`adb shell uiautomator dump` (a fresh Java process each call, ~2.6 s on this Redmi) and then
`sleep N` for a fixed guess at how long the UI needed. Both costs were paid on every search.
This module keeps one dump path, one node parser and one set of screen-waits, so a skill waits
for the element it actually needs instead of sleeping, and reads each screen once.

Python API (import this, do not re-implement):

    import phone_ui
    xml  = phone_ui.dump()                       # screen XML (cached briefly after a wait)
    ns   = phone_ui.text_nodes(xml)              # [Node(text, desc, x1,y1,x2,y2)]
    n    = phone_ui.find(r'^Brand$')             # first matching node, top-to-bottom
    n    = phone_ui.tap_text(r'^Brand$')         # tap the element's OWN bounds centre
    n    = phone_ui.wait_for(r'Branded products prioritized', timeout=9, step='brand toggle')
    phone_ui.wait_gone(r'Loading', step='results loaded')
    xml2 = phone_ui.wait_changed(xml, step='open PDP')
    r    = phone_ui.scroll_and_wait(xml)         # r.changed False == end of list (not an error)
    with phone_ui.phone_lock('carousell sweep'): ...   # hold the phone for a multi-step job

CLI (the shell scripts use this):

    phone_ui.py dump [--raw]                 # text/desc/bounds triples, or the raw XML
    phone_ui.py text                         # "y= 157 x= 302 | laptop" lines
    phone_ui.py find '<regex>' [--count N] [--min-y N]
    phone_ui.py tap '<regex>' [--offset N] [--step NAME]
    phone_ui.py wait '<regex>' [--timeout 9] [--step NAME] [--save FILE]
    phone_ui.py gone '<regex>' [--timeout 9]
    phone_ui.py changed --since FILE --save FILE [--timeout 9]
    phone_ui.py scroll [--n N] [--direction down|up]
    phone_ui.py swipe x1 y1 x2 y2 [ms] | key N | back | focus | wait-focus '<regex>'
    phone_ui.py start '<uri>' | open <package>

Exit codes: 0 ok, 1 pattern never matched / timeout (message names the step), 2 usage/device error.

Backends
--------
`adb` (default) runs `adb exec-out uiautomator dump /dev/tty`: one round trip, XML on stdout.
`u2` uses the uiautomator2 package (a persistent Java server, ~0.4 s per dump) and is only
used when PHONE_UI_BACKEND=u2 is set explicitly. It is NOT installed: uiautomator2 3.7.1's
server has no host-bind option (only `-p PORT`) and listens on 0.0.0.0:9008, which would expose
an unauthenticated tap/dump RPC to every network the phone joins. Re-enabling it needs Kyle's OK.

The two backends fight over the phone's accessibility connection, so the adb path stops any
uiautomator2 server before its first dump (checked once per process, and again after a failure).

Fixed sleeps: one 0.25 s poll gap between probes where the dump itself is the signal, and one
0.5 s retry gap for a "could not get idle state" dump. Both are under 1 s and commented; nothing
here guesses how long an app takes to paint.
"""
import argparse
import contextlib
import fcntl
import os
import re
import shlex
import subprocess
import sys
import time
import xml.etree.ElementTree as ET

ADB = os.environ.get("ADB", "adb")
BACKEND = os.environ.get("PHONE_UI_BACKEND", "adb").lower()
U2_LIB = os.path.expanduser(os.environ.get("PHONE_UI_U2_LIB", "~/.local/share/phone-ui/lib"))
DUMP_TIMEOUT = float(os.environ.get("PHONE_UI_DUMP_TIMEOUT", "25"))
DEFAULT_WAIT = float(os.environ.get("PHONE_UI_WAIT", "9"))       # 8-10 s per wait, per the task
POLL = 0.25                                                     # poll gap; the dump is the signal
BOUNDS = re.compile(r"\[(-?\d+),(-?\d+)\]\[(-?\d+),(-?\d+)\]")


# ---------------------------------------------------------------------------- errors
class PhoneUIError(RuntimeError):
    """Base error; the message always names the step so a caller can fail loudly."""


class DumpError(PhoneUIError):
    """The screen could not be read at all (device gone, dump failed twice)."""


class UiTimeout(PhoneUIError):
    """A screen wait hit its timeout. Never continue on a stale screen."""


# ---------------------------------------------------------------------------- node model
class Node:
    __slots__ = ("text", "desc", "x1", "y1", "x2", "y2", "rid")

    def __init__(self, text, desc, x1, y1, x2, y2, rid=""):
        self.text, self.desc = text, desc
        self.x1, self.y1, self.x2, self.y2 = x1, y1, x2, y2
        self.rid = rid

    @property
    def label(self):
        return (self.text or self.desc).strip()

    @property
    def full(self):
        return " ".join(p for p in (self.text, self.desc) if p).strip()

    @property
    def cx(self):
        return (self.x1 + self.x2) // 2

    @property
    def cy(self):
        return (self.y1 + self.y2) // 2

    @property
    def bounds(self):
        return "[%d,%d][%d,%d]" % (self.x1, self.y1, self.x2, self.y2)

    def __repr__(self):
        return "Node(%r @ %d,%d)" % (self.label[:40], self.cx, self.cy)


class ScrollResult:
    """Outcome of one swipe + screen wait. changed False means end of list, not an error."""
    __slots__ = ("changed", "xml", "sig", "screens")

    def __init__(self, changed, xml, sig, screens=1):
        self.changed, self.xml, self.sig, self.screens = changed, xml, sig, screens

    def __repr__(self):
        return "ScrollResult(changed=%s)" % self.changed


# ---------------------------------------------------------------------------- adb plumbing
def _run(args, timeout=60):
    try:
        p = subprocess.run([ADB] + list(args), capture_output=True, timeout=timeout)
    except FileNotFoundError as e:
        raise DumpError("adb not found: %s" % e)
    except subprocess.TimeoutExpired as e:
        raise DumpError("adb %s timed out after %ss" % (" ".join(args[:3]), timeout))
    return p.returncode, p.stdout, p.stderr


def adb(*args, timeout=60):
    """Run an adb command and return stdout as text (shell-failure tolerated)."""
    rc, out, err = _run(args, timeout=timeout)
    return out.decode("utf-8", "ignore")


def focus(serial=None):
    """The foreground window line from dumpsys (cheap: no dump, ~0.15 s)."""
    out = adb("shell", "dumpsys", "window")
    for line in out.splitlines():
        if "mCurrentFocus" in line:
            return line.strip()
    return ""


def wait_focus(pattern, timeout=DEFAULT_WAIT, step=None, change_from=None):
    """Wait until mCurrentFocus matches `pattern` (or, with `change_from`, differs from it).
    A window change is a real screen signal and costs no dump, which is why the app-start and
    back-out steps use this instead of a sleep."""
    rx = re.compile(pattern, re.I) if pattern else None
    step = step or ("focus %r" % pattern if pattern else "focus change")
    deadline = time.time() + timeout
    while True:
        cur = focus()
        if (rx and rx.search(cur)) or (change_from is not None and cur != change_from):
            return cur
        if time.time() >= deadline:
            raise UiTimeout("%s: still %s after %.0fs" % (step, cur or "no window", timeout))
        time.sleep(POLL)          # sub-second gap; the probe itself is the signal


def open_app(package):
    return adb("shell", "monkey", "-p", package, "-c", "android.intent.category.LAUNCHER", "1")


def start(uri, package=None, clear_task=False, wait=False):
    """Deeplink (am start -a VIEW -d URI). `adb shell` joins its arguments into one line for the phone's
    shell, so the URI is quoted here: an unquoted `&` would end the command and `?` would glob.
    `package` pins the app that handles it, `clear_task` replaces whatever task the app had open (a link
    fired at a running results screen is otherwise swallowed), `wait` returns once the activity is up."""
    cmd = ["shell", "am", "start"]
    if wait:
        cmd.append("-W")
    if clear_task:
        cmd.append("--activity-clear-task")
    cmd += ["-a", "android.intent.action.VIEW"]
    if package:
        cmd += ["-p", package]
    return adb(*cmd, "-d", shlex.quote(uri))


def key(code):
    return adb("shell", "input", "keyevent", str(code))


def back():
    return key(4)


def tap_xy(x, y):
    return adb("shell", "input", "tap", str(int(x)), str(int(y)))


def swipe(x1, y1, x2, y2, ms=300):
    return adb("shell", "input", "swipe", str(int(x1)), str(int(y1)),
               str(int(x2)), str(int(y2)), str(int(ms)))


def scroll(direction="down", distance=None, ms=300):
    """One 1080x2400 swipe. distance defaults to the swipe lengths the app skills already use."""
    if direction == "down":
        y1, y2 = 1800, 700 if distance is None else 1800 - int(distance)
    else:
        y1, y2 = 800, 1900 if distance is None else 800 + int(distance)
    return swipe(540, y1, 540, y2, ms)


def input_text(text):
    return adb("shell", "input", "text", text)


def clipboard_paste():
    return key(279)


def keyboard_shown():
    """True when the IME really is up - the signal that a search field took the focus tap.
    (mIsInputViewShown is NOT it: that stays true while the keyboard view is merely enabled.)"""
    out = adb("shell", "dumpsys", "input_method")
    m = re.search(r"\bmInputShown=(\w+)", out)
    return bool(m) and m.group(1).lower() == "true"


def wait_keyboard(shown=True, timeout=5, step=None):
    step = step or ("keyboard up" if shown else "keyboard down")
    deadline = time.time() + timeout
    while True:
        if keyboard_shown() == shown:
            return True
        if time.time() >= deadline:
            raise UiTimeout("%s: keyboard still %s after %.0fs"
                            % (step, "down" if shown else "up", timeout))
        time.sleep(POLL)          # sub-second gap; dumpsys is the probe


# ---------------------------------------------------------------------------- backends
_U2_DEVICE = None
_U2_CHECKED = False
_CACHE = [None, 0.0]        # (xml, monotonic timestamp) of the last successful read
# A dump also lands in a small file so the NEXT process in a shell pipeline can reuse it when
# nothing has happened in between (search.sh -> scan.py): one screen, one read.
CACHE_FILE = os.path.join(os.environ.get("TMPDIR", "/tmp"), "phone_ui_last.xml")
CACHE_STAMP = CACHE_FILE + ".ts"


def _serial():
    for var in ("ANDROID_SERIAL",):
        v = os.environ.get(var)
        if v:
            return v
    out = adb("devices")
    for line in out.splitlines()[1:]:
        parts = line.split()
        if len(parts) >= 2 and parts[1] == "device":
            return parts[0]
    return None


def _stop_u2_server():
    """The u2 server holds the accessibility connection; an adb dump while it runs returns
    an error or a stale tree. Kill it before falling back (it is not running on this phone)."""
    _run(["shell", "pkill", "-f", "u2.jar"], timeout=15)


def _u2_device():
    global _U2_DEVICE
    if _U2_DEVICE is not None:
        return _U2_DEVICE
    if U2_LIB not in sys.path and os.path.isdir(U2_LIB):
        sys.path.append(U2_LIB)
    try:
        import uiautomator2 as u2
    except ImportError as e:
        raise DumpError("PHONE_UI_BACKEND=u2 but uiautomator2 is not installed "
                        "(pip install --target %s uiautomator2): %s" % (U2_LIB, e))
    _U2_DEVICE = u2.connect(_serial())
    return _U2_DEVICE


def _dump_u2():
    global _U2_DEVICE
    d = _u2_device()
    try:
        return d.dump_hierarchy(compressed=False)
    except Exception as e:                                   # MIUI kills app_process
        try:
            d.stop_uiautomator()
        except Exception:
            pass
        try:
            d.start_uiautomator()
            return d.dump_hierarchy(compressed=False)
        except Exception as e2:
            _U2_DEVICE = None
            raise DumpError("uiautomator2 server restart failed: %s / %s" % (e, e2))


def _dump_adb():
    """One round trip: the XML arrives on stdout, no /sdcard file and no second cat."""
    global _U2_CHECKED
    if not _U2_CHECKED:
        # only pay this when a server might exist; it is gone on this phone
        if _run(["shell", "ls", "/data/local/tmp/u2.jar"], timeout=15)[0] == 0:
            _stop_u2_server()
        _U2_CHECKED = True
    rc, out, err = _run(["exec-out", "uiautomator", "dump", "/dev/tty"], timeout=DUMP_TIMEOUT)
    text = out.decode("utf-8", "ignore")
    i = text.find("<?xml")
    if i < 0:
        i = text.find("<hierarchy")
    if i < 0:
        msg = (text + err.decode("utf-8", "ignore")).strip().splitlines()
        raise DumpError("uiautomator dump produced no XML: %s" % (msg[-1] if msg else "empty"))
    text = text[i:]
    j = text.find("</hierarchy>")
    if j >= 0:
        text = text[:j + len("</hierarchy>")]
    return text


def _save_cache(xml):
    _CACHE[0], _CACHE[1] = xml, time.monotonic()
    try:
        with open(CACHE_FILE, "w") as f:
            f.write(xml)
        with open(CACHE_STAMP, "w") as f:
            f.write("%.3f" % time.time())
    except OSError:
        pass


def _load_cache(max_age):
    try:
        with open(CACHE_STAMP) as f:
            stamp = float(f.read().strip())
        if time.time() - stamp > max_age:
            return None
        with open(CACHE_FILE) as f:
            return f.read()
    except (OSError, ValueError):
        return None


def dump(max_age=0.0):
    """Current screen XML. `max_age` reuses a dump taken moments ago (same screen, no input in
    between) so a caller never pays twice for one screen. 0 = always read fresh."""
    if max_age:
        if _CACHE[0] is not None and (time.monotonic() - _CACHE[1]) <= max_age:
            return _CACHE[0]
        cached = _load_cache(max_age)
        if cached:
            _CACHE[0], _CACHE[1] = cached, time.monotonic()
            return cached
    if BACKEND == "u2":
        xml = _dump_u2()
    else:
        try:
            xml = _dump_adb()
        except DumpError:
            # "could not get idle state" from a countdown/promo timer is transient
            time.sleep(0.5)                       # one retry gap; the dump is the real wait
            _stop_u2_server()
            xml = _dump_adb()
    _save_cache(xml)
    return xml


# ---------------------------------------------------------------------------- phone lock
LOCK_FILE = os.environ.get("PHONE_LOCK", os.path.expanduser("~/.cache/phone_ui.lock"))


class PhoneBusy(PhoneUIError):
    """Another script holds the phone lock."""


@contextlib.contextmanager
def phone_lock(owner, timeout=0.0):
    """Hold the phone for a multi-step job, so two runs (a cron sweep and a chat, or a probe from as1)
    cannot tap over each other. An advisory flock on LOCK_FILE in pa's home (not /tmp: Hermes's /tmp
    is private to its service). The file names the holder, so a refusal can say who has the phone.
    `timeout` seconds to wait for it; raises PhoneBusy after that."""
    os.makedirs(os.path.dirname(LOCK_FILE), exist_ok=True)
    f = open(LOCK_FILE, "a+")
    deadline = time.time() + timeout
    try:
        while True:
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.time() >= deadline:
                    f.seek(0)
                    holder = f.read().strip() or "unknown"
                    raise PhoneBusy("phone busy: held by %s" % holder)
                time.sleep(1)     # waiting on another job, not on the screen
        f.seek(0)
        f.truncate()
        f.write("%s pid %d since %s\n" % (owner, os.getpid(), time.strftime("%H:%M:%S")))
        f.flush()
        yield
    finally:
        f.close()                 # closing drops the flock


# ---------------------------------------------------------------------------- parsing
def _parse(xml, include_rid_only=False):
    xml = dump() if xml is None else xml
    m = re.search(r"<\?xml.*", xml, re.S)
    if not m:
        m = re.search(r"<hierarchy.*", xml, re.S)
    if not m:
        return []
    try:
        root = ET.fromstring(m.group(0))
    except ET.ParseError:
        return []
    out = []
    for n in root.iter("node"):
        t = (n.get("text") or "").strip()
        d = (n.get("content-desc") or "").strip()
        rid = (n.get("resource-id") or "").strip()
        b = BOUNDS.search(n.get("bounds") or "")
        if not b:
            continue
        x1, y1, x2, y2 = map(int, b.groups())
        if x2 <= x1 or y2 <= y1:
            continue
        if not t and not d and not (include_rid_only and rid):
            continue
        out.append(Node(t, d, x1, y1, x2, y2, rid))
    out.sort(key=lambda z: (z.y1, z.x1))
    return out


def text_nodes(xml=None):
    """Every node that carries text or a content-desc, in screen order (top-to-bottom)."""
    return _parse(xml)


def all_nodes(xml=None):
    """Like text_nodes, plus empty containers that still have a resource-id (search fields etc.)."""
    return _parse(xml, include_rid_only=True)


def find_rid(pattern, xml=None, nodes=None, count=1):
    """First node whose resource-id matches `pattern` (case-insensitive). Text fields often have
    no stable label, but they do have a stable resource-id - that is how a script taps a search
    box without remembering a coordinate."""
    rx = re.compile(pattern, re.I)
    ns = nodes if nodes is not None else all_nodes(xml)
    hits = [n for n in ns if n.rid and rx.search(n.rid)]
    if count and count > 1:
        return hits[:count]
    return hits[0] if hits else None


def find(pattern, xml=None, nodes=None, min_y=None, count=1):
    """First node (top-to-bottom) whose label matches `pattern`, case-insensitive.
    Returns a Node, or a list of Nodes when count > 1."""
    rx = re.compile(pattern, re.I)
    ns = nodes if nodes is not None else text_nodes(xml)
    hits = [n for n in ns
            if (min_y is None or n.y1 >= min_y) and (rx.search(n.label) or rx.search(n.full))]
    if count and count > 1:
        return hits[:count]
    return hits[0] if hits else None


def signature(xml):
    """What the user sees: the ordered text/desc labels. Bounds are excluded so a re-layout
    that shows the same content is not mistaken for a new screen."""
    return tuple(n.label for n in text_nodes(xml))


# ---------------------------------------------------------------------------- waiting
def wait_for(pattern, timeout=DEFAULT_WAIT, step=None, min_y=None):
    """Poll until `pattern` is on screen. Raises UiTimeout naming the step."""
    step = step or "wait_for %r" % pattern
    deadline = time.time() + timeout
    while True:
        xml = dump()
        n = find(pattern, xml=xml, min_y=min_y)
        if n is not None:
            return n
        if time.time() + POLL >= deadline:
            raise UiTimeout("%s: %r not on screen after %.0fs" % (step, pattern, timeout))
        time.sleep(POLL)          # poll gap, not a paint estimate: each loop reads the screen


def wait_for_rid(pattern, timeout=DEFAULT_WAIT, step=None):
    """Poll until a node with this resource-id is on screen. Raises UiTimeout naming the step."""
    step = step or "wait_for_rid %r" % pattern
    deadline = time.time() + timeout
    while True:
        n = find_rid(pattern, xml=dump())
        if n is not None:
            return n
        if time.time() + POLL >= deadline:
            raise UiTimeout("%s: no node with resource-id %r after %.0fs"
                            % (step, pattern, timeout))
        time.sleep(POLL)


def wait_gone(pattern, timeout=DEFAULT_WAIT, step=None):
    step = step or "wait_gone %r" % pattern
    deadline = time.time() + timeout
    while True:
        if find(pattern, xml=dump()) is None:
            return True
        if time.time() + POLL >= deadline:
            raise UiTimeout("%s: %r still on screen after %.0fs" % (step, pattern, timeout))
        time.sleep(POLL)


def wait_changed(previous, timeout=DEFAULT_WAIT, step=None, ignore=None):
    """Poll until the screen differs from `previous` (XML string or signature).
    `ignore` is an optional regex of labels to drop before comparing (e.g. a live clock)."""
    step = step or "screen change"
    prev = signature(previous) if isinstance(previous, str) else tuple(previous)
    if ignore:
        rx = re.compile(ignore, re.I)
        prev = tuple(l for l in prev if not rx.search(l))
    deadline = time.time() + timeout
    while True:
        xml = dump()
        cur = signature(xml)
        if ignore:
            cur = tuple(l for l in cur if not rx.search(l))
        if cur != prev:
            return xml
        if time.time() + POLL >= deadline:
            raise UiTimeout("%s: screen did not change after %.0fs" % (step, timeout))
        time.sleep(POLL)


def tap_text(pattern, offset=0, step=None, xml=None, timeout=DEFAULT_WAIT, min_y=None):
    """Wait for `pattern`, then tap the centre of that element's own bounds (+ `offset` on y
    when a skill deliberately targets the card body under a title). Never a remembered x/y."""
    n = wait_for(pattern, timeout=timeout, step=step or "tap %r" % pattern, min_y=min_y)
    tap_xy(n.cx, n.cy + offset)
    return n


def scroll_and_wait(previous=None, direction="down", timeout=DEFAULT_WAIT, stable=False,
                    step=None, distance=None, swipe_args=None, ms=300, poll_limit=3,
                    settle=0.5):
    """Swipe once, then poll until the content differs from the screen before the swipe.

    changed=False means nothing new loaded: that is the end of the list, and the caller stops
    scrolling instead of treating it as an error. `stable=True` re-swipes once before calling
    it the end (lazy-loading feeds can need a nudge after a fast swipe). `swipe_args` overrides
    the swipe with an app-specific (x1, y1, x2, y2, ms) tuple.

    `poll_limit` bounds the end-of-list proof: a dump costs ~2.6 s here, so three probes is ~8 s
    of cover - enough for a lazy-loaded feed - and the loop stops there instead of burning dumps
    until `timeout`.

    `settle` is the one fixed sleep in here, and it is the fling itself: the list keeps moving
    for ~0.3-0.5 s after the gesture ends, and a dump taken in that window returns a half-laid-out
    screen (the same cards with their age labels missing), which reads as progress when it is not.
    It is not a guess at how long the app takes to paint - the polls below are that."""
    prev = signature(previous if previous is not None else dump())

    def _do_swipe():
        if swipe_args:
            swipe(*swipe_args)
        else:
            scroll(direction, distance=distance, ms=ms)

    _do_swipe()
    if settle:
        time.sleep(settle)        # fling settle, not a paint estimate (see the docstring)
    deadline = time.time() + timeout
    polls = 0
    retried = False
    while True:
        xml = dump()
        cur = signature(xml)
        if cur != prev:
            return ScrollResult(True, xml, cur)
        polls += 1
        if polls >= poll_limit or time.time() + POLL >= deadline:
            if stable and not retried:
                retried = True
                polls = 0
                _do_swipe()
                deadline = time.time() + timeout
                continue
            return ScrollResult(False, xml, prev, screens=1)
        time.sleep(POLL)


# ---------------------------------------------------------------------------- CLI
def _print_nodes(ns, limit=5):
    for n in ns[:limit]:
        print("%d %d\t%s" % (n.cx, n.cy, n.full))


def main(argv=None):
    ap = argparse.ArgumentParser(description="read and wait on the phone screen (shared helper)")
    sub = ap.add_subparsers(dest="cmd")

    p = sub.add_parser("dump", help="text/desc/bounds triples, or raw XML with --raw")
    p.add_argument("--raw", action="store_true")
    p.add_argument("--limit", type=int, default=80)
    p.add_argument("--max-age", type=float, default=0.0,
                   help="reuse a dump this many seconds old (same screen, nothing typed since)")

    p = sub.add_parser("text", help="y=/x= lines, one per text node")
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--max-age", type=float, default=0.0)

    p = sub.add_parser("find", help="print '<cx> <cy>\\t<label>' for matches")
    p.add_argument("pattern")
    p.add_argument("--count", type=int, default=5)
    p.add_argument("--min-y", type=int, default=None)
    p.add_argument("--rid", action="store_true", help="match resource-id instead of label")

    p = sub.add_parser("tap", help="tap the first match by its own bounds")
    p.add_argument("pattern")
    p.add_argument("--offset", type=int, default=0)
    p.add_argument("--step", default=None)
    p.add_argument("--timeout", type=float, default=DEFAULT_WAIT)
    p.add_argument("--rid", action="store_true", help="match resource-id instead of label")
    p.add_argument("--min-y", type=int, default=None)

    p = sub.add_parser("field", help="print the text of a node found by resource-id")
    p.add_argument("rid")

    p = sub.add_parser("wait-keyboard", help="wait for the IME to be up (or --hide for down)")
    p.add_argument("--hide", action="store_true")
    p.add_argument("--timeout", type=float, default=5)
    p.add_argument("--step", default=None)

    p = sub.add_parser("wait", help="wait for a pattern")
    p.add_argument("pattern")
    p.add_argument("--timeout", type=float, default=DEFAULT_WAIT)
    p.add_argument("--step", default=None)
    p.add_argument("--save", default=None, help="write the matched screen XML here")

    p = sub.add_parser("gone", help="wait for a pattern to disappear")
    p.add_argument("pattern")
    p.add_argument("--timeout", type=float, default=DEFAULT_WAIT)
    p.add_argument("--step", default=None)

    p = sub.add_parser("changed", help="wait until the screen differs from --since")
    p.add_argument("--since", default=None)
    p.add_argument("--save", default=None)
    p.add_argument("--timeout", type=float, default=DEFAULT_WAIT)
    p.add_argument("--step", default=None)

    p = sub.add_parser("scroll", help="swipe N times, waiting for new content each time")
    p.add_argument("--n", type=int, default=1)
    p.add_argument("--direction", default="down", choices=["down", "up"])
    p.add_argument("--timeout", type=float, default=DEFAULT_WAIT)
    p.add_argument("--ms", type=int, default=300)

    p = sub.add_parser("swipe")
    p.add_argument("x1", type=int)
    p.add_argument("y1", type=int)
    p.add_argument("x2", type=int)
    p.add_argument("y2", type=int)
    p.add_argument("ms", type=int, nargs="?", default=300)

    p = sub.add_parser("key")
    p.add_argument("code")

    sub.add_parser("back")
    sub.add_parser("focus")

    p = sub.add_parser("wait-focus")
    p.add_argument("pattern", help="regex, or '-' to mean 'anything different from --changed-from'")
    p.add_argument("--timeout", type=float, default=4)
    p.add_argument("--step", default=None)
    p.add_argument("--changed-from", default=None)

    p = sub.add_parser("start", help="deeplink (am start -a VIEW -d URI)")
    p.add_argument("uri")

    p = sub.add_parser("open", help="launch an app package")
    p.add_argument("package")

    p = sub.add_parser("text-input")
    p.add_argument("value")

    a = ap.parse_args(argv)
    if not a.cmd:
        ap.print_help()
        return 2

    try:
        if a.cmd == "dump":
            if a.raw:
                print(dump(max_age=a.max_age))
            else:
                shown = 0
                for n in text_nodes(dump(max_age=a.max_age)):
                    if not (n.text and n.desc):   # keep ui.sh's historical filter
                        continue
                    print('text="%s"\tcontent-desc="%s"\tbounds="%s"'
                          % (n.text, n.desc, n.bounds))
                    shown += 1
                    if shown >= a.limit:
                        break
            return 0
        if a.cmd == "text":
            lines = []
            seen = set()
            for n in text_nodes(dump(max_age=a.max_age)):
                k = (n.label, n.cy // 10)
                if k in seen:
                    continue
                seen.add(k)
                lines.append("y=%4d x=%4d | %s" % (n.cy, n.cx, n.label))
                if a.limit and len(lines) >= a.limit:
                    break
            print("\n".join(lines))
            return 0
        if a.cmd == "find":
            if a.rid:
                ns = find_rid(a.pattern, count=a.count)
            else:
                ns = find(a.pattern, count=a.count, min_y=a.min_y)
            if not ns:
                return 1
            _print_nodes(ns if isinstance(ns, list) else [ns], limit=a.count)
            return 0
        if a.cmd == "tap":
            if a.rid:
                n = wait_for_rid(a.pattern, timeout=a.timeout, step=a.step)
                tap_xy(n.cx, n.cy + a.offset)
            else:
                n = tap_text(a.pattern, offset=a.offset, step=a.step, timeout=a.timeout,
                             min_y=a.min_y)
            print("tap %d %d  (%s)" % (n.cx, n.cy + a.offset, n.full))
            return 0
        if a.cmd == "field":
            n = wait_for_rid(a.rid, timeout=DEFAULT_WAIT, step="field %s" % a.rid)
            print(n.text)
            return 0
        if a.cmd == "wait-keyboard":
            wait_keyboard(shown=not a.hide, timeout=a.timeout, step=a.step)
            print("KEYBOARD %s" % ("down" if a.hide else "up"))
            return 0
        if a.cmd == "wait":
            n = wait_for(a.pattern, timeout=a.timeout, step=a.step)
            if a.save:
                with open(a.save, "w") as f:
                    f.write(dump(max_age=1.0))
            print("OK %s @ %d,%d" % (n.full[:80], n.cx, n.cy))
            return 0
        if a.cmd == "gone":
            wait_gone(a.pattern, timeout=a.timeout, step=a.step)
            print("GONE %s" % a.pattern)
            return 0
        if a.cmd == "changed":
            prev = open(a.since).read() if a.since else dump()
            xml = wait_changed(prev, timeout=a.timeout, step=a.step)
            if a.save:
                with open(a.save, "w") as f:
                    f.write(xml)
            print("CHANGED %d nodes" % len(text_nodes(xml)))
            return 0
        if a.cmd == "scroll":
            xml = dump()
            for i in range(a.n):
                r = scroll_and_wait(xml, direction=a.direction, timeout=a.timeout, ms=a.ms)
                if not r.changed:
                    print("END end of list after %d swipe(s)" % i)
                    return 0
                xml = r.xml
            print("SCROLLED %d" % a.n)
            return 0
        if a.cmd == "swipe":
            swipe(a.x1, a.y1, a.x2, a.y2, a.ms)
            return 0
        if a.cmd == "key":
            key(a.code)
            return 0
        if a.cmd == "back":
            back()
            return 0
        if a.cmd == "focus":
            print(focus())
            return 0
        if a.cmd == "wait-focus":
            pat = None if a.pattern == "-" else a.pattern
            print(wait_focus(pat, timeout=a.timeout, step=a.step,
                             change_from=a.changed_from))
            return 0
        if a.cmd == "start":
            start(a.uri)
            return 0
        if a.cmd == "open":
            open_app(a.package)
            return 0
        if a.cmd == "text-input":
            input_text(a.value)
            return 0
    except UiTimeout as e:
        print("TIMEOUT %s" % e, file=sys.stderr)
        return 1
    except DumpError as e:
        print("DUMP-ERROR %s" % e, file=sys.stderr)
        return 2
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
