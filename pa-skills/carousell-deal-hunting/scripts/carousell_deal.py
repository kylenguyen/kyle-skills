#!/usr/bin/env python3
"""The deal board: group a sweep's fresh listings into like-for-like sets and show how far the cheapest of
each set sits under the next one. Offline, no phone.

    python3 carousell_deal.py --cards ~/carousell-scan/<file>.jsonl [--category minipc] [--seen FILE]
                              [--record-seen] [--max-age 14] [--min-queries 5] [--min-listings 50]

Per category it prints COVERAGE ok or COVERAGE THIN first (Kyle's minimum: 5 searches and 50 fresh
listings), then what it dropped and why, then one block per like-for-like set:

  RAM      generation, form factor (SODIMM / CSODIMM / DIMM / ECC), total GB counting kits
  mini PC  CPU, RAM GB, SSD GB, complete or barebone
  MacBook  Air / Pro, screen size, chip, RAM GB, SSD GB

The cheapest listing of a set gets its gap to the next-cheapest: CANDIDATE at 25% or more, NEAR MISS at
10-25%, BAIT? over 50% (a price that far under is usually per-stick, barebone, a buyer or a scam until
the listing page says otherwise). A set of one says `no comparable` instead of inventing a gap.
Only listings from the last --max-age days count, as hits and as comparables. Promoted cards never count.
With --seen, each listing is tagged NEW, DROP (cheaper than when last seen) or SEEN; --record-seen then
saves this sweep into the seen file for tomorrow.

Titles are all it has: a card that omits the RAM or SSD lands in UNPARSED, which is a list to judge by
eye, not a list of duds. Every candidate still needs its listing page read (carousell_pdp.py).
"""
import argparse
import datetime
import json
import os
import re
import sys
from collections import defaultdict

MAX_AGE = 14.0
CANDIDATE, NEAR, BAIT = 0.25, 0.10, 0.50

# The watchlist: what each category searches, in order. Brand and model searches find what a generic
# search buries; a sweep runs them in this order until the coverage minimum is met.
CATEGORIES = {
    'minipc': {'label': 'mini PC', 'kind': 'minipc', 'queries': [
        'mini pc', 'minisforum', 'beelink', 'gmktec', 'thinkcentre tiny', 'optiplex micro',
        'elitedesk mini', 'intel nuc']},
    'macbook': {'label': 'MacBook Air 15" M4/M5', 'kind': 'macbook', 'queries': [
        'macbook air 15 m4', 'macbook air 15 m5', 'macbook air 15', 'macbook air m4', 'macbook air m5',
        'macbook air 15 inch', 'macbook m4']},
    'ddr5': {'label': 'DDR5 SODIMM', 'kind': 'ram', 'gen': 'DDR5', 'queries': [
        'ddr5 sodimm', 'ddr5 laptop ram', 'ddr5 notebook ram', 'ddr5 5600 sodimm', 'ddr5 4800 sodimm',
        'ddr5 32gb laptop', 'ddr5 16gb laptop']},
    'ddr4': {'label': 'DDR4 SODIMM', 'kind': 'ram', 'gen': 'DDR4', 'queries': [
        'ddr4 sodimm', 'ddr4 laptop ram', '16gb ddr4 laptop', '8gb ddr4 laptop', '32gb ddr4 sodimm',
        'ddr4 3200 sodimm', 'ddr4 2666 sodimm']},
}
DAILY = ['minipc', 'macbook', 'ddr5', 'ddr4']        # order when time is short

BUYER = re.compile(r'\b(wtb|want(ed)? to buy|looking (to buy|for)|we buy|buying|cash for|trade[- ]?in|'
                   r'not for sale|nfs|for rent|rental|repair(s|ing)?|servicing)\b', re.I)


# ---------------------------------------------------------------------------- parsers
def _gb(n, unit):
    """GB, with marketing sizes folded together (500GB and 512GB are one tier, as are 1TB and 1000GB)."""
    v = int(float(n) * (1024 if unit.lower().startswith('t') else 1))
    for tier in (128, 256, 512, 1024, 2048, 4096):
        if tier * 0.9 <= v <= tier * 1.05:
            return tier
    return v


