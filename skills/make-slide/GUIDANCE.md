# Slide-deck authoring guidance — FPG Brand 2026

Rules for turning a brief or source document into a deck spec that `scripts/build_deck.py` renders. The renderer owns all layout geometry, brand colour and typography; your job is content selection, slide composition, and writing. **A slide that needs more than the schema allows is a slide carrying too much — split it.**

## Global rules

1. **One clear message per slide.** Every content slide's `title` is a full-sentence assertion that *is* the message ("Reliability is trending the right way", not "Reliability update"). If you cannot write the sentence, the slide is not ready.
2. **Never overwhelm.** Hard caps enforced by the renderer: 4 columns/points/tiles/steps/icon-items per block, 6 agenda items, 6 timeline milestones, 6 table rows × 4 columns, 6 blocks per slide — and a total-height check that rejects any slide too tall for the canvas. Do not work around caps by cramming text into a single field.
   The renderer also **measures every text run** with the Inter metrics and checks it against the container it renders in: process chevrons grow to hold their tallest step (to a cap) and keep text clear of the notch and point; table rows grow to their tallest cell; KPI values must sit on one line; deck, section and slide titles fit two lines; quotes four; agenda items two. Text that cannot fit is a spec error naming the slide and the trim. After a build the **fit report** lists containers one re-wrap away from overflowing and slides using under a quarter of the canvas — act on every line.
3. **Visual over bullets.** A sequence → `process`. Dates → `timeline`. Numbers with meaning → `kpis` or `chart`. Comparison → `table`. Scannable concepts → `icons`. A real-world subject or a mechanism → `image` (photo or generated SVG). Reserve plain `columns`/`points` for genuinely non-visual content.
4. **Font floor.** All key content renders at ≥ 11 pt. If text doesn't fit, cut words, not point size.
5. **Fixed structure.** Title → agenda (auto-generated from the `agenda` list) → content slides → optional appendix (auto-prefixed with an Appendix divider). The renderer requires an agenda for decks with 3+ content slides.
6. **Evidence only for numbers.** KPI values, chart data and deltas come from the user's material. Never invent figures; if a number is missing, ask or drop the slide.
7. **Sections.** For decks with 3+ agenda items, open each agenda topic with a `section` divider whose `number` matches the agenda position (`"01"`, `"02"` …) and whose title echoes the agenda wording.
8. **Language.** Singapore English, DD MMM YYYY, SGD. Neutral business register: no first person, colloquialisms or anecdotes; rewrite conversational source, never quote it. One idea per sentence, ≤ 15 words, active voice, no hedges or lead-ins. Then apply the *Tone of voice* filter below.
9. **Parallel, non-overlapping siblings.** Sibling items — columns, points, agenda entries, tiles, steps, milestones, icon items — share one grammatical form: all noun phrases, all verb phrases, or all full sentences, never a mix. Siblings must also be mutually exclusive: if two items say overlapping things, merge them or sharpen the split.
10. **Editable after Google Slides import.** All content — text, tables, KPI tiles, charts, process/timeline shapes — lands in Google Slides as editable native elements. Icons, images and generated infographics import as fixed images.

## Brand rules the spec must respect

Colours, fonts and logo treatment are fixed in the renderer; nothing in a spec can change them. The points below are the ones that constrain what you write or draw.

**Colour roles.** Dark Blue `#002F6C` is the lead colour for headings, body and primary data. Red `#DA291C` is emphasis only — the renderer applies it to rules, kickers, deltas and highlighted steps/milestones/data. Never ask red to do body-text work. Dark Grey `#666666` is for muted text (labels, captions, sources).

**Palette for generated SVGs** (only these hex values):

| Colour | HEX | Use in an SVG |
|---|---|---|
| Dark Blue | `#002F6C` | Lead colour |
| Light Blue | `#0076A8` | Secondary elements |
| FairPrice Blue | `#005596` | Secondary elements |
| Red | `#DA291C` | The single emphasised element |
| Dark Grey | `#666666` | Muted lines and labels |
| Tile tint | `#F2F5F8` | Grounds |
| White | `#FFFFFF` | Grounds |
| Dark Red `#8A2B2B`, Pear Green `#A8AD00`, Kale Green `#658D1B`, Apricot Orange `#FF9E1B`, Pumpkin Orange `#D57800` | — | Only when a third hue is unavoidable, sparingly |

**Typography.** The renderer sets Inter on every run. Do not ask for another face or a smaller size. Mandarin or Tamil content needs separate brand fonts (Noto Sans SC / Noto Sans Tamil) that the renderer does not set — flag any such content to the user.

**Logo.** The renderer places the FairPrice Group logo (with brand line) bottom-left on every slide from `assets/logo.png` / `logo-white.png`. Never draw, retype or describe the logo or the brand line "Every Day, Made A Little Better" in any spec field or SVG. Avoid "every day"/"everyday" as filler wording.

