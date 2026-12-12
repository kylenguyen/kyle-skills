# Plan: make `make-slide` a brand-neutral skill

Turn `skills/make-slide/` (copied from FairPrice Group work in commit `957ec3b`) into a proper skill for this repo, and remove every association with FairPrice Group (FPG) across the repo.

## Context

- The skill renders a JSON deck spec into a 16:9 .pptx. `scripts/build_deck.py` measures text with bundled Inter metrics, enforces caps and fit rules, and prints a fit report. `scripts/preview_deck.py` writes contact-sheet PNGs. `tests/test_measure.py` is the regression test.
- The renderer and writing rules are generic and worth keeping. The FPG brand is hard-coded throughout: colours, logo, motif, brand line, business-unit logo rules, brand voice, photo direction, examples and test data.
- The repo is public and `957ec3b` is on `origin/main`. This plan removes the FPG material in forward commits only; the old files stay in history (accepted).
- Repo conventions (`AGENTS.md`): frontmatter `name` matches the folder; long reference material lives in `references/`; the skill folder is self-contained; British/Singapore English.

## Decisions

| Topic | Decision |
|---|---|
| Brand | A neutral theme in `assets/theme.json`, palette A "Harbour" below. Rebranding means swapping the theme file, never editing the renderer. |
| Logo | None by default. The theme may name one; with none, the footer shows page numbers only. |
| Skill name | `make-slide` (folder and frontmatter). |
| Output target | Native .pptx that opens in PowerPoint, Google Slides and Keynote; keep the editable-after-import rule. |
| Language defaults | British/Singapore English spelling, dates DD MMM YYYY, currency as given in the source material (no SGD default). |
| Git | Commit straight to `main`, one commit per step where practical, tests passing; normal `git push origin main`. No history rewrite. |
| Scope | The skill folder plus every FPG reference in `README.md` and `AGENTS.md`. |

### Palette A "Harbour"

All text-carrying colours clear 4.5:1 against white (WCAG AA), including white text on process chevrons and 11 pt accent kickers.

| Role | Renderer use | HEX | Contrast vs white |
|---|---|---|---|
| `ink` | Headings, body, primary data, title-slide ground, 1st chevron | `#0B2545` | 15.4:1 |
| `secondary` | 2nd chevron, 2nd chart series, title-slide accent shape | `#1F5F8B` | 6.8:1 |
| `tertiary` | 3rd chevron, 3rd chart series | `#2E78A8` | 4.8:1 |
| `accent` | Rules, kickers, deltas, highlighted step/milestone/data point | `#C8442A` | 4.9:1 |
| `muted` | Labels, captions, sources, 4th chart series | `#5C6B7A` | 5.5:1 |
| `tile` | KPI tiles, callouts, ghost numbers | `#F1F5F9` | — |
| `white` | Grounds, text on dark | `#FFFFFF` | — |

Derived from `ink` mixed with white (computed by the renderer, not stored in the theme):

| Constant | Mix | HEX |
|---|---|---|
| `ON_DARK_SOFT` | 20 % | `#CED3DA` |
| `CHART_MUTE` | 25 % | `#C2C8D0` |
| `HAIRLINE` | 10 % | `#E7E9EC` |
| `ROW_ALT` | 3 % | `#F8F8F9` |

Extra hues for generated SVGs, used only when a third hue is unavoidable: Teal `#2A9D8F`, Amber `#E9A23B`, Sage `#6A994E`.

## Steps

Paths are relative to `skills/make-slide/` unless they start with the repo root.

### 1. Remove FPG assets and data

