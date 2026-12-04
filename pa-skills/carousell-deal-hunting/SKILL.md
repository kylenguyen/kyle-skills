---
name: carousell-deal-hunting
description: "Carousell deals: fresh like-for-like bargains, verified sellers."
version: 3.0.0
author: kyle-skills
license: MIT
platforms: [linux]
metadata:
  hermes:
    tags: [Shopping, Prices, Carousell, Deals, Phone]
    related_skills: [phone, marketplace-deal-scan, product-price-monitor]
---

# Carousell deal hunting

Find listings on Carousell (Singapore) that are exceptional value for their spec, fresh, and from a real
seller, using the Carousell app on the agent phone (carousell.sg is Cloudflare-walled in the browser).
Kyle does **not** want the average price: he wants the one listing that clears all three gates below,
or a plain "nothing today".

This skill is installed read-only on pa1 from a pinned commit of kyle-skills: you cannot edit its files. When Kyle corrects how a
search should go, follow the correction, save it to memory, and tell him the skill needs the change.

`S=${HERMES_SKILL_DIR}/scripts` below. References, read when the step says so:
- `references/categories.md` — the watchlist: what each category searches and what counts as like-for-like.
- `references/app.md` — the app's screens, what the scripts rely on, and what to do when one fails.
- `references/spec-ladders.md` — what plausible prices looked like (context for the bait test, never targets).

## When to use

- Kyle asks for Carousell deals on a watchlist category, or what something is worth *as a buy* there.
- Judging one listing: is it exceptional for the spec, and is the seller real.
- The 07:00 SGT daily run (below).

## What counts as a deal (Kyle's rules)

A hit clears all three:
1. **Fresh: listed in the last 2 weeks.** This applies to comparables too: a deal is judged only against
   listings from the same 2 weeks, never against old posts (mostly sold or parked) or a remembered price.
   If a prompt says 30 days, 2 weeks wins.
2. **Genuine seller:** rating and review count visible, account older than a few months, a description
   written by someone who has the item. Zero reviews plus a big discount is bait. A Professional Seller badge
   with 4.5+ stars and 10+ reviews is the low-risk end.
3. **Exceptional for the spec:** about 25% or more under the cheapest *like-for-like* listing in the same sweep
   (`references/categories.md` says what like-for-like means per category).

**Bait test:** more than ~50% under the next comparable, or a spec that cannot match the price (32GB DDR5 at
S$43), is bait, a per-stick price, a barebone or a buyer until the listing page proves otherwise.

**Coverage minimum (Kyle): 5 searches and 50 fresh listings per category** before judging it. The board
says `COVERAGE ok` or `COVERAGE THIN`. If a category's whole search list still gives under 50, say "thin
market: N fresh listings across M searches" — never "nothing on Carousell" on less.

## Procedure

1. **Sweep one category per call:**
   ```
   python3 $S/carousell_sweep.py --category minipc            # minipc | macbook | ddr5 | ddr4
   python3 $S/carousell_sweep.py --category ddr5 --query "ddr5 6400 sodimm"   # plus a one-off search
   python3 $S/carousell_sweep.py --query "steam deck oled" --label steamdeck  # one-offs, no category
   ```
   It opens each search by link (typing only if the link fails), sorts newest first once, reads cards until
   they pass 2 weeks old, and repeats down the category's search list until the minimum is met. Each call
   stops starting searches after ~2 minutes (Hermes kills a command at 180 s):
   - `RESUME:` — run the **same command** again; the day's file (`~/carousell-scan/<date>-<label>.jsonl`)
     remembers what was searched, so nothing repeats.
   - `PHONE BUSY:` — another phone job holds the lock; wait a minute and run it again.
   - `FAILED` / `ABORT` — see `references/app.md` (*When a script fails*). Never fall back to remembered taps.
   The sort persists in the app, so each call puts Best Match back when it ends. When several calls follow
   each other, pass `--keep-sort` to all but the last; if a session ends after a `--keep-sort` call, run
   `python3 $S/carousell_sort.py best`.
2. **Read the board, not the cards.** Per category: the coverage line, what was dropped (promoted cards, older
   than 2 weeks, buyers/junk, off-category), then like-for-like sets with the cheapest first:
   `CANDIDATE 31% < S$900` (25%+ under the next one), `NEAR MISS` (10-25%), `BAIT?` (over 50%),
   `cheapest` (under 10%), `no comparable` (a set of one: never invent a gap; `nearest set` gives context).
   Flags: `PER-STICK?` (a kit title: the price may be each), `BAREBONE` (add RAM + SSD + OS before comparing),
   `INTEL?` (a "15-inch MacBook Pro" is a 2019-or-older Intel machine), `NEW` / `DROP from S$x` / `SEEN`.
   `UNPARSED` lists listings whose title omits the spec: judge them by eye, they are not duds.
   `python3 $S/carousell_deal.py --cards <file> --category <cat>` reprints a board from a saved file.
