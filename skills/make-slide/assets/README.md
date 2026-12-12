# Brand assets

| File | Variant | Use |
|---|---|---|
| `logo.png` | FairPrice Group logo with brand line, full colour, transparent background | White grounds (content and section slides) |
| `logo-white.png` | FairPrice Group logo with brand line, single-colour white, transparent background | Dark grounds (title slide) |
| `icons/` | Tabler Icons (MIT), tinted to brand colours by the renderer | `icons` block and column `icon`; see `icons/LICENSE` |
| `fonts/` | Inter 4.1 Regular and Bold (SIL Open Font License 1.1, from github.com/rsms/inter) | Text measurement only — the renderer wraps every run with these metrics to size boxes, chevrons, tiles and table rows. Not embedded in the deck; see `fonts/LICENSE` |

The renderer places the logo automatically and refuses to build if either logo file is missing. If the brand team supplies official logo files, replace these with the same filenames.

If the font files are missing the renderer still builds, but warns once and falls back to a generous character-count estimate, so layout may drift.
