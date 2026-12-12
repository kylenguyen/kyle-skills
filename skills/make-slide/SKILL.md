---
name: make-slide
description: Generate a clean, editable 16:9 slide deck as a .pptx (opens in PowerPoint, Google Slides or Keynote) from a brief, pasted notes, or a document or Google Doc/Drive link. Use when the user asks to make, create, draft or generate slides, a slide deck, a presentation or a pptx, or wants notes or a document turned into a presentation, even if they don't say "slides".
---

# Slide-deck generator

You write a deck-spec JSON; `scripts/build_deck.py` renders it as an editable 16:9 .pptx. The renderer owns layout, typography and theme: it measures every text run with the bundled Inter metrics, rejects content that does not fit, and prints a **fit report**. Colours and the optional logo come from a theme file, `assets/theme.json` by default (see `assets/README.md`). Block vocabulary, spec schema and writing rules are in `references/guidance.md`; a worked spec is `references/example.json`.

## Inputs

Ask for whatever is missing; never invent content:

1. **Source material**: a brief, pasted notes, a document, or a Google Doc / Drive link (read it via the Google Drive connector).
2. **Audience and purpose**: who sees the deck and what decision or takeaway it drives.
3. **Numbers**: KPI values, chart data and dates come from the user's material only. A missing number is a question back to the user, never an estimate.
4. **Deck title, subtitle and date** for the title slide.
5. **Theme**, only if the user wants their own colours or logo.

## Workflow

1. Read `references/guidance.md` in full.
2. Propose a slide-by-slide outline in chat: each slide's one-sentence message, its blocks, and any visual with why it earns its place. **Wait for the user's approval before generating anything.**
3. Check dependencies: `python3 -c "import pptx, PIL, resvg_py"`; if any is missing, `pip install python-pptx Pillow resvg_py`.
4. Prepare visuals next to the spec: bundled icons by name (`python3 <skill dir>/scripts/build_deck.py --icons`), generated SVGs, or licensed web images, following *Visual elements* in the guidance.
5. Write the spec to the working directory as `<Topic> — deck spec.json` and run `python3 <skill dir>/scripts/build_deck.py "<Topic> — deck spec.json"`. Fix every spec error; each names the slide and what to trim. Act on every `fit:` line in the fit report by cutting words, splitting a slide or adding a visual that earns its place. Re-render until clean; if a `fit:` line remains, say why in your reply.
6. Run `python3 <skill dir>/scripts/preview_deck.py "<Topic> — Deck v<0.x>.pptx"`. Check each contact sheet once for text touching a shape edge, overlapping elements and slides that read as empty. With LibreOffice and poppler installed the preview is exact; otherwise it is a wireframe from the same geometry and metrics, faithful for layout and text fit but with charts as placeholders.
7. Run the checklist at the end of the guidance against the spec; fix failures and re-render.
8. Deliver `<Topic> — Deck v<0.x>.pptx`. It opens directly in PowerPoint or Keynote; for Google Slides, upload it to Drive and open with Google Slides. Summarise the deck structure in your reply.

## Hard rules

- One message per slide; the slide `title` states it as a full-sentence assertion.
- When the renderer rejects text or flags a container, cut words or split the slide. Never cram text into fewer fields or work around a shape; move detail to the appendix.
- Colours and logo change only through a theme file; the renderer fixes the font. A need beyond the block vocabulary is a skill change, not a one-off hack.
- Flag any non-Latin-script content (for example Chinese or Tamil) to the user; the renderer sets one Latin face per deck.