3. **Open every candidate before reporting** (the card hides the variant, the price basis and the seller):
   ```
   python3 $S/carousell_search.py "<distinctive words from the title>"
   python3 $S/carousell_pdp.py --open '<title regex>' --scroll 3
   ```
   It prints the details (condition, type), tags, STATUS (`RESERVED` = not buyable: evidence only, never a
   pick), the seller box (rating, reviews, years on Carousell, Professional), the meet-up and the description,
   plus `WARN` lines (per-stick price, barebone, iCloud lock, battery cycles, not for sale, faults, several
   variants). Read the description's per-config lines yourself: a multi-variant listing fronts its cheapest row.
   Open at most ~8 listings per category, in board order.
4. **Seller gate** from the PDP: under ~4.5 stars, under ~10 reviews, or a zero-review account on a big
   discount = pass, or report it only as bait.
5. **Link** each listing that goes in the report, while its page is open: `python3 $S/carousell_link.py`
   prints `LINK https://carousell.app.link/…` (~25 s, so only for reported listings). Quote that short link;
   never a search page. It ends on the results of `RESULTS '<query>'` (the search it reopens after reading the
   link), so the next `carousell_pdp.py --open` works from there. Never read the clipboard by hand.
6. **Close the phone** before replying, even after a failed run (after `carousell_sort.py best` if the last
   sweep had `--keep-sort`). It is a bash script, not Python:
   ```
   bash ~/.hermes/skills/phone/phone.sh home     # closes Carousell, home screen, screen off
   ```
7. **Reply** (format below), then **log** in `~/work-log.md` (date SGT, categories and searches covered,
   hits, minutes saved).

## Reporting

- One block per hit: price, exact spec, the value line from the board ("S$620 vs S$900 for the next
  8845HS 32GB/1TB, 31% under"), seller with rating/reviews/years, why it is genuine, the short link on its
  own line.
- Say what the cheapest live comparables were: that is what makes "exceptional" checkable.
- A cheapest-of-its-kind listing 10-25% under is a one-line *near miss* with its arithmetic, never a headline.
- Bait gets its own one-liner with the reason. If nothing clears the bar, say so with the two or three closest.
- State the sweep time (SGT), the categories and the coverage line of each.

## Daily unattended run (07:00 SGT cron)

The cron prompt names the categories (and sometimes one-off items); this skill carries the method.
- Order: `minipc`, `macbook`, `ddr5`, `ddr4`. One call per category with `--record-seen` (and `--keep-sort`
  on every call but the last); repeat a call while it says `RESUME:`. Then the candidates' PDPs and links,
  then `bash ~/.hermes/skills/phone/phone.sh home` (step 6), then the report.
- `--record-seen` keeps `~/carousell-scan/seen.jsonl`: report a listing again only when the board says `NEW`
  or `DROP`. `SEEN` listings were in an earlier report.
- Wake is handled by the sweep. If the phone is unplugged or shows a PIN lock, the run fails: deliver that.
- If the prompt asks for `scripts/shortlist.py`, it is the same board (`carousell_deal.py`).

## Pitfalls

- **Per-stick pricing is the most common false positive.** "2x8GB … S$45" was S$45 *each*; any 2x/4x/kit
  title needs the description's price basis before it counts.
- **Multi-variant listings** ("8/16/32GB", "[CLEARANCE] DDR4 32GB 16GB 8GB") show the cheapest variant's price.
- **Barebones** are a different product from the same model complete; price the missing parts from the same
  sweep's RAM listings before comparing.
- Buyers ("WTB", "We buy") and "not for sale" price anecdotes are dropped by the board; on a PDP, a `WARN`
  line catches them.
- MacBook deal-blockers: iCloud/activation lock, no charger, screen replaced, battery cycles; compare RAM and
  SSD tier before the chip.
- The search field AND-matches every word: a narrow query returning nothing means "no listing has all these
  words", not "none on Carousell".

## Scripts

All run as `python3 $S/<script>`; each prints one line per result and exits non-zero naming the step that
failed. Every screen read goes through the phone skill's `phone_ui.py`; none uses a remembered coordinate.

- `carousell_sweep.py` — the whole sweep for a category (phone lock, search link, Recent sort, scan, board).
- `carousell_search.py` — land on results for one query (link, typed fallback with `--typed`).
- `carousell_scan.py` — read the results screen that is up into a sweep file.
- `carousell_sort.py recent|best|status` — the Filter sheet's sort.
- `carousell_deal.py` — the deal board from a sweep file (offline). `shortlist.py` is the same, old name.
- `carousell_pdp.py` — open and read one listing page.
- `carousell_link.py` — the listing's share link.
- `carousell_ui.py` — shared screen knowledge (not run directly).