RAM_SIZES = {2, 4, 8, 12, 16, 24, 32, 48, 64, 96, 128}


# A whole machine that lists its DDR memory is not a RAM listing. Strong signs win outright; a laptop brand alone
# does not, because sticks are often sold "for ThinkPad" - unless the title also says what the stick is.
MACHINE = re.compile(r'\b(ssd|nvme|rtx|gtx|geforce|radeon|core ultra|intel core|ryzen|i[3579]-?\d{4,5}[a-z]*|'
                     r'\d{1,2}(st|nd|rd|th) gen|gaming laptop|oled|\d{2}(\.\d)?\s*(inch|")|fhd|qhd|touchscreen|'
                     r'windows 1[01]|win ?1[01])\b', re.I)
LAPTOP_BRAND = re.compile(r'\b(thinkpad|legion|loq|zbook|elitebook|probook|latitude|precision|aspire|nitro|predator|'
                          r'vivobook|zenbook|rog|tuf|ideapad|yoga|inspiron|xps|pavilion|envy|omen|victus|surface|'
                          r'cyborg|katana|workstation|laptop\b(?! ram| memory))', re.I)
STICK = re.compile(r'so-?\s?dimm|ram stick|memory module|laptop (ram|memory)|notebook (ram|memory)|\bfor\b', re.I)


def ram(title):
    """{'gen', 'form', 'gb', 'speed', 'kit', 'variant'} or None when no DDR generation is named, or the title is a
    whole machine that merely lists its DDR memory ("Legion 5 ... 32GB DDR5 RAM 1TB SSD")."""
    s = title.lower()
    if re.search(r'lpddr', s) or MACHINE.search(s) or (LAPTOP_BRAND.search(s) and not STICK.search(s)):
        return None
    m = re.search(r'ddr\s?([345])\b|\bpc([345])-', s)
    if not m:
        return None
    gen = 'DDR' + (m.group(1) or m.group(2))
    if re.search(r'c-?so-?dimm|camm', s):
        form = 'CSODIMM'
    elif re.search(r'so-?\s?dimm|laptop|notebook|macbook|nuc|mini ?pc', s):
        form = 'SODIMM'
    elif re.search(r'\becc\b|rdimm|registered|server|lrdimm', s):
        form = 'ECC'
    elif re.search(r'u?dimm|desktop|pc ram|gaming ram|rgb', s):
        form = 'DIMM'
    elif LAPTOP_BRAND.search(s):
        form = 'SODIMM'                              # a stick "for ThinkPad" is a laptop stick
    else:
        form = '?'
    gb, kit, explained = None, False, set()
    k = (re.search(r'\b([1-8])\s*[x×]\s*(?:[a-z]+\s+){0,2}(\d{1,3})\s*gb?\b', s) or     # 2x8GB, 2 x Crucial 32GB
         re.search(r'\b(\d{1,3})\s*gb?\s*[x×]\s*([1-8])\b', s) or                      # 8GB x2
         re.search(r'\(\s*(\d{1,3})\s*(?:gb)?\s*[x×]\s*([1-8])\s*\)', s) or           # 32GB (16x2)
         re.search(r'\b(\d{1,3})\s*gb\b.*\s[x×]\s?([1-8])\b', s))                      # 4GB ... RAM x2
    if k:
        a, b = int(k.group(1)), int(k.group(2))
        size, count = (b, a) if a <= 8 and b in RAM_SIZES and b > a else (a, b)
        if size in RAM_SIZES:
            gb, kit, explained = size * count, count > 1, {size, size * count}
    caps = [int(x) for x in re.findall(r'(?<![\d.])(\d{1,3})\s*g(?:b)?\b', s) if int(x) in RAM_SIZES]
    if gb is None:
        gb = caps[0] if caps else None
        explained = {gb}
        if re.search(r'\b(pair|kit|2 ?pcs|2 sticks|dual)\b', s):
            kit = True
    # Several capacities (or generations) the kit does not explain: a multi-variant listing priced at its cheapest.
    variant = bool(set(caps) - explained) or len(set(re.findall(r'ddr\s?([345])', s))) > 1 or \
        bool(re.search(r'\b\d{1,2}\s*(gb?)?\s*/\s*\d{1,2}\s*gb', s))
    sp = re.search(r'(?<![\d.])(2133|2400|2666|2933|3000|3200|3600|4000|4400|4800|5200|5600|6000|6400|7200|8000)(?!\d)', s)
    speed = int(sp.group(1)) if sp else None
    if speed is None:
        p = re.search(r'\bpc4-(\d{5})', s)
        speed = int(p.group(1)) // 8 if p else None
        p = re.search(r'\bpc5-(\d{4,5})', s)
        speed = int(p.group(1)) if p and speed is None else speed
    return {'gen': gen, 'form': form, 'gb': gb, 'speed': speed, 'kit': kit, 'variant': variant}


