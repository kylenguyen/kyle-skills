# Carousell app notes (Carousell 2.482.6, Android 13, 1080x2160)

What the scripts rely on, so a change in the app can be recognised. Account sign-up notes stay in the phone
skill's `known-apps.md`.

## Search

- **Search link:** `am start -W --activity-clear-task -a android.intent.action.VIEW -p com.thecarousell.Carousell
  -d https://www.carousell.sg/search/<url-encoded query>` lands on the results (`BrowseActivity`) in ~5-7 s.
  Typing takes 10-14 s. Without `--activity-clear-task`, a link fired at a running results screen is swallowed
  and the old grid reads as the new query. The link **ignores** `sort_by` and `price_start`/`price_end`.
- A search is proved by three things on one screen: the results window has the focus, the search field
  (`csv_et_input`) holds the query, and a result card or "did not match any listings" is on screen.
- **Typed fallback** (`carousell_search.py --typed`): tap `csv_et_input`, wait for the keyboard, CTRL+A + DEL,
  type one character at a time with 0.1 s gaps (the IME drops characters when the phone is busy; `input text`
  splits on spaces, so a space is `%s`), read the field back, Enter. A field holding `2x8gb kingstc` for
  `2x8gb kingston ddr4 2133` is the IME dropping characters: the script retries once.
- The field AND-matches every word (`rsl supreme 76` → nothing, `rsl supreme` → 255). Quotation marks are
  stripped. Suggestion rows ("mini pc in Desktops") scope a word to a category.
- One-off "Got it" overlays (`FeatureHighlightActivity`: "Expert search tips", "Save your frequent search") fire
  on a first search or filter; the scripts tap them away. A notification-permission dialog can follow.

## Sort (Filter sheet)

- Only the Filter sheet sorts: `filter_button` on the results opens "Filter and Sort" (`FilterActivity`).
  The sort chips sit in a group whose content-desc is `sort_by`; each chip's content-desc is its id (Best
  Match 1, Recent 3, Price High-Low 5, Low-High 4, Nearby 6) and the chosen one is `selected=true`.
  The bottom button (`btn_filter`) reads "See filtered results" until something changes, then "Apply".
  Back leaves the sheet without applying.
- **The sort persists** across every later search, by link or typed, even after the app is cleared. A sweep sets
  Recent once (~9 s) and restores Best Match at the end; `carousell_sort.py status` reads it (~4 s).
- An uncategorised search has no price field in the sheet. Prices are filtered on the board instead, which also
  keeps the comparables a cap would hide.

## Result cards

- Each result is a `card_product` holding `text_attribute_1` (title), `text_attribute_2` (price),
  `text_attribute_addition` / `text_attribute_3` (" · Like new"), `text_user` (seller) and `text_above_fold`
  (age). Ages read "17 minutes ago", "2 hours ago", "3 days ago", then "1w ago", "3w ago" (short form after a
  week). "Bumped" would be an old listing moved up: unknown age.
- **Promoted cards** carry `ivSpotlight` and the title's content-desc `listing_spotlighted`, and no age. On
  generic searches they are a quarter or more of the first screens (8 of 30 for "mini pc"). They never count.
- Two columns, ~4 cards per screen. The sweep's swipe (540,2000 → 540,420 over 700 ms) moves ~1.5 rows, so a card
  is often cut: its age on the bottom of one screen, title and price on the top of the next, same column. The
  scan joins them. A swipe that changes nothing is the end of the list.
- The top of a results page can hold a "Scroll-worthy picks" rail; it has no `card_product` nodes.
- Category chips scope results and can persist; a listing filed outside the chip's category will not show.
  "That's all for …" on a narrow query often means the chip is on.

## Listing page (`ListingDetailsActivity`)

- Title and price are `tvInfo` nodes; a `tvServiceTag` row ("Buyer Protection") sits above them. Details are
  `tvHeader` / `tvLinkText` pairs (Condition, Type, Category "In Computer Parts"); the Description follows the
  `tvInfo` "Description"; then "Meet-up: …".
- **"About this seller"** (`text_caption`) is on the page: seller name, "Professional Seller", rating ("5.0"),
  "121 reviews", "9 years" + "on Carousell". No profile visit is needed.
- A grey **Reserved** bar replaces Chat / Make Offer when the item is reserved: not buyable.
- Ads (`tv_ad_hint` "AD", `ad_container`, `rv_partner_ads`) sit between the description and the seller box.
- The bottom of the page is a "similar listings" grid that reuses the result-card ids. That is why cards are
  read only while `BrowseActivity` has the focus.
- No listing age was seen on the page in this build: the card age is the age.

## Share link

- `menu_share_listing` (toolbar, ~(903,157)) opens "Share this listing" (`CustomShareActivity`: Whatsapp,
  Download, Copy Link, Others). Copy Link puts `Check out '<title>', available at S$<price> on #Carousell:
  https://carousell.app.link/XXXX` on the clipboard.
- Android 13 has no shell command for the clipboard ("No shell command implementation"), and Others opens the
  MIUI chooser (`MiuiChooserActivity`, "Share this via"), which shows no text preview. So `carousell_link.py`
  pastes the clipboard into the results screen's search field (keyevent 279) and reads the field.
- Copy Link leaves the share sheet up: Back, Back returns to the results the listing was opened from.
- **Editing the search field empties the results grid** (the field shows its hint "Search Carousell" as its
  text, no cards), and the next `--open` then finds nothing. `carousell_link.py` therefore reopens the same
  search by link after reading (~5 s). ~25 s in all.

## Screen reads

- One `uiautomator dump` costs ~2.5-3.3 s on this phone; `--compressed` saves only ~0.3 s and drops nodes.
- A dump occasionally dies ("Killed", no XML); the scripts retry. "could not get idle state" comes from a
  per-second promo countdown on the home/Explore tab: read from a search or results screen instead.
- A dump taken while the feed is still moving after a swipe shows the old cards without their age line;
  `phone_ui.scroll_and_wait` waits out the fling before reading.

## When a script fails

- `SEARCH FAILED` / `LINK MISSED`: check `python3 ~/.hermes/skills/phone/scripts/phone_ui.py focus`. A system
  dialog or overlay on top: dismiss it (`phone_ui.py tap '^Got it'`, or Back once) and rerun. If links keep
  missing on a new app build, use `--typed` and tell Kyle the skill needs the change.
- `SORT FAILED`: the sheet layout changed. Run `carousell_sort.py status`; if the sort is stuck on Recent, set
  Best Match by hand (Filter → Best Match → See filtered results) and tell Kyle.
- `ABORT: two searches in a row failed`: the phone is not on Carousell (locked, unplugged, another app). Fix the
  phone, then rerun the same sweep command: it resumes.
- `PHONE BUSY`: another script holds `~/.cache/phone_ui.lock` (the message names it). Wait, then rerun.
- `LINK FAILED`: the message names the step. The results grid is blank after a failed run: rerun the search
  (`carousell_search.py "<query>"`) before the next `--open`.
- `PDP FAILED … no card titled like`: search the listing's distinctive title words first, then `--open` with a
  shorter regex and `--scroll 3`.