**Business-unit logos.** If a slide shows more than one business-unit logo (FairPrice, Finest, Xtra, Unity, Kopitiam, Foodfare, Link…), the FairPrice Group logo must appear top-centre with the BU logos below it. Supply the lockup as a single `image` block on the one slide that needs it. FairPrice-only material does not need the Group logo.

## Tone of voice

Brand voice is **Genuine, Positive, Empowering**. Inside the neutral business register, use it as a rejection filter, not a style to imitate.

| Trait | Reject copy that is… | Example fix |
|---|---|---|
| Genuine | Blunt ("Costs are too high") or over-the-top ("Unprecedented savings") | "Cost per order fell 12% after consolidation." |
| Positive | Pessimistic framing ("Yet another quarter of incidents") or hyped ("Game-changing platform!!!") | "Incident volume fell for the third quarter." |
| Empowering | Dull ("This is the new process") or condescending ("Teams keep getting this wrong") | "Squads own KPI review from Nov 2026." |

Practical tests: state facts with their consequence, never their blame; prefer verbs that give the audience something to do; no exclamation marks; no superlatives without a number behind them.

## Spec schema

Top level: `title` (required), `subtitle`, `date`, `agenda` (list), `slides` (list, required), `appendix` (list), `output` (filename).

### Slide types

| Type | Use when | Required fields | Optional |
|---|---|---|---|
| `section` | Opening an agenda topic | `title` | `number`, `subtitle` |
| `content` | Any content slide — composed from blocks | `title` (the assertion), `blocks` | `kicker` (red eyebrow label, e.g. the section name) |
| `quote` | A statement that should land alone | `text` | `attribution` |

### Blocks

A `content` slide is `title` + `blocks`. Each block has a `block` kind, a `placement` (`"full"` default, or a `"left"`/`"right"` pair sharing one row), and its content fields. The renderer measures every block, flows rows top to bottom and vertically centres the group; an overloaded slide is rejected with an error.

| Block | Use when | Required fields | Optional |
|---|---|---|---|
| `columns` | 2–4 titled supports for the assertion | `items` [{`title`}] | item `body`, `icon`, `icon_color` |
| `points` | Up to 4 flat statements | `items` [strings] | — |
| `icons` | Concepts that should scan at a glance | `items` [{`icon`,`label`}] | item `body`, `icon_color` |
| `kpis` | 2–4 headline numbers | `tiles` [{`value`,`label`}] | tile `delta`, block `source` |
| `chart` | A trend or distribution | `chart` {`kind`: column/bar/line/pie, `categories`, `series` [{`name`,`values`}]} | chart `highlight` (category name or index); block `height` (2.5–4.6 in) when composing with other rows |
| `table` | Side-by-side comparison | `columns`, `rows` | `takeaway` |
| `process` | Steps in a flow (2–4) | `steps` [{`title`}] | step `body`, `caption`, `highlight_last` (default true → last step red) |
| `timeline` | Dated milestones (2–6) | `milestones` [{`when`,`text`}] | milestone `highlight` (red pin) |
| `callout` | The "so what" — a boxed takeaway | `body` | `title` |
| `text` | A short plain paragraph | `body` | — |
| `image` | Photo, generated SVG, infographic | `path` (.png/.jpg/.svg, relative to the spec file) | `height` (inches, default 3.0), `caption`, `credit` |

`icon_color` values: `blue` (default), `light-blue`, `red`, `grey`, `white`.

Placement grammar:

- Default `"placement": "full"` — the block takes the whole content width, on its own row.
- A `"left"` block must be immediately followed by a `"right"` block; they share one row. The left block may set `"width"` (fraction 0.35–0.65, default 0.5).
- Classic pairings: `chart` left + `callout` right; `image` left + `points`/`columns` right; `kpis` full + `callout` full. A `kpis` row plus a `chart` row rarely fits one slide — give the trend its own chart slide.
- 1–3 rows per slide is the sweet spot. If the renderer rejects the slide as too tall, split it — don't shrink content.

## Visual elements

**A visual must earn its place.** Use one when it makes the content faster to perceive — a concept that scans better as an icon, a mechanism that reads better as a diagram, a subject that lands better as a photo. Never add visuals as decoration; an icon on every column of every slide is noise.

Three sources, in order of preference:

1. **Bundled icons** (`icons` block, or `icon` on a column). ~60 line icons ship in `assets/icons/`, tinted to brand colours by the renderer. List the names: `python3 <skill dir>/scripts/build_deck.py --icons`. Pick the icon whose literal meaning matches the concept (`shield-check` for protection/compliance, `gauge` for performance, `users` for teams); avoid stretched metaphors.
2. **Generated SVG** (`image` block with an `.svg` path). Draw a flat SVG using only the palette table above: simple geometry, no gradients or drop shadows, no text baked into the SVG below ~16 px equivalent. Never draw the FairPrice Group logo, the grain motif or the brand line. Save it next to the spec JSON; the renderer rasterises it automatically. Prefer native blocks (`process`, `timeline`, `chart`) over a drawn diagram when one fits — native stays editable in Google Slides.
3. **Public web images** (`image` block with a downloaded `.png`/`.jpg`). Only from permissive-licence sources — Wikimedia Commons, Openverse, or an official FPG asset the user supplies. **Every third-party image needs a `credit`** (author / source / licence, e.g. `"Photo: J. Tan, Wikimedia Commons, CC BY 4.0"`). No verifiable licence → don't use the image. Never hotlink; download the file next to the spec. Photographs must show authentic, unstaged moments; non-posed people and real emotion; a cast that reflects Singapore's diversity; the brand as a supporting character (a store shelf, staff at work, a house brand in use) rather than a product shot; and a human connection in frame. Reject stock imagery that fails these tests even when the licence is fine.

Icon-specific rules: one icon per concept; don't mix icon-bearing and icon-less items within one `columns` or `icons` block; keep `red` tint for the single item the title's claim rests on, if any.

## Writing rules per block

- **Slide `title`**: a full-sentence assertion, ≤ 15 words. `kicker` ≤ 3 words (renders uppercase red) — use it for the section or topic name when orientation helps.
- **`columns`**: titles ≤ 4 words; bodies 1–2 sentences, ≤ 30 words.
- **`icons`**: labels ≤ 4 words; bodies ≤ 15 words. The icon carries the concept; the body only sharpens it.
- **`kpis`**: `value` is the number alone (`"99.9%"`, `"-38%"`, `"2.1d"`); `delta` carries direction + comparison (`"▲ 0.4 pt YoY"`); `label` ≤ 3 words (renders uppercase). Put the unit or currency in the label, not the value — in a 4-tile row a value beyond about 6 characters reaches the tile edge at 30 pt. Always cite `source` when the user's material names one.
- **`chart`**: prefer `column` for time buckets, `line` for continuous trends, `bar` for ranked categories, `pie` only for shares of a whole with ≤ 4 slices. One series unless comparison is the message. Pair every chart with a `callout` (placed right) or follow-on `text` carrying the "so what". Sort `bar` categories by value, largest first, unless naturally ordered (time, sequence); consistent decimal places and one unit per chart; state the unit in the series name or title, not on every value. The renderer keeps column/bar baselines at zero and direct-labels single-series charts (no legend). When the title's claim rests on one category ("Q3 drove the spike"), set `highlight` to that category — the renderer colours it red and mutes the rest; a highlight the title doesn't talk about is decoration.
- **`process`**: step titles are verbs ("Design", "Verify"). Bodies ≤ 12 words.
- **`timeline`**: `when` short (`"Sep 2026"`, `"Q1 FY27"`); `text` ≤ 10 words; `highlight` the milestone that matters most (usually the last or the decision point).
- **`table`**: first column is the dimension being compared and renders bold. Rows beyond 6 belong in the appendix or a second table slide.
- **`callout`**: `title` ≤ 4 words ("So what", "Risk", "Decision needed"); `body` ≤ 40 words.
- **`quote`** (slide type): ≤ 25 words. At most one per deck, as opener-after-agenda or closer.
- **`image`**: `caption` states what the reader should see, ≤ 15 words; `credit` is attribution, not commentary.

## Consistency checklist (run before delivering)

1. Read only the slide titles in sequence — do they tell the complete story on their own, in a logical order? If a title doesn't advance the argument, rewrite it or cut the slide.
2. Every content slide's title a one-sentence assertion of its message?
3. No slide exceeds the caps; nothing crammed to dodge them; the renderer accepted every slide's height; the fit report is clean, or each remaining line is justified in the reply?
4. Agenda wording matches the section dividers, in order?
5. Every number traceable to the user's material?
6. Every chart paired with a callout or takeaway; every KPI block a source (when available)?
7. Chart hygiene: bar categories sorted by value (unless naturally ordered); decimals and units consistent within each chart; any `highlight` names the category the title's claim rests on?
8. Every visual earns its place — icons match their concepts literally, images show something text couldn't, nothing is decoration? No mixed icon/icon-less siblings?
9. Every third-party image carries a `credit` with source and licence?
10. Sibling items grammatically parallel and non-overlapping on every slide?
11. Red used only where the renderer puts it — nothing in the spec asks red to do body-text work?
12. Dates DD MMM YYYY; Singapore English; neutral register; every sentence one idea, ≤ 15 words, no hedges or lead-ins?
13. Tone filter passed on every sentence — nothing blunt, hyped, pessimistic, dull or condescending; no exclamation marks; no unquantified superlatives?
14. No field retypes the brand line or draws the logo; any BU logos appear under the Group logo, top-centre; photographs meet the art-direction tests?
15. Any Mandarin or Tamil text flagged to the user?
16. Preview sheets from `scripts/preview_deck.py` reviewed once: no text touching a shape edge, no overlapping elements, no slide that reads as empty?