MINIPC = re.compile(r'mini[- ]?pc|minisforum|beelink|gmktec|aoostar|\bnuc\b|thinkcentre|\btiny (pc|desktop)\b|optiplex|elitedesk|'
                    r'prodesk|acemagic|morefine|trigkey|chuwi|zbox|\bpn\d{2}\b|\bum\d{3,4}|\bser\s?\d|'
                    r'\beq\d{2}|\bm\d{2,3}q\b|micro pc|\bmicro\b.*\b(pc|desktop)\b|mac mini', re.I)
NOT_MINIPC = re.compile(r'mini[- ]?itx|\bitx\b|dash ?cam|obd|album|keyring|doll|figure|toy|wallet|blind box|fridge|'
                        r'projector|speaker|keyboard|mouse|monitor|proliant|poweredge|tower|custom pc|pc case|'
                        r'casing|case only|power (adapter|supply)|\bpsu\b|bracket|mount|wifi card|e?gpu dock|\bdeg1\b|'
                        r'\bram only\b|\bssd only\b|mac mini|service cent|repair|upgrade', re.I)
# Spec noise in long shop titles that reads like RAM/SSD sizes: core/thread counts, clocks, M.2 lengths, PCIe gens.
NOISE = re.compile(r'\d+\s*c\s*/\s*\d+\s*t\b|\d+(\.\d+)?\s*[gm]hz|\b(2230|2242|2280)\b|pcie?\s*\d(\.\d)?(x\d)?|'
                   r'usb\s*\d(\.\d)?|\d+k@\d+\s*hz|\d+\s*cores?\b|\d+\s*threads?\b|gen\s*\d\b|'
                   r'\d+(\.\d+)?\s*gbps|\bbt\s*\d(\.\d)?|wi-?fi\s*\d+e?|\d+(\.\d+)?\s*w\b', re.I)


def cpu(title):
    s = title.lower()
    m = re.search(r'\bai\s*([579])\s*(?:hx\s*)?(\d{3})\b', s)
    if m:
        return f'AI {m.group(1)} {m.group(2)}'
    m = re.search(r'(?:ryzen\s*[3579]\s*)?\bh\s?(2[0-9]{2})\b', s)
    if m:
        return f'H {m.group(1)}'
    m = re.search(r'ultra\s*([579])\s*(\d{3}[a-z]{0,2})?', s)
    if m:
        return f'Ultra {m.group(1)}' + (f' {m.group(2).upper()}' if m.group(2) else '')
    m = re.search(r'\b(?:intel\s*)?n(95|97|100|150|200|250|300|305|355)\b', s)
    if m:
        return 'N' + m.group(1)
    m = re.search(r'\b(?:r[3579]|ryzen\s*[3579])?\s*(\d{4})(u|h|hs|hx|ge|g)\b', s)
    if m and m.group(1)[0] in '345678':
        return m.group(1) + ('U' if m.group(2) == 'u' else 'G' if m.group(2).startswith('g') else 'H')
    m = re.search(r'\bi([3579])[\s-]*(\d{4,5})([a-z]{0,2}\d?)\b', s)
    if m:
        d = m.group(2)
        gen = d[:2] if len(d) == 5 or d[0] == '1' else d[0]
        return f'i{m.group(1)}-{gen}th'
    tier = re.search(r'\bi([3579])\b', s)
    gen = re.search(r'\b(\d{1,2})(?:st|nd|rd|th)\s*gen', s)
    if tier and gen:
        return f'i{tier.group(1)}-{gen.group(1)}th'
    return None


