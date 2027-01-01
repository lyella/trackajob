# ADR-0011: Visual identity "the red thread", after akaiito.ai

## Status

Superseded by ADR-0012 (minimal SaaS dashboard after the Ronas IT admin-panel
reference). Kept for the record of the direction that was tried.

## Context

The previous look — "notebook and folder" (paper, ruled lines, folder tabs,
Bricolage Grotesque / Inter / JetBrains Mono) — was judged to read as
generic template output. The user pointed at https://akaiito.ai/ as the
reference for the look they want: a hand-drawn, authored feel rather than a
SaaS template.

## Options considered

1. Keep "notebook and folder" and polish it.
2. Adopt the akaiito.ai language wholesale: warm paper `#ecebe5`, ink
   `#111113`, one red accent `#e4322b`, Geist type, sketched surfaces.
3. A different third direction.

## Decision

Option 2. The design system in `web/src/styles.css` is rebuilt as "the red
thread":

- **Palette.** Paper `#ecebe5`, card `#fbfaf7`, ink `#111113`, accent red
  `#e4322b` (dark theme: paper `#131315`, accent `#ff4438`). The red is the
  only accent: primary buttons, the active nav pill, the header wave, title
  squiggles, link underlines. Status colours are the only other hues.
- **Type.** Geist for everything visible (page titles at
  `clamp(2.6rem, 5.2vw, 4.2rem)`, weight 650, tracking `-0.04em`), Geist
  Mono for metadata only, and Times New Roman italic — red — reserved for
  brand accent words (login tagline, headline mark).
- **Surfaces look drawn, not rendered.** 2px ink outlines drawn as
  box-shadow rings with wobbly marker radii (`--wobble` for stickers and
  buttons, `--wobble-lg` for sheets), hard offset shadows instead of blurs.
  Secondary buttons carry a red offset; primary buttons are red with an ink
  offset; buttons press (offset collapses) on `:active`.
- **The thread.** A repeating wavy red SVG line runs under the app header and
  editor bar; page titles get a hand-drawn squiggle underline (the `hl`
  stroke from the reference). The logo is a red tilted sticker with a knot
  (∞) mark.
- **Chrome.** Nav is a black pill of white links, active tab red. Stats are
  plain large numbers, no cards. Status pills remain rubber stamps (wobbly
  border, tilted, mono uppercase).

## Consequences

- All colour still lives in the two token blocks in `styles.css`; components
  never hard-code hex. The resume preview stays plain Arial on white in both
  themes (see ADR-0009) — it must look like the file the ATS receives.
- The wobble radii and ring shadows are the hand-drawn effect; if a future
  change wants true per-pixel roughness, the reference achieves it with an
  SVG `feTurbulence` + `feDisplacementMap` "boil" filter on drawn panels.
  Applying that filter to HTML chrome would also distort text — avoid it on
  text-bearing elements.
- `docs/guidelines.md` section 5 documents the same rules for day-to-day
  work; this ADR records why the direction changed.

## Amendment: accent colour changed from red to blue

The accent (`--accent`) moved from red `#e4322b` to royal blue `#1f4fd8`
(dark theme `#8aa6ff`); the thread wave, title squiggles, primary buttons,
active nav pill, logo sticker and focus ring all follow the token. Danger and
the "rejected" status stay red — red is reserved for destructive/negative
meaning, blue is the brand. The file name keeps "red-thread" for history.