- Delete `assets/logo.png` and `assets/logo-white.png`.
- Rewrite `EXAMPLE.json` with a fictional topic and no real company names (e.g. an engineering team's quarterly review). Keep its coverage: every slide type and block kind it exercises today.
- Rewrite FPG content in `tests/limits.json` (lines ~146–214: "FairPrice online grocery", "Unity pharmacy systems", "Unity squad", "Reliability Engineering, FairPrice Group, internal") with fictional equivalents of the same word length, so every block still sits at its word ceiling.

Commit: `remove fairprice logos and data from make-slide`

### 2. Theme support in the renderer

- Add `assets/theme.json`:

  ```json
  {
    "name": "Harbour",
    "font": "Inter",
    "colors": {
      "ink": "#0B2545", "secondary": "#1F5F8B", "tertiary": "#2E78A8",
      "accent": "#C8442A", "muted": "#5C6B7A", "tile": "#F1F5F9", "white": "#FFFFFF"
    },
    "svg_extra": ["#2A9D8F", "#E9A23B", "#6A994E"],
    "logo": null,
    "logo_on_dark": null
  }
  ```

- `scripts/build_deck.py`:
  - Load the theme at start-up: `assets/theme.json` by default, or the spec's optional `"theme"` path (relative to the spec file). Validate required keys and `#RRGGBB` values; a bad theme is a `SpecError`.
  - Replace `DARK_BLUE`, `FP_BLUE`, `LIGHT_BLUE`, `RED`, `DARK_GREY` with role names `INK`, `SECONDARY`, `TERTIARY`, `ACCENT`, `MUTED`; compute the derived tints above from `INK`. Update `ICON_COLORS` to roles (`blue`→ink, `light-blue`→tertiary, `red`→accent, `grey`→muted, `white`), keeping the old names as accepted aliases so existing specs still build.
  - `_logo()`: if the theme names a logo, place it as today; if not, place nothing. A named logo whose file is missing stays an error. Keep the logo zone reserved only when a logo is set.
  - Replace `_leaf` (the FPG petal motif) with a neutral accent shape: a large partial circle in `SECONDARY`, bottom-right of the title slide.
  - Remove the playbook comments and the "FairPrice Group" wording; rename `fpg-icon-*` and `*-fpg-raster.png` temp files to `make-slide-*`.
  - Update the module docstring.
- `scripts/preview_deck.py`: read colours from the same theme so the wireframe matches the deck.
- `tests/test_measure.py`: add checks that the default theme loads, a spec-level theme override applies, and a deck builds with no logo.

Commit: `move make-slide brand into a theme file`

### 3. Brand-neutral instructions

- `SKILL.md`:
  - Frontmatter `name: make-slide`. New description: generates a clean, editable 16:9 slide deck (.pptx for PowerPoint, Google Slides or Keynote) from a brief, notes or a document; triggers on "make slides", "create a deck", "presentation", "pptx", "turn this doc into slides", even without the word "slides".
  - Title "Slide-deck generator"; remove "FPG-branded", the FPG audience, FPG assets as an image source, the brand-line rule and the business-unit logo rule.
  - Step 3: check `assets/theme.json` exists (not the logos); list dependencies `python-pptx`, `Pillow`, `resvg_py`.
  - Hard rule: colours, fonts and logo change only through a theme file, never per deck in the spec or renderer.
  - Point to `references/guidance.md` and `references/example.json` (see step 4).
- `GUIDANCE.md`:
  - Title "Slide-deck authoring guidance".
  - "Brand rules" section becomes "Theme rules": colour roles by name (ink, accent for emphasis only, muted); the SVG palette is the theme's colours plus `svg_extra`; remove all FPG colour names.
  - Remove the Logo and Business-unit logos paragraphs; keep "never draw or retype a logo; the renderer places the theme logo if one is set".
  - Tone of voice: drop "Genuine, Positive, Empowering" as brand traits; keep the reject table and practical tests as a neutral tone check (no blunt, hyped, pessimistic, dull or condescending copy).
  - Photos: keep authentic, non-posed, inclusive, licensed and credited; drop "brand as a supporting character" and FPG assets.
  - Language rule: British/Singapore English, DD MMM YYYY, currency as in the source.
  - Checklist: delete item 14 (brand line, BU logos), renumber, and fix any reference to item numbers.
- `assets/README.md`: rewrite as theme (`theme.json`, how to make another), icons (Tabler, MIT) and fonts (Inter 4.1, OFL). No logo rows.

Commit: `make make-slide instructions brand-neutral`

### 4. Match repo layout

- `git mv GUIDANCE.md references/guidance.md` and `git mv EXAMPLE.json references/example.json`.
- Update every reference: `grep -rn "GUIDANCE.md\|EXAMPLE.json" skills/make-slide/` must return nothing afterwards (scripts' docstrings, `SKILL.md`, `tests/test_measure.py`, `assets/README.md`).

Commit: `move make-slide guidance into references`

### 5. Repo docs

- `README.md`:
  - Add a `make-slide` row to the Skills table.
  - Prerequisites: for `make-slide`, Python 3.8+ with `python-pptx`, `Pillow`, `resvg_py`; LibreOffice optional for exact previews.
  - Usage: one example prompt and where the .pptx lands.
  - Data handling: replace "Follow the FPG AI Acceptable Use Policy" with "Follow your organisation's AI usage policy."
- `AGENTS.md`:
  - Replace "These skills are used inside FairPrice Group…" with a neutral line about skills driving sub-agents that read repo content.
  - Layout: add `tests/` and `assets/`; note scripts may be Python as well as shell.
  - Replace "There is no build step or test suite" with: no build step; skills with a `tests/` folder must pass their tests before commit (e.g. `python3 skills/make-slide/tests/test_measure.py`).
  - Add a rule: no employer or client branding, logos or internal names in any skill; brand-specific styling goes in a theme or config file.

Commit: `remove fairprice references from repo docs`

## Verification (before pushing)

1. Dependencies in a scratch venv: `python3 -m venv <scratch>/venv && <scratch>/venv/bin/pip install python-pptx Pillow resvg_py`.
2. `python3 skills/make-slide/tests/test_measure.py` with the venv: every line `ok`, exit 0.
3. Build the example from a scratch copy: `build_deck.py references/example.json` writes the deck and prints "Fit report: every container holds its text with room to spare."
4. `preview_deck.py` on that deck with LibreOffice: inspect each contact sheet; palette A visible, no logo, no text touching edges, title-slide accent shape in place.
5. `grep -rniE "fpg|fairprice|fair price|unity|kopitiam|foodfare|finest|every day, made|playbook" --exclude-dir=.git .` from the repo root returns nothing (review any `finest`/`unity` hits in icon SVGs by hand).
6. `grep -rn "DARK_BLUE\|FP_BLUE\|LIGHT_BLUE" skills/make-slide/` returns nothing.
7. Frontmatter `name` equals the folder name: `head -3 skills/make-slide/SKILL.md`.
8. Trigger check: `ln -sfn ~/workspace/kyle-skills/skills/make-slide ~/.claude/skills/make-slide`; in a fresh session, "make a 5-slide deck from these notes" loads the skill and "summarise this document" does not.

Report which checks passed and any that could not run.

## Landing

Commits on `main` in the order above, then `git push origin main`. No force-push.

## Outside this plan

The `create-slide` skill uploaded to the claude.ai account still carries the FPG description; remove it in claude.ai's skill settings.
