---
name: pinduoduo-product-search
description: "Pinduoduo: verified SKUs, trusted sellers, best price."
version: 2.0.0
author: kyle-skills
license: MIT
platforms: [linux]
metadata:
  hermes:
    tags: [Shopping, Pinduoduo, Deals, Phone, Research]
    related_skills: [phone, marketplace-deal-scan, product-price-monitor]
---

# Pinduoduo product search

Find a product (or its parts / consumables) in the Pinduoduo app on the agent phone, then the **cheapest
trustworthy listing of that exact SKU**: pin the model, verify the SKU price on several shops' copies, rank the
sellers by trust, and reply with a shortlist where every pick has a working short link and a stated saving.

Two questions, in order: *which product* (model / variant / compatibility), then *which copy of it* (price across
listings). A wrong first answer makes the price comparison worthless; answering only the first is half a job, since
one product routinely sits at prices 2-3x apart on the same search screen.

This skill is installed read-only on pa1 from a pinned commit of kyle-skills: you cannot edit its files. When Kyle corrects how a
search should go, follow the correction, save it to memory, and tell him the skill needs the change.

`S=${HERMES_SKILL_DIR}/scripts` below. References, read when the step says so:
- `references/app.md` — the app's screens and traps: coupons, SKU sheet, shop identity, links, filters,
  laptops / mini PCs, and what to do when a script fails.
- `references/product-families.md` — model codes, compatibility traps and reference prices per product family.

## When to use

- "Find <thing> / the replacement part for X on Pinduoduo / PDD."
- "Best price / cheapest listing for X on PDD?", "is this a good deal?" — a deal sweep on one pinned SKU.
- Any PDD price question that ends in a purchase decision, including *which seller* to buy a model from.

Not for a standing price watch (`product-price-monitor`) or a multi-marketplace comparison
(`marketplace-deal-scan`), though this skill's trust tiers and link rules apply to both. For a general "find me X",
run this skill's PDD lane first, then check Shopee and Lazada.

## Kyle's standing preferences (non-negotiable)

1. **Correct part first.** The variant decides compatibility; a wrong-variant part is wasted even at S$1. Check the
   maker's own compatibility list before quoting; never assume sibling models share consumables.
2. **Trusted sellers only.** Official / flagship stores, or a visible strong record (high positive rate over
   hundreds of days, hundreds of reviews, repeat buyers, large store volume) — not the cheapest thin-review listing.
   When he adds a constraint, re-rank and say which earlier picks dropped out and why.
3. **Cheapest copy of the trustworthy ones, not the cheapest card.** Compare identical SKU rows across listings,
   verify the cheapest few, rank on tier then price. Quote the saving against the benchmark you verified, in S$ and
   %, computed with python. One verified listing with no price check is half an answer.
4. **Brand and spec named** in each bullet: brand, model code, material / count / size, and the SKU label the price
   belongs to. Say whether a pick is genuine OEM or compatible; no "compatible replacement" hand-waving when an OEM
   option exists.
5. **Every listing has a short link** (`is.gd/…`) on its own line, verified to open the exact listing. A scan
   without links is not finished.
6. **Fixed reply format** (below): bullets, S$ first with ¥ in brackets, one shortlist per variant, the pick called
   out, caveats stated, at most one closing question and only when a real fork exists.

## Procedure

