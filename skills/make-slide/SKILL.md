---
name: make-slide
description: Generate a clean, editable 16:9 slide deck as a .pptx (opens in PowerPoint, Google Slides or Keynote) from a brief, pasted notes, or a document or Google Doc/Drive link. Use when the user asks to make, create, draft or generate slides, a slide deck, a presentation or a pptx, or wants notes or a document turned into a presentation, even if they don't say "slides".
---

# Slide-deck generator

Produces a 16:9 .pptx that stays editable in PowerPoint, Google Slides and Keynote. You author a deck-spec JSON; `scripts/build_deck.py` renders it and enforces the theme, layout and text-size rules. The renderer measures every text run with the bundled Inter metrics, sizes each box, chevron, tile and table row from the words it holds, rejects text that cannot fit its container, and prints a **fit report** after each build. Content slides are composed from **blocks** (columns, points, KPIs, charts, tables, process, timeline, icons, images, callouts) placed full-width or in left/right pairs. Colours and the optional logo come from a theme file, `assets/theme.json` by default. Block vocabulary, spec schema and writing rules are in `references/guidance.md`. **Read `references/guidance.md` in full before drafting the outline.** A worked spec is bundled as `references/example.json`.

## Inputs to gather from the user

Ask for whatever is missing; never invent content:

1. **Source material**: a brief, pasted notes, a document, or a Google Doc / Drive link (read it via the Google Drive connector).
2. **Audience and purpose**: who sees this deck and what decision or takeaway it drives.
3. **Numbers**: KPI values, chart data and dates come from the user's material only. A missing number is a question back to the user, never an estimate.
4. **Deck title, subtitle and date** for the title slide.
5. **Theme**, only if the user wants their own colours or logo: see `assets/README.md` for making a theme file.

## Workflow

1. Read `references/guidance.md`.
2. Digest the source material. Propose a slide-by-slide outline in chat: for each slide its one-sentence message, the blocks it will use, and any visual (icon set, generated SVG, sourced image) with why it earns its place. **Wait for the user's approval of the outline before generating anything.**
3. Check dependencies: `python3 -c "import pptx, PIL"` (if missing, `pip install python-pptx Pillow`); if the deck uses icons or SVG images, also `python3 -c "import resvg_py"` (if missing, `pip install resvg_py`). Confirm `<skill dir>/assets/theme.json` exists, plus any theme file the spec names. Confirm `<skill dir>/assets/fonts/Inter-Regular.ttf` and `Inter-Bold.ttf` exist; without them the renderer warns and estimates text instead of measuring it.
4. Prepare visual assets in the working directory:
   - **Icons** come bundled: list the names with `python3 <skill dir>/scripts/build_deck.py --icons` and reference them by name in the spec.
   - **Generated illustrations**: draw flat SVGs in the theme palette (rules in references/guidance.md) and save them next to the spec JSON.
   - **Web images**: only from permissive-licence sources (Wikimedia Commons, Openverse, or files the user supplies); download the file next to the spec and record author/source/licence in the block's `credit` field. No verifiable licence, no image.
5. Write the deck-spec JSON (schema in references/guidance.md, worked example in `references/example.json`) to the working directory as `<Topic> — deck spec.json`.
6. Run `python3 <skill dir>/scripts/build_deck.py "<Topic> — deck spec.json"`. Fix any spec errors it reports; the messages name the slide and say what to split or trim. Then read the **fit report**: each `fit:` line names a slide and a container one re-wrap away from overflowing, or a slide that uses under a quarter of the canvas. Act on every line (cut words, split, or add the visual that earns its place) and re-render; if a line stays, say why in your reply.
7. Run `python3 <skill dir>/scripts/preview_deck.py "<Topic> — Deck v<0.x>.pptx"`. It writes contact-sheet PNGs beside the deck (six slides per sheet). Look at each sheet once and check for text touching a shape edge, elements overlapping, and slides that read as empty. With LibreOffice installed the preview is exact; otherwise it is a wireframe drawn from the same geometry and metrics, faithful for layout and text fit but with charts as placeholders. Fix the spec and re-render; one pass is normally enough.
8. Run the consistency checklist at the end of references/guidance.md against the spec. Fix every failure and re-render.
9. Output file: `<Topic> — Deck v<0.x>.pptx` in the working directory. Tell the user it opens directly in PowerPoint or Keynote; for Google Slides, upload it to Drive and open with Google Slides, or use File → Import slides. Summarise the deck structure in your reply.

## Hard rules

- One clear message per slide; the slide `title` is that message as a full-sentence assertion. If you cannot state it in one sentence, restructure before rendering.
- Respect the renderer's caps (4 columns/points/tiles/steps/icon-items per block; 6 agenda items, timeline milestones, table rows), its per-slide height budget and its per-container fit checks. When it rejects text or the fit report flags a container, cut words; never cram text into fewer fields, ask for a smaller size, or work around the shape. Split into more slides or move detail to the appendix.
- All numbers from user-supplied material only.
- Fixed structure: title → agenda → content → optional appendix. The renderer inserts the agenda and appendix-divider slides automatically from the spec.
- Colours, fonts and logo change only through a theme file, never per deck in the spec or the renderer. Needs beyond the block vocabulary are a skill change, not a one-off hack.
- A logo is a picture asset placed by the renderer from the theme, never text or a drawn shape.
- Every visual must earn its place (faster perception, not decoration); every third-party image needs a `credit` with source and licence.
- British/Singapore English; dates DD MMM YYYY; currency as given in the source material. Neutral business register, one idea per sentence, ≤ 15 words; no informal language, first person or anecdotes. Run the tone filter from references/guidance.md: nothing blunt, hyped, pessimistic, dull or condescending.
- Photographs: authentic, non-posed, inclusive. Flag any non-Latin-script content (for example Chinese or Tamil) to the user; the renderer sets one Latin face per deck.
- Everything in the deck must stay editable after opening in PowerPoint, Google Slides or Keynote: text as native text boxes, tables as tables, charts as editable charts. Icons, images and generated infographics are the exception and come in as fixed images.