def ram_ssd(s):
    """(ram GB, ssd GB) from a machine title: "16GB/512GB", "24/512", "16G+1T", "32GB RAM 1TB SSD"."""
    r = d = None
    m = re.search(r'(?<![\d.])(\d{1,3})\s*(?:gb?)?\s*(?:ram|ddr\d|lpddr\dx?|memory)?\s*[/+|,&]\s*'
                  r'(\d{3,4}|[1248])(?![\d.])\s*(gb?|tb?)?\b', s)
    if m and int(m.group(1)) in RAM_SIZES and int(m.group(1)) >= 4:
        n, u = m.group(2), (m.group(3) or ('t' if len(m.group(2)) == 1 else 'g'))
        if not (u.startswith('g') and int(n) < 120):
            r, d = int(m.group(1)), _gb(n, u)
    if r is None:
        m = re.search(r'\b(\d{1,3})\s*gb?\s*(?:ram|ddr\d|lpddr\dx?|memory|unified)', s)
        r = int(m.group(1)) if m and int(m.group(1)) in RAM_SIZES else None
    if d is None:
        for x in re.findall(r'\b(\d{1,4})\s*(gb|tb)\b|\b([1248])\s*(t)\b', s):
            v = _gb(x[0] or x[2], x[1] or x[3])
            if v >= 120 and v != r:
                d = v
                break
    if r is None:
        caps = [int(x) for x in re.findall(r'\b(\d{1,3})\s*gb?\b', s) if int(x) in RAM_SIZES and int(x) <= 96]
        r = caps[0] if caps else None
    return r, d


def cap(gb):
    return f'{gb // 1024}TB' if gb and gb >= 1024 and gb % 1024 == 0 else f'{gb}GB'


def minipc(title):
    s = title.lower()
    r, d = ram_ssd(NOISE.sub(' ', s))
    bare = bool(re.search(r'bare[- ]?bone|no ram|without ram|w/o ram|ram not included|no ssd|'
                          r'without ssd|no storage', s))
    return {'cpu': cpu(title), 'ram': r, 'ssd': d, 'bare': bare}


ACCESSORY = re.compile(r'\b(case|sleeve|cover|protector|skin|stand|hub|dock|adapter|charger|cable|box only|'
                       r'empty box|keyboard|logic ?board|screen|battery|for parts)\b', re.I)


def macbook(title):
    s = title.lower()
    if not re.search(r'macbook|\bmba\b|\bmbp\b', s):
        return None
    line = 'Pro' if re.search(r'macbook\s*pro|\bmbp\b', s) else 'Air' if re.search(r'\bair\b|\bmba\b', s) else '?'
    m = (re.search(r'\b(13|14|15|16)(?:\.\d)?\s*(?:"|”|\'\'|-?\s*inch|in\b)', s) or
         re.search(r'(?:air|pro|mba|mbp)\s*(?:m\d\s*)?(13|14|15|16)\b(?!\s*gb)', s) or
         re.search(r'\b(13|14|15|16)\b(?!\s*(gb|g\b|core|cpu|gpu))', s))
    size = int(m.group(1)) if m else None
    m = re.search(r'\bm([1-5])\b(?:\s*(pro|max|ultra))?', s)
    chip = ('M' + m.group(1) + (' ' + m.group(2).title() if m.group(2) else '')) if m else \
        ('Intel' if re.search(r'intel|\bi[579]\b', s) else None)
    r, d = ram_ssd(NOISE.sub(' ', s))
    if r is not None and r > 128:
        r = None
    acc = bool(ACCESSORY.search(s)) and chip is None and r is None
    return {'line': line, 'size': size, 'chip': chip, 'ram': r, 'ssd': d, 'accessory': acc,
            'intel15': line == 'Pro' and size == 15}


