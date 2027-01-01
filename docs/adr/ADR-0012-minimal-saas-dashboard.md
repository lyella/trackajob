# ADR-0012: Visual identity — minimal SaaS dashboard with a preload screen

## Status

Accepted. Supersedes ADR-0011 ("the red thread"); ADR-0009 still governs the
theming mechanics (explicit toggle, light default, token blocks).

## Context

ADR-0011's hand-drawn "red thread" direction read as authored but still not as
the product the user pictured. The user pointed at the Ronas IT shot
"SaaS Dashboard - Web Admin Panel" (https://dribbble.com/shots/27997920)
and asked for a more minimalist page plus a preload animation.

The reference's own description: "Lilac and light green accent a dark sidebar
on light grey." Its palette export: `#050505`, `#CDD1CC`, `#9E5ECE`,
`#B3ABB8`, `#90C562`, `#5D5D5C`, `#D6739B`.

## Decision

Rebuild the design system as a minimal SaaS dashboard, sampled from the shot:

- **Layout.** A floating, rounded near-black sidebar (`#212121`, 20px radius)
  holds the logo, nav and account controls; the content well is a light sage
  (`#EDEFEC`) with slightly darker sage cards (`#E2E4E1`). On phones the
  sidebar collapses to a slim sticky top bar. The old top masthead is gone.
- **Chrome.** Active nav item is lilac text on a lilac wash; nav carries icons.
  Buttons: dark pill for primary, light green (`#C5F2A1`, dark text) for the
  page-level CTA, soft tinted pills for statuses (one hue + dot per status).
- **Charts.** Wide chart cards are dark hero panels (`#212121`) with lilac
  bars/fills on muted tracks; small stat cards stay light. Big stat numbers
  carry no boxes.
- **Type.** Inter everywhere (400–800, tight tracking on headings); a mono
  stack for metadata only. The serif brand accent and all hand-drawn
  ornament (thread wave, squiggles, wobble radii, hard offset shadows, paper
  grain, rubber stamps) are removed.
- **Preload animation.** `index.html` carries an inline-styled full-screen
  preloader (theme-aware background, lilac knot mark with a gentle pulse,
  wordmark, indeterminate lilac bar) that paints before the JS bundle loads.
  `App.tsx` fades it out once the session check resolves; a 6 s inline
  fallback removes it no matter what, so a failed bundle can never leave it
  stuck. `prefers-reduced-motion` disables the animation.

## Consequences

- All colour still lives in the two token blocks in `styles.css`; components
  never hard-code hex. The resume preview stays a plain white Arial sheet in
  both themes (ADR-0009/ADR-0004) — it must look like the file the ATS
  receives.
- Class names were kept stable, so the change is almost entirely CSS plus the
  shell markup in `App.tsx`; the dark wide-chart cards are new styling on
  existing `chart-card-wide` sections.
- `docs/guidelines.md` section 5 documents the same rules for day-to-day work;
  `docs/user-guide.md` screenshots were retaken from the running app
  (including the preloader and dark theme).
