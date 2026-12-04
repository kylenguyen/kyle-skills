# Pinduoduo app on the agent phone — screens, traps, recovery

Package `com.xunmeng.pinduoduo`, English/SG build 8.31.0, S$ storefront. Screen layout figures are for the
1080x2400 screen. Every screen read and wait goes through `~/.hermes/skills/phone/scripts/phone_ui.py` (`dump`,
`text`, `find`, `tap '<regex>'` by the node's own bounds, `wait`, `gone`, `changed`, `focus`, `wait-focus`); never
a raw `uiautomator dump`, a fixed `sleep`, or a remembered x/y.

## Install and login

- Not on Google Play, and MIUI blocks `adb install`: install from Xiaomi GetApps
  (`market://search?q=%E6%8B%BC%E5%A4%9A%E5%A4%9A` → *Install* → *Install* in the "Lite mode" dialog).
- Login is by phone number (+65, no leading zero). The code arrives **over WhatsApp** from "拼多多集運", not SMS.
  That chat holds every past code: take only the one whose clock time matches the minute you triggered it. An
  unexpected newer code means someone else tried to sign in — never use it; report the times to Kyle.
- The app drops back to `LoginActivity` between sessions, and every deeplink then bounces off the login wall: read
  `mCurrentFocus` (`phone_ui.py focus`) before a sweep.
- No email login or binding (Linked accounts offers WeChat only). Duoduo ID: Settings → Account & Security.

## Navigation

- PDD's home is `HomeActivity` (current builds; `MainFrameActivity` on older ones). The scripts accept both.
- **Search by deeplink**: `pinduoduo://com.xunmeng.pinduoduo/search_result.html?search_key=<url-encoded>`. ASCII
  typed through the IME gets mangled and Chinese cannot be typed. Reopen a known listing with
  `.../goods.html?goods_id=<n>` (`pdd_open.py --goods-id <n>`).
- A search deeplink fired over a results screen is **swallowed** ("intent has been delivered to currently running
  top-most instance") and the old grid reads as the new query. Back out to home first (the scripts do), and check one
  title against the term. Backing out to the MIUI launcher is recoverable: relaunch, then back presses.
- A mixed CJK + ASCII term with a space can land on the **search suggestions** page: the field is filled but not
  submitted. Tap the field (text == the term, y≈148) and send `keyevent 66`. When matching a card title, pass
  `min_y≈330` — the query in the search bar matches title patterns too. `pdd_open.py` does both.
- To open a share link on the phone, pin the package: `adb shell am start -a android.intent.action.VIEW -d '<url>'
  -p com.xunmeng.pinduoduo`. Without `-p` it opens in the browser, which shows its own "open 拼多多" prompt.
- Back presses come in bursts and walk every PDP opened this session; from checkout two presses can overshoot. Press
  once, dump, decide. A back out of a SKU sheet can land on a **stale sheet from an earlier listing** (focus stays
  `NewPageActivity`, different product and ¥): confirm title and price after every back.

## Search results

- **The `Brand` / `品牌` toggle** (label `Brand` on this build; match either) sits at `[778,247][882,298]`, left of
  `Filter`. It re-ranks to `Branded products prioritized` + `Platform Picks` and makes the `官方旗舰` /
  `近N天100%好评` badges show. It is not a brand filter — other brands stay. A new search clears it. Manual form:
  `phone_ui.py tap '^(Brand|品牌)$'`, then `phone_ui.py wait 'Branded products prioritized'`. A coordinate copied
  from a `text` line has landed on a product card and opened a PDP.
- Narrow terms (laptop models) sometimes show no `Brand` toggle, only Relevance / Price / Sales / Filter.
- A branded grid is small (~6 large cards a screen) and ends with `All search results have been displayed`: that
  footer means the set is exhausted. Stop and run the next query.
- The grid reshuffles on every identical query (one listing at y≈403 on one pass, y≈1156 on the next) and a swept
  listing can be missing from a re-run. Re-run the query that produced it, or reopen by `goods_id`.
- **`价格` sort is block-ordered, not numeric**: accessories first, then listings in price blocks that climb and
  jump. Don't conclude "nothing cheaper" from the first row. An exact-model search ranks an ad from a pricier shop
  first, so sort by 价格 before quoting from one.
- **Filter (筛选)**: price range in **CNY** (buckets plus Lowest/Highest boxes), brand list, ships-from region.
  Sort by 销量 for sales; 综合 (relevance) is ad-first. A new term clears filters.
- Cards print shop reputation next to the price (`本店已拼N件` recent store sales, `全店总售N万件` total, sometimes
  `品牌授权`): filter on it before spending a shop-page visit; the cheapest cards often come from shops with 19-36
  sales in total.

### Card templates (what `pdd_cards.py` parses)

- **Two-column grid** (accessories, mini PCs): `text` truncates at ~10-14 chars, the full title is in
  `content-desc`; `Est. S$` sits below the title in the same column (`x<536` left).
- **Single-column grid** (laptops, ~5 cards a screen): the full title is `text` on one wide row (x≈402-1047), then
  badges, spec chips (`AMD Ryzen 7 7445HS`, `60Hz` — never titles), then the price row: `Est. S$` marker at x≈402-541
  with the number to its right (crossing x=536) and `N Sold` / `本店已拼N件` further right.
- The parser scopes the marker by column but takes the number nearest the marker. Symptoms of a parser problem:
  `-- 0 cards` on a screen that visibly has products, or pairs of different listings at identical prices (a marker
  matched on y alone hands the right card its neighbour's price).

## Product page (PDP) and SKU sheet

- **Card price is an estimate; the ¥ figure is the price.** The PDP bar (`（¥4199）Discount price | Platform
  Subsidy`, `（¥6789）Group Buy Price | Mega Save · Duoduo Pay discount ¥1210`) is already net of the subsidy.
- **The config lives in the SKU sheet.** Tap the buy bar (right half of the bottom bar, y≈2086-2160) **once**, then
  dump for `Select specs`. The sheet shows `Est S$…(¥…)`, `Selected: …`, the style rows and `OK`.
- **`OK` sits at y≈2105-2160**: a tap on the last visible row there fires Buy Now into the address page
  (`手动添加收货地址`). `pdd_sku.py` refuses rows below y=2080. Out of checkout: `keyevent 4` twice, re-dumping.
- Rows print no price: a tap re-prices only the header and rewrites `Selected:`. Byte-identical header after a tap =
  missed tap **or a greyed, sold-out row** — screenshot and check the highlight moved. If the advertised chip's row is
  grey, the headline is unbuyable today: name the build the price really buys.
- The sheet's **first opening can show the list price** (`¥9999`) and the second the promo (`¥6799` +
  `限时直降3200元`): re-open and re-read before quoting. `直降N元` = list minus N.
- The sheet prints the clock and cap the card hides: `即将恢复<list>元` (reverts when the campaign ends) and
  `#限购1件`. Quote the promo price with its revert price and cap.
- Scroll the sheet with `pdd_sku.py scroll down|up N` (one swipe passes 4-6 rows).
- **A PDP with a live countdown or video never idles**: every dump fails with `could not get idle state`, so
  `pdd_sku.py list` and `phone_ui.py text` die while the sheet may be open. Take `adb exec-out screencap -p` and read
  `Selected:`, `Est S$…(¥…)`, `限时秒杀`, `预售 <date>前发货`, `限购1件` and stock with vision. Budget one screenshot per
  PDP, not five failed dumps first.
- `pdd_sku.py list` printing `PRICE ? ? | ?` means the sheet never opened (the dump is the bare PDP). Re-open with
  `pdd_open.py` and tap the buy bar once, or read the PDP price off a screenshot and label it the PDP price, not a
  verified row.
- The PDP body below the price is promo images; spec banners need a screenshot.
- Used stock hides in the label: `9成新`, `9% new`, `[9 New] Lightly used`, `二手`, `original box and accessories`,
  `(Renewed Edition)` (Honor: refurb, not a colour). Read the whole `Selected:` row before calling a pick new.

## Shop identity

The PDP shows only badges and promo art (`Official Genuine`, `官方授权店`), not the shop. In this order:
1. The SKU sheet's `来自 <shop>` header, when present.
2. Buy bar → `OK` → the line above `手动添加收货地址` in the order summary (`… Official Flagship Store`,
   `… Specialty Store`, plus `Duoduo Pay only` when relevant). The summary prints the item total before any address
   exists. A brand store may print only the brand (`小米`) over an `Authentic Brands, Amazing Prices` strip — then:
3. The PDP's `店铺` button (x≈91, y≈2120): a brand page under the brand's own name with `品牌介绍` and
   `该品牌累计热销N万+件` is the brand's own shop (tier A); a shop page prints its name at y≈250 with
   `N items sold in our store recently`. A `店铺` tap that changes nothing, or changes the title, hit a recommended
   card: re-dump and read the page title before retrying.

## Coupons and the real price

- A `券后` / with-coupon headline (`Last 1 day ¥3749 券前¥4499` plus coupon chips) is a claim teaser: nothing comes
  off until the coupon is in the account. Check You → Coupons first; "No coupons yet" means the order total will be
  the `券前` figure. Quote a coupon price only as "if you claim both before the campaign ends".
- Coupons, 国补 / 补贴 eligibility and claim rails are per-account: a lower price on Kyle's own phone is not wrong
  because this account cannot see it. Give both figures (your verified total, his claim-eligible one) and the claim
  steps; only the Pay screen counts.
- A `Discount -¥30` line beside a flash price is the same drop already in the total; in
  `Total¥205…Platform Discount ￥30(¥205)` only the `(¥N)` is payable. A footer `Official discount by Mega Save &
  Duoduo Pay. Duoduo Pay only` means the payment discount is already inside the ¥ figure.
- Site-wide 超级满减 (every ¥200 → ¥30) is not an item coupon and usually excludes 百亿补贴 SKUs.
- Full discount audit: My coupons, the PDP coupon rail, 超级满减, then the order summary. All empty and the total equal
  to the PDP ¥ = final for this account.

## Links (what `pdd_link.py` does, and manual recovery)

- 分享 (top right, ≈1011,142) → `Copy Link` (share sheet row at ≈341,2009) gives
  `https://mobile.yangkeduo.com/goods1.html?ps=…` (also `goods2.html`).
- The clipboard is unreadable from the shell (`cmd clipboard get-text` unimplemented, `dumpsys clipboard` empty).
  Paste with `keyevent 279` into an **empty** home search field (`Search for items you want`, ≈570,149) and read it
  back. Pasting over a query concatenates and mangles the token, which then 307s to the homepage. A relaunch restores
  the last PDP instead of home, so use back presses. A home promo sheet (`你有1笔补贴奖励待领取`) can cover the field:
  `keyevent 4` once and re-dump.
- Check: `curl -sS -o /dev/null -w '%{redirect_url}' -A 'Mozilla/5.0 (Linux; Android 12)' '<link>'` must 307 to
  `goods_id=<n>` with `_oak_share_snapshot_num=<cents>`. The snapshot is the row the page opens on; a snapshot far
  from every row of the listing you priced means a different shop's copy — re-tap the card and re-share.
- Shorten: `curl -sS "https://is.gd/create.php?format=simple&url=<urlencoded>"`. Follow the short link through both
  hops (`curl -sSL -o /dev/null -w '%{url_effective}'`): is.gd 301s to the `ps=` link, which 307s to `goods_id`. A
  short link ending on the PDD homepage is a broken token.

## When a script fails

- `BRAND_MISS`: re-dump, tap the `Brand` node by its own bounds, wait for the chip, then re-run `pdd_cards.py`
  (`--term`, `--out` as before). The cards printed after a miss are unranked.
- `pdd_open.py` title miss: it matches the freshly translated title, so a fragment from an earlier sweep can miss a
  card that is on screen. Tap ~40 px above that card's own `Est. S$` node in the same column instead; no price node
  for the card = no safe tap, re-issue the deeplink.
- `FAILED: could not get back to PDD home`: read `phone_ui.py focus`. A login wall or a stuck dialog is the usual
  cause.
- `could not get idle state`: see the countdown note above.
- `SHORT_BROKEN` / no `goods_id`: the paste was dirty or the share node went stale. Reopen the PDP
  (`pdd_open.py --goods-id`) and run `pdd_link.py` again before anything else.

## Laptops and mini PCs

- Brand and model queries, not categories: `laptop` / `游戏本` return white-label Alpha / EAGET / Orico / Haier /
  "Core Flagship 2026" units with old CPUs behind big badges; anything absent from the brand filter is noise.
- **Brand + CPU** (`机械革命 7735HS`) answers "which model of this brand has the chip"; **CPU alone** returns cheaper
  white-label units with the chip, so filter by brand before pricing. **Brand + exact model** + 价格 sort finds the
  cheapest shop for one model.
- Multi-model listings are the norm (`Xiaoxin 14/Pro 14`, `MateBook D14/D15`): the card price is the cheapest row
  inside, and the title's CPU is often not the default row's. Tap the CPU / RAM rows and re-read `Selected:`.
- Cross-border to SG shows as `Seller ships -> Auto-consolidation -> Singapore`; the international leg is quoted only
  once an SG address exists. 百亿补贴 laptops are often `Duoduo Pay only` and carry 开箱核验 (skip for SG).
- `预售` / pre-order with a ship-by date (`11月19日前发货`) is a third clock on the price: quote it.
- **Mini PCs** are a two-column grid (`tv_title` short, full title in `content-desc`). Latin brand queries
  (`Beelink`, `GMKtec`) return junk; use the hanzi brand or the transliteration seen in titles (零刻 `Lingke`, 铭凡
  `MingFan`, 极摩客 `JiMoKe`, 天钡 `TianBei`). `迷你主机` is ~70% accessories until 筛选 → Lowest `400` (CNY) →
  Confirm. The card price is almost always the **barebone** row (`准系统`, no RAM / SSD); the configured build costs
  1.6-2.0x.