# ---------------------------------------------------------------------------- classify
def classify(row, kind, gen=None):
    """('junk'|'off'|'unparsed'|'ok', group key, label, flags)."""
    t = row.get('title') or ''
    if BUYER.search(t):
        return 'junk', None, None, []
    if kind == 'ram':
        p = ram(t)
        if p is None or p['gen'] != gen or p['form'] in ('DIMM', 'ECC'):
            return 'off', None, None, []
        flags = (['PER-STICK?'] if p['kit'] else []) + (['MULTI-VARIANT'] if p['variant'] else []) + \
            (['PRICE EACH'] if re.search(r'\beach\b|per (stick|piece|pc)\b', t, re.I) else [])
        if not p['gb'] or p['variant']:
            return 'unparsed', None, None, flags
        spd = f" {p['speed']}" if p['speed'] else ''
        return 'ok', (p['gen'], p['form'], p['gb']), f"{p['gen']} {p['form']} {p['gb']}GB", \
            flags + ([f"{row.get('price', 0) / p['gb']:.2f}/GB{spd}"] if row.get('price') else [])
    if kind == 'minipc':
        if not MINIPC.search(t) or NOT_MINIPC.search(t):
            return 'off', None, None, []
        p = minipc(t)
        flags = ['BAREBONE'] if p['bare'] else []
        if not p['cpu'] or (not p['bare'] and (not p['ram'] or not p['ssd'])):
            return 'unparsed', None, None, flags
        spec = 'barebone' if p['bare'] else f"{p['ram']}GB/{cap(p['ssd'])}"
        return 'ok', (p['cpu'], spec), f"{p['cpu']} {spec}", flags
    if kind == 'macbook':
        p = macbook(t)
        if p is None or p['accessory']:
            return ('junk' if p else 'off'), None, None, []
        flags = ['INTEL? (no 15-inch M-series Pro exists)'] if p['intel15'] else []
        if not (p['size'] and p['chip'] and p['ram'] and p['ssd']):
            return 'unparsed', None, None, flags
        key = (p['line'], p['size'], p['chip'], p['ram'], p['ssd'])
        return 'ok', key, f"{p['line']} {p['size']}\" {p['chip']} {p['ram']}GB/{cap(p['ssd'])}", flags
    return 'unparsed', None, None, []


def infer_kind(row):
    t = row.get('title') or ''
    if macbook(t):
        return 'macbook'
    p = ram(t)
    if p and p['gen'] in ('DDR4', 'DDR5') and p['form'] not in ('DIMM', 'ECC'):
        return p['gen'].lower()
    if MINIPC.search(t):
        return 'minipc'
    return None


# ---------------------------------------------------------------------------- board
def load(path):
    """Rows, one per listing (merged across queries), plus the queries seen per category."""
    rows, queries = {}, defaultdict(set)
    for line in open(path, encoding='utf-8'):
        try:
            r = json.loads(line)
        except ValueError:
            continue
        cat = r.get('cat') or infer_kind(r) or ''
        r['cat'] = cat
        queries[cat].add(r.get('q', ''))
        k = (cat, re.sub(r'\s+', ' ', r.get('title') or '').strip().lower(), r.get('price'),
             (r.get('seller') or '').lower())
        if k in rows:
            o = rows[k]
            for f in ('age', 'age_days', 'seller', 'cond'):
                if o.get(f) in (None, '') and r.get(f) not in (None, ''):
                    o[f] = r[f]
            o['promoted'] = o.get('promoted') or r.get('promoted')
            continue
        rows[k] = r
    return list(rows.values()), queries


def seen_key(r):
    return re.sub(r'\s+', ' ', r.get('title') or '').strip().lower() + '|' + (r.get('seller') or '').lower()


