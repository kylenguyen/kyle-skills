---
name: create-slide
description: Generate an FPG-branded slide deck (FPG Brand 2026 style, per the FairPrice Group Brand Playbook) as a .pptx for Google Slides import, from a free-form brief, pasted notes, or a Google Doc/Drive link. Use when the user asks to create, draft, or generate a slide deck, presentation, pptx, or "slides" for an FPG audience, or wants notes/a document turned into a presentation.
---

# FPG slide-deck generator

Produces a 16:9 FPG-branded .pptx for Google Slides import. You author a deck-spec JSON; `scripts/build_deck.py` renders it and enforces the brand, layout and text-size rules. The renderer measures every text run with the bundled Inter metrics, sizes each box, chevron, tile and table row from the words it holds, rejects text that cannot fit its container, and prints a **fit report** after each build. Content slides are composed from **blocks** (columns, points, KPIs, charts, tables, process, timeline, icons, images, callouts) placed full-width or in left/right pairs. Block vocabulary, spec schema and writing rules are in `GUIDANCE.md`. **Read `GUIDANCE.md` in full before drafting the outline.** A worked spec is bundled as `EXAMPLE.json`.

## Inputs to gather from the user

Ask for whatever is missing; never invent content:

1. **Source material** — a brief, pasted notes, or a Google Doc / Drive link (read it via the Google Drive connector).
2. **Audience and purpose** — who sees this deck and what decision or takeaway it drives.
3. **Numbers** — any KPI values, chart data, or dates come from the user's material only. A missing number is a question back to the user, never an estimate.
4. **Deck title, subtitle, and date** for the title slide.

## Workflow

1. Read `GUIDANCE.md`.
2. Digest the source material. Propose a slide-by-slide outline in chat: for each slide its one-sentence message, the blocks it will use, and any visual (icon set, generated SVG, sourced image) with why it earns its place. **Wait for the user's approval of the outline before generating anything.**
3. Check dependencies: `python3 -c "import pptx"` (if missing, `pip install python-pptx`); if the deck uses icons or SVG images, also `python3 -c "import resvg_py"` (if missing, `pip install resvg_py`). Confirm `<skill dir>/assets/logo.png` and `logo-white.png` exist; the renderer refuses to build without them. Confirm `<skill dir>/assets/fonts/Inter-Regular.ttf` and `Inter-Bold.ttf` exist; without them the renderer warns and estimates text instead of measuring it.
4. Prepare visual assets in the working directory:
   - **Icons** come bundled — list available names with `python3 <skill dir>/scripts/build_deck.py --icons` and reference them by name in the spec.
   - **Generated illustrations** — draw flat brand-palette SVGs (rules in GUIDANCE.md) and save them next to the spec JSON.
   - **Web images** — only from permissive-licence sources (Wikimedia Commons, Openverse, or user-supplied FPG assets); download the file next to the spec and record author/source/licence in the block's `credit` field. No verifiable licence, no image.
5. Write the deck-spec JSON (schema in GUIDANCE.md, worked example in `EXAMPLE.json`) to the working directory as `<Topic> — deck spec.json`.
6. Run `python3 <skill dir>/scripts/build_deck.py "<Topic> — deck spec.json"`. Fix any spec errors it reports — the error messages name the slide and say what to split or trim. Then read the **fit report** it prints: each `fit:` line names a slide and a container that is one re-wrap away from overflowing, or a slide that uses under a quarter of the canvas. Act on every line (cut words, split, or add the visual that earns its place) and re-render; if a line stays, say why in your reply.
7. Run `python3 <skill dir>/scripts/preview_deck.py "<Topic> — Deck v<0.x>.pptx"`. It writes contact-sheet PNGs beside the deck (six slides per sheet). Look at each sheet once and check for text touching a shape edge, elements overlapping, and slides that read as empty. With LibreOffice installed the preview is exact; otherwise it is a wireframe drawn from the same geometry and metrics, which is faithful for layout and text fit but shows charts as placeholders. Fix the spec and re-render; one pass is normally enough.
8. Run the consistency checklist at the end of GUIDANCE.md against the spec. Fix every failure and re-render.
9. Output file: `<Topic> — Deck v<0.x>.pptx` in the working directory. Tell the user: in Google Slides, File → Import slides (or upload the .pptx to Drive and open with Google Slides). Summarise the deck structure in your reply.

## Hard rules

- One clear message per slide; the slide `title` is that message as a full-sentence assertion. If you cannot state it in one sentence, restructure before rendering.
- Respect the renderer's caps (4 columns/points/tiles/steps/icon-items per block; 6 agenda items, timeline milestones, table rows), its per-slide height budget and its per-container fit checks. When it rejects text or the fit report flags a container, cut words — never cram text into fewer fields, ask for a smaller size, or work around the shape. Split into more slides or move detail to the appendix.
- All numbers from user-supplied material only.
- Fixed structure: title → agenda → content → optional appendix. The renderer inserts the agenda and appendix-divider slides automatically from the spec.
- Never edit the renderer's colours, fonts, logo or sizes per-deck. Needs beyond the block vocabulary are a skill change, not a one-off hack.
- The logo is a picture asset, never text or a drawn shape. No spec field may contain the brand line "Every Day, Made A Little Better". If a slide shows several business-unit logos, the Group logo goes top-centre above them.
- Every visual must earn its place (faster perception, not decoration); every third-party image needs a `credit` with source and licence.
- Singapore English; dates DD MMM YYYY. Neutral business register, one idea per sentence, ≤ 15 words; no informal language, first person or anecdotes. Run the tone filter from GUIDANCE.md: nothing blunt, hyped, pessimistic, dull or condescending.
- Photographs: authentic, non-posed, inclusive, brand as a supporting character. Flag any Mandarin or Tamil content to the user; the renderer sets one Latin face per deck.
- Everything in the deck must remain editable after importing to Google Slides — text as native text boxes, tables as tables, charts as editable charts. Icons, images and generated infographics are the exception and import as fixed images.
