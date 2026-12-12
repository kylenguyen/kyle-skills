# Assets

| Path | What | Use |
|---|---|---|
| `theme.json` | Default theme "Harbour": colour roles, extra SVG hues, optional logo | Read by the renderer on every build |
| `icons/` | Tabler Icons (MIT), tinted to theme colours by the renderer | `icons` block and column `icon`; see `icons/LICENSE` |
| `fonts/` | Inter 4.1 Regular and Bold (SIL Open Font License 1.1, from github.com/rsms/inter) | Text measurement only: the renderer wraps every run with these metrics to size boxes, chevrons, tiles and table rows. Not embedded in the deck; see `fonts/LICENSE` |

## Themes

A theme sets the deck's colours and, optionally, a logo. To use another look, copy `theme.json`, edit it, and point the spec at it with `"theme": "<path>"` (relative to the spec file). Change `theme.json` itself only to change the default for every deck.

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

- `colors`: all seven roles are required, as `#RRGGBB`. `ink` carries headings, body, primary data and the title-slide ground; `secondary` and `tertiary` shade process steps and chart series (`secondary` also draws the title-slide arc); `accent` is emphasis only; `muted` is for labels and captions; `tile` grounds KPI tiles and callouts. Keep every text-carrying colour (ink, secondary, tertiary, accent, muted) at 4.5:1 or better against white: white text sits on the process chevrons.
- `svg_extra`: extra hues for generated SVGs, used only when a third hue is unavoidable.
- `font`: only `Inter` is supported, because text is measured with the bundled Inter metrics.
- `logo`, `logo_on_dark`: optional PNG paths, relative to the theme file. `logo` goes bottom-left on white slides and `logo_on_dark` on the title slide; with `null`, nothing is placed. A named file that is missing stops the build: a logo is never redrawn as text or shapes. Use only logos you have the right to use.

The renderer derives its rule, banding and soft-text tints from `ink`, so they follow the theme.

If the font files are missing the renderer still builds, but warns once and falls back to a generous character-count estimate, so layout may drift.