def load_seen(path):
    seen = {}
    if path and os.path.exists(path):
        for line in open(path, encoding='utf-8'):
            try:
                s = json.loads(line)
                seen[s['key']] = s
            except (ValueError, KeyError):
                continue
    return seen


def save_seen(path, seen, rows, today):
    for r in rows:
        k = seen_key(r)
        s = seen.setdefault(k, {'key': k, 'first': today})
        s.update(price=r.get('price'), last=today)
    cutoff = (datetime.date.fromisoformat(today) - datetime.timedelta(days=60)).isoformat()
    with open(path + '.tmp', 'w', encoding='utf-8') as f:
        for s in seen.values():
            if s.get('last', today) >= cutoff:
                f.write(json.dumps(s, ensure_ascii=False) + '\n')
    os.replace(path + '.tmp', path)


def today_sgt():
    return datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).date().isoformat()


def seen_tag(r, seen):
    """NEW (first seen today, so a resumed sweep's second call still says NEW), DROP or SEEN."""
    s = seen.get(seen_key(r))
    if r.get('price') is not None and s and s.get('price') is not None and r['price'] < s['price']:
        return f"DROP from S${s['price']:,.0f}"
    if s is None or s.get('first') == today_sgt():
        return 'NEW'
    return 'SEEN'


def line(r, tag, seen, flags):
    age = r.get('age_days')
    a = '?' if age is None else (f'{age * 24:.0f}h' if age < 1 else f'{age:.0f}d')
    extra = ' '.join(([seen_tag(r, seen)] if seen is not None else []) + flags)
    title = ' '.join((r.get('title') or '').split())
    return (f"   S${r['price']:>7,.0f}  {tag:<26} {a:>4}  {('@' + (r.get('seller') or '?'))[:18]:<18} "
            f"{title[:60]}" + (f'  [{extra}]' if extra else ''))


def sift(rows, cat, max_age):
    """Sort one category's rows into like-for-like sets. Returns (counts, groups, labels, flags, unparsed)."""
    spec = CATEGORIES.get(cat, {'kind': cat})
    counts, groups, labels, flags_of, unparsed = defaultdict(int), defaultdict(list), {}, {}, []
    for r in rows:
        if r.get('cat') != cat or r.get('price') is None:
            continue
        if r.get('promoted'):
            counts['promoted'] += 1
            continue
        age = r.get('age_days')
        if age is None:
            counts['undated'] += 1
            continue
        if age > max_age:
            counts['stale'] += 1
            continue
        state, key, label, flags = classify(r, spec['kind'], spec.get('gen'))
        if state in ('junk', 'off'):
            counts[state] += 1
            continue
        counts['fresh'] += 1
        flags_of[id(r)] = flags
        if state == 'unparsed':
            unparsed.append(r)
        else:
            groups[key].append(r)
            labels[key] = label
    return counts, groups, labels, flags_of, unparsed


def coverage(rows, queries, cat, max_age):
    """(searches, fresh listings) for one category: what Kyle's minimum is measured on."""
    return len([q for q in queries.get(cat, ()) if q]), sift(rows, cat, max_age)[0]['fresh']