1. **Pin the exact model** from the maker (compatibility FAQ or the product's `/specs/` page). Write down which
   consumables it uses and which sibling models are *not* compatible. Check `references/product-families.md` first.
2. **Sweep the copy set — at least 5 searches and 100 listings (Kyle's minimum):** exact model code; brand +
   model in the maker's own (usually Chinese) wording; the CN model-family name (`无双`, `小新`, `星Book`, `追觅`…);
   brand + grade / count token; and for a subsidised SKU the 百亿补贴 / Mega Save copy, which is a separate listing
   of the same goods.
   ```
   PDD_MUST=xiaomi,x20 PDD_EXCLUDE=plus $S/pdd_sweep.sh ~/pdd-sweep/<product>.json "小米X20扫地机配件" "C101 拖布" ...
   ```
   Per term, `pdd_search.sh` backs out to PDD's home, deeplinks the search, taps the `Brand`/`品牌` toggle by its
   own bounds, waits for `Branded products prioritized`, and parses 5 screens (`PDD_SCREENS`) with `pdd_cards.py`,
   appending to the file; then the deal board prints. `BRAND_MISS` means the toggle did not take — see
   `references/app.md`. Run `pdd_search.sh "<term>" <file>` for one more query, and run the same-model query once
   with `价格` sort (`pdd_open.py … --sort-price`) for a block-ordered ladder of every shop's copy.
   A lane is judged only after **≥5 searches, ≥100 distinct listings and ≥3 PDPs opened, one of them a 百亿补贴
   copy**. The board's first line says `COVERAGE ok` or `COVERAGE THIN`; while it is thin, add search variants
   (other wording, a sibling term, the part name alone, `价格` sort) rather than stopping. If 8 searches still give
   under 100 listings because every grid ends with `All search results have been displayed`, the market is small:
   say "thin market: N listings across M searches" in the reply. Never "nothing on PDD", never a judgement on less.
3. **Read the board, not the cards.** `$S/pdd_deal.py --cards <file> --must <tokens> --exclude <tokens>` keeps the
   pinned product, splits by quantity, collapses one listing read twice, and prints min / median / max per group plus
   the cheapest card with store-volume evidence (`--trust-store N` raises that bar from 10k sales). Tokens are
   **ASCII**: titles are machine-translated, so `--must 小米` matches nothing (`no group survived` then is not an
   empty market) — use `xiaomi`, and the English rendering of a nickname (金沙江 → `jinsha`, 新国标 →
   `new national standard`). The `Brand` toggle re-ranks but keeps other brands, so always filter. The median is
   the benchmark; a copy >25% under it is a flag (wrong grade, used, mixed-brand, or the cheapest SKU of a family
   listing) — verify it *first*.
4. **Seller gate before opening anything** (see *Trust*): keep flagship / high-volume cards, drop 20-70-sale shells
   whatever their price. `store=?` on the board is unknown, not untrusted — open those before ranking.
5. **For each candidate, in this order — open, link, SKU, shop:**
   - `$S/pdd_open.py "<term>" "<title regex>" [--brand] [--sort-price]` opens it by title (never a remembered y);
     `--goods-id <n>` re-opens one you already resolved.
   - `$S/pdd_link.py` right away, before any SKU tap (the link step needs the live share node, and `Almost Gone`
     listings vanish within the session). It prints `LINK`, `GOODS_ID`, `SNAPSHOT_CENTS`, `SHORT` and
     `SHORT_OK`. Only a `SHORT_OK` link may be quoted; record the `goods_id`.
   - Tap the buy bar **once**, dump for `Select specs` (a blind second tap hits `OK` and lands in checkout), then
     `$S/pdd_sku.py list` and `$S/pdd_sku.py tap "<exact row>"`. Trust a price only when `Selected:` changed;
     `NOCHANGE` means the tap missed (or the row is greyed out / sold out). The card price is the cheapest SKU;
     quote the row you priced, with its label and the `UNIT` figure.
   - Name the shop (SKU sheet `来自 <shop>`, else buy bar → `OK` → order summary, else `店铺`; see
     `references/app.md`). Back out with `keyevent 4`, one press at a time, re-dumping. **Never place an order.**
6. **Verify the cheapest 3-4 trusted copies** of the pinned row the same way, recording shop, store volume, review
   badge, stock and promo clock. Stop when the next untested cheaper copy is tier C, or the gap to the current pick is
   under 5% **and** under S$1.
7. **Reply** in the fixed format, then **log** in `~/work-log.md` (date SGT, what was searched, prices verified,
   listings compared, minutes saved).

## Deal rules

- **Comparison key — all five must match:** model code · variant / grade · quantity · condition (new, not
  `9成新` / `Renewed`) · authenticity (OEM / compatible / other brand). `1 Tube`, `Double Pack`, `12-Pack`,
  `U/S/C Grade`, `港台版`, `海外版` under look-alike photos are different products, not different prices.
- **Unit price decides packs.** A `Double Pack of 2 Tubes` at S$73.82 is S$36.91/tube — dearer than a S$32.70
  single. Quote the unit figure next to every pack price. Mixed sets (10 cloths + 2 brushes) get the composition, not
  a unit price.
- **A deal needs a named benchmark:** the flagship's price for the same row, the median of copies you verified, or
  the China reference price. "S$32.70 instead of S$42.66" is an answer; "cheap" is not. Do all arithmetic in python.
- **Prices have clocks.** `限购1件`, `1 left`, `Almost Gone`, a `即将恢复<list>元` revert price, a coupon rail or a
  券后 headline make a number conditional: name the condition next to it, and never use such a copy as the
  benchmark. The order-summary total is the verified number; coupons are per-account (`references/app.md`).
- **Quote ¥ next to S$** — S$ is an estimate at the rate the card/¥ pair shows (about ¥5.1 = S$1), never a
  remembered rate.
- **Saved sweeps are leads, not prices.** Card prices move within hours; re-sweep and re-verify before quoting
  anything from a saved file, and date it if you lean on it.
- **Twins:** the grid shows one listing as two cards with paraphrased titles. Confirm two candidates are different
  shops before writing "another shop sells it for X".
- **Mixed-brand rows:** a SKU row naming another brand (`Yonex S-Grade` in an RSL listing) means you cannot tell
  what ships. Skip that listing and say so.
- The flagship is not always the dearest — run the sweep before promising a saving either way.

## Trust

Tiers — pick on tier first, price second:
- **A — the brand's own shop.** `官方旗舰` on card *and* PDP, or `近N天100%好评` with store volume in the
  hundred-thousands. Default pick even at up to ~10% over the cheapest trusted copy.
- **B — authorised dealer / real specialty store.** `品牌授权` / `Officially Licensed by Brand`, or 10k+ recent store
  sales, 100+ positive PDP reviews and repeat buyers. The pick when ≥5-10% cheaper than the A copy for the identical
  row — say that is why.
- **C — no badge, <100 listing sales, random-pinyin shop name.** Never the pick. Quote only as the floor, with what
  it lacks: "S$29.90 in a 32-sale shop vs S$42.66 in the flagship".

Under ~3% apart is noise: take A. Over ~15% with tier-B evidence is real money: take B and explain the trade.
`pdd_deal.py` ranks price; trust is yours to supply.

Markers to quote, strongest first: `官方旗舰` on card and PDP; `近N天100%好评` on the card; the PDP trust row
(`N Positive Reviews`, `N Repeat Customers`, `Bestseller`, `N Favorites`); store volume (`本店已拼25.9万+件`,
`2.6M+ items sold storewide`) paired with the listing's own `N Sold` (a 30-sale listing in a 2.6M store is still
thin — say so); buyer protection (`Instant refund if not shipped`, `退货包运费`, `Authentic invoice`). A
`品牌授权` banner is an authorised dealer, never "official store". Red flags: no badge and <100 sales, no brand token
in the title, a price far under every other card. State the trust premium: "the extra S$0.60 is the review record".

## Compatibility

- Read the SKU label, not the title: count, material, condition (`9成新`, `[Renewed Edition]`, `二手`) and version
  (`港台版` / `海外版` / `国际版`) live only in the style row. Grade / letter suffixes are separate rows at separate
  prices, even when the title names them all.
- While the exact variant is unresolved, give one shortlist per variant, labelled, and ask for the one detail that
  decides it (e.g. which dock). Never merge variants into one price.

## Laptops and other categories without a pinned model

1. Sweep by brand + model (`联想小新`, `机械革命无界14`, `来酷14 N143C`), not category nouns (`游戏本`,
   `笔记本电脑` return white-label Pentium / N95 units — noise).
2. One pick per band — value 14", mainstream 16", gaming — with the config in the bullet; the same build sits
   40-70% apart across shops and the cheapest card is usually the 12GB/256GB row.
3. Skip `[Requires in-person signature for activation]` / 开箱核验 listings (a forwarder cannot pass the SN check, so
   the order is cancelled), and flag `Duoduo Pay Exclusive` (CNY only) next to the price.

Read `references/app.md` (*Laptops and mini PCs*) and `references/product-families.md` (*Laptops*) before such a
sweep.

## Response format

Bullets, no tables, S$ primary. Links bare on their own line (WhatsApp has no link labels), never a search or shop
page in place of the item.

```
*Seller: <shop name>* (<badge> — one line of evidence: volume, review rate, repeat buyers)
• <one line each on the shop's protection/shipping to SG>

*<variant label> — <short link>*
• <part> <count/spec> — S$<x> (¥<y>) — S$<unit>/<unit name>
• …(4-6 lines max, cheapest-to-most-useful order)

*Price check — same SKU elsewhere*   (mandatory when the pick is not the cheapest copy)
• S$<x> — <shop> (<badge / store volume / N reviews>) — <short link>
• S$<pick> — <shop> — the pick
• Saves S$<z> (<n>%) vs the median copy I priced (S$<m>)

*What I'd buy:* <the pick> — <one sentence why, including what its price costs or saves>

<Caveats: OEM vs compatible, stock depth, promo clock, which SKU row the link opens on>

<At most one question, only if a real fork remains>
```

The link's snapshot is the row the page opens on (usually the cheapest), not the row you priced: say which row it
opens on, and never quote the snapshot as the price.