def board(rows, queries, cat, max_age, min_q, min_l, seen, limit_groups=12, per_group=4):
    spec = CATEGORIES.get(cat, {'label': cat or 'uncategorised', 'kind': cat})
    out = []
    counts, groups, labels, flags_of, unparsed = sift(rows, cat, max_age)
    nq = len([q for q in queries.get(cat, ()) if q])
    if nq >= min_q and counts['fresh'] >= min_l:
        out.append(f"== {spec['label']}: COVERAGE ok: {nq} searches, {counts['fresh']} fresh listings")
    else:
        out.append(f"== {spec['label']}: COVERAGE THIN: {nq} searches, {counts['fresh']} fresh listings "
                   f"(need {min_q} and {min_l}) - add searches before judging; not a finished sweep")
    out.append(f"   dropped: {counts['promoted']} promoted, {counts['stale']} older than {max_age:g} days, "
               f"{counts['undated']} undated, {counts['junk']} buyer/junk, {counts['off']} off-category; "
               f"{len(unparsed)} unparsed (listed last)")
    ranked = []
    for key, rs in groups.items():
        rs.sort(key=lambda r: r['price'])
        if len(rs) == 1:
            tag, gap = 'no comparable', -1
        else:
            gap = (rs[1]['price'] - rs[0]['price']) / rs[1]['price']
            word = 'BAIT?' if gap > BAIT else 'CANDIDATE' if gap >= CANDIDATE else 'NEAR MISS' if gap >= NEAR \
                else 'cheapest'
            tag = f"{word} {gap:.0%} < S${rs[1]['price']:,.0f}"
        ranked.append((gap, key, rs, tag))
    ranked.sort(key=lambda x: (-(x[0] >= NEAR), -len(x[2]), -x[0]))
    near = defaultdict(list)            # the same CPU (mini PC), model and chip (MacBook) or generation (RAM)
    for key, rs in groups.items():
        near[key[:-1] if spec['kind'] != 'macbook' else key[:3]] += [(r, key) for r in rs]
    for gap, key, rs, tag in ranked[:limit_groups]:
        out.append(f"-- {labels[key]} (n={len(rs)})")
        out.append(line(rs[0], tag, seen, flags_of[id(rs[0])]))
        if len(rs) == 1:
            others = [(r, k) for r, k in near[key[:-1] if spec['kind'] != 'macbook' else key[:3]] if k != key]
            if others:
                r, k = min(others, key=lambda x: x[0]['price'] / (x[1][-1] if spec['kind'] == 'ram' else 1))
                out.append(f"      nearest set: {labels[k]} from S${r['price']:,.0f}")
        for r in rs[1:per_group]:
            out.append(line(r, f"+{(r['price'] - rs[0]['price']) / rs[0]['price']:.0%}", seen, flags_of[id(r)]))
    if len(ranked) > limit_groups:
        out.append(f"-- {len(ranked) - limit_groups} more sets of {sum(len(x[2]) for x in ranked[limit_groups:])} "
                   f"listings not shown (--groups N)")
    if unparsed:
        out.append('-- UNPARSED (spec not in the title: judge by eye, open before dismissing)')
        for r in sorted(unparsed, key=lambda r: r['price'])[:10]:
            out.append(line(r, '', seen, flags_of[id(r)]))
    return out, [r for rs in groups.values() for r in rs] + unparsed


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--cards', required=True)
    ap.add_argument('--category', action='append', help='one of %s (default: every one in the file)'
                    % ', '.join(CATEGORIES))
    ap.add_argument('--max-age', type=float, default=MAX_AGE)
    ap.add_argument('--min-queries', type=int, default=5)
    ap.add_argument('--min-listings', type=int, default=50)
    ap.add_argument('--groups', type=int, default=12)
    ap.add_argument('--seen', help='seen-list JSONL (default ~/carousell-scan/seen.jsonl with --record-seen)')
    ap.add_argument('--record-seen', action='store_true')
    a = ap.parse_args()
    rows, queries = load(a.cards)
    cats = a.category or [c for c in CATEGORIES if c in queries] + \
        sorted(c for c in queries if c not in CATEGORIES and c)
    seen_path = a.seen or (os.path.expanduser('~/carousell-scan/seen.jsonl') if a.record_seen else None)
    seen = load_seen(seen_path) if seen_path else None
    shown = []
    for cat in cats:
        lines, rs = board(rows, queries, cat, a.max_age, a.min_queries, a.min_listings, seen, a.groups)
        print('\n'.join(lines))
        shown += rs
    if a.record_seen and seen_path:
        os.makedirs(os.path.dirname(os.path.abspath(seen_path)), exist_ok=True)
        save_seen(seen_path, seen, shown, today_sgt())
    return 0


if __name__ == '__main__':
    sys.exit(main())
