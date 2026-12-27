---
name: "Naruhodo! 10 Anos"
description: "Tactile science zine and Japanese hanko design system for the Naruhodo! 10-year research studio."
colors:
  hanko-vermilion: "#c81e2b"
  hanko-vermilion-deep: "#a91823"
  hanko-vermilion-dark: "#cf2433"
  hanko-vermilion-dark-hover: "#b51b28"
  hanko-soft-rose: "#f87171"
  matcha-lime: "#d9f99d"
  research-cobalt: "#14266b"
  research-cobalt-deep: "#0e1b4d"
  research-cobalt-border: "#2b4191"
  sumi-ink: "#0f1115"
  sumi-ink-card: "#181c24"
  sumi-ink-border: "#2b303b"
  warm-paper: "#f7f7f5"
  paper-card: "#ffffff"
  paper-muted: "#ededeb"
  paper-border: "#d8d7d2"
  text-paper: "#141414"
  text-paper-muted: "#524d46"
  text-ink: "#f6f1e6"
  text-ink-muted: "#a8b0c0"
  ken-amber: "#fbbf24"
  ken-russet: "#9a4506"
  altay-sky: "#60a5fa"
  altay-cobalt: "#1d4ed8"
  bib-emerald: "#34d399"
  bib-forest: "#047857"
  bridge-violet: "#c084fc"
  bridge-purple: "#7e22ce"
typography:
  display:
    fontFamily: "Bricolage Grotesque, system-ui, -apple-system, sans-serif"
    fontSize: "clamp(2.4rem, 4.6vw, 3.85rem)"
    fontWeight: 700
    lineHeight: 1.12
    letterSpacing: "-0.02em"
  headline:
    fontFamily: "Bricolage Grotesque, system-ui, -apple-system, sans-serif"
    fontSize: "clamp(1.85rem, 3.2vw, 2.6rem)"
    fontWeight: 700
    lineHeight: 1.16
    letterSpacing: "-0.02em"
  title:
    fontFamily: "Bricolage Grotesque, system-ui, -apple-system, sans-serif"
    fontSize: "1.22rem"
    fontWeight: 700
    lineHeight: 1.25
    letterSpacing: "normal"
  body:
    fontFamily: "DM Sans, system-ui, -apple-system, sans-serif"
    fontSize: "1rem"
    fontWeight: 400
    lineHeight: 1.55
    letterSpacing: "normal"
  button:
    fontFamily: "DM Sans, system-ui, -apple-system, sans-serif"
    fontSize: "0.86rem"
    fontWeight: 600
    lineHeight: 1.4
    letterSpacing: "normal"
  input:
    fontFamily: "DM Sans, system-ui, -apple-system, sans-serif"
    fontSize: "0.94rem"
    fontWeight: 400
    lineHeight: 1.4
    letterSpacing: "normal"
  nav:
    fontFamily: "DM Sans, system-ui, -apple-system, sans-serif"
    fontSize: "0.88rem"
    fontWeight: 500
    lineHeight: 1.4
    letterSpacing: "normal"
  quote:
    fontFamily: "Fraunces, Georgia, serif"
    fontSize: "0.98rem"
    fontWeight: 400
    lineHeight: 1.58
    letterSpacing: "normal"
  label:
    fontFamily: "ui-monospace, SFMono-Regular, Menlo, Consolas, monospace"
    fontSize: "0.75rem"
    fontWeight: 600
    lineHeight: 1.4
    letterSpacing: "0.02em"
rounded:
  xs: "4px"
  sm: "5px"
  control: "7px"
  md: "8px"
  tab: "10px"
  lg: "12px"
  panel: "14px"
  pill: "999px"
spacing:
  xs: "0.5rem"
  sm: "0.75rem"
  md: "1rem"
  lg: "1.5rem"
  xl: "2rem"
  band: "4.25rem"
components:
  button-primary:
    backgroundColor: "{colors.hanko-vermilion}"
    textColor: "#ffffff"
    typography: "{typography.button}"
    rounded: "{rounded.sm}"
    padding: "0.62rem 1.2rem"
    height: "44px"
  button-primary-hover:
    backgroundColor: "{colors.hanko-vermilion-deep}"
    textColor: "#ffffff"
    rounded: "{rounded.sm}"
  button-paper:
    backgroundColor: "{colors.paper-card}"
    textColor: "{colors.text-paper}"
    typography: "{typography.button}"
    rounded: "{rounded.sm}"
    padding: "0.62rem 1.2rem"
    height: "44px"
  button-ink:
    backgroundColor: "{colors.sumi-ink-card}"
    textColor: "{colors.text-ink}"
    typography: "{typography.button}"
    rounded: "{rounded.sm}"
    padding: "0.62rem 1.2rem"
    height: "44px"
  button-lime-ghost:
    backgroundColor: "transparent"
    textColor: "{colors.matcha-lime}"
    typography: "{typography.button}"
    rounded: "{rounded.sm}"
    padding: "0.62rem 1.2rem"
    height: "44px"
  button-bib:
    backgroundColor: "{colors.bib-forest}"
    textColor: "#ffffff"
    typography: "{typography.button}"
    rounded: "{rounded.sm}"
    padding: "0.62rem 1.2rem"
    height: "44px"
  button-bridge:
    backgroundColor: "{colors.bridge-purple}"
    textColor: "#ffffff"
    typography: "{typography.button}"
    rounded: "{rounded.sm}"
    padding: "0.62rem 1.2rem"
    height: "44px"
  chip-filter:
    backgroundColor: "{colors.paper-card}"
    textColor: "{colors.text-paper}"
    typography: "{typography.button}"
    rounded: "{rounded.pill}"
    padding: "0.35rem 0.9rem"
    height: "34px"
  chip-filter-active:
    backgroundColor: "{colors.text-paper}"
    textColor: "{colors.warm-paper}"
    rounded: "{rounded.pill}"
  input-search:
    backgroundColor: "{colors.paper-card}"
    textColor: "{colors.text-paper}"
    typography: "{typography.input}"
    rounded: "{rounded.sm}"
    padding: "0.68rem 0.9rem"
  card-forensic:
    backgroundColor: "{colors.sumi-ink-card}"
    textColor: "{colors.text-ink}"
    rounded: "{rounded.panel}"
    padding: "1.35rem 1.5rem"
  nav-tab-active:
    backgroundColor: "{colors.sumi-ink-card}"
    textColor: "{colors.text-ink}"
    typography: "{typography.nav}"
    rounded: "{rounded.control}"
    padding: "0.4rem 0.8rem"
    height: "36px"
  series-switch-tab:
    backgroundColor: "{colors.sumi-ink-card}"
    textColor: "{colors.text-ink}"
    rounded: "{rounded.tab}"
    padding: "0.82rem 1.1rem"
  series-switch-tab-active:
    backgroundColor: "{colors.warm-paper}"
    textColor: "{colors.text-paper}"
    rounded: "{rounded.tab}"
  bridge-chip:
    backgroundColor: "{colors.sumi-ink-card}"
    textColor: "{colors.text-ink}"
    rounded: "{rounded.lg}"
    padding: "0.42rem 0.72rem"
  bridge-chip-active:
    backgroundColor: "rgba(217, 249, 157, 0.08)"
    textColor: "{colors.text-ink}"
    rounded: "{rounded.lg}"
---

# Design System: Naruhodo! 10 Anos

## Overview

**Creative North Star: "The Archival Science Zine"**

The Naruhodo! 10 Anos studio is a tactile science zine and field notebook built for ten years of audio. Pages move through full-bleed **plates** — sumi-ink, warm archival paper, and research cobalt in dark mode, with adaptive warm-stage and soft-cobalt counterparts in light mode — following the rhythm of a printed special edition: bold Bricolage Grotesque display headlines, plain DM Sans reading copy and UI controls with tabular numerals, italic Fraunces pull-quotes, and system `ui-monospace` reserved strictly for timestamps, DOIs, and code snippets. A carved Japanese hanko seal ("10 ANOS · NARUHODO · 2016–2026") is the signature mark, echoed in the mini hanko brand tab, hanko-red rules, active-state borders, and audit stamps.

The system is editorial and evidence-led: printed-matter surfaces, 1px artifact borders, hairline-ruled result streams, adaptive stage/paper/cobalt tonal layering, and structured tabular metadata. It explicitly rejects generic SaaS dashboard cards, pastel pill soup, gradient text, and decorative glass — the incumbent CSS calls this out as "editorial unification". Components feel **tactile and editorial**: 5–14px corners on controls and cards, 44px primary buttons, pill filters, stamp-like selected states, and high-contrast semantic accents (Ken amber/russet, Altay sky/cobalt, bibliography emerald/forest, bridge violet/purple) that only ever appear as evidence ink.

The Naruhodo Entrevista track is the dedicated cobalt plate in the retrospective: a soft cobalt plate in light mode and a radial deep-cobalt field in dark mode, with adaptive accent, border, and violet bridge tokens. Depth is flat-by-default; shadows are functional lift for objects that float above the page.

**Key Characteristics:**
- Alternating full-bleed plates: adaptive stage → warm paper → research cobalt, with 1296px inner measures and a sticky topbar.
- Carved hanko seal as the single rotated motif; hanko vermilion as the only primary action/identity color, split into solid fill (`--zine-hanko`) and accessible text (`--zine-hanko-text`).
- Original non-mono typography triad: Bricolage Grotesque (display), DM Sans (body, UI controls & tabular metadata), Fraunces (italic quotes), with system `ui-monospace` reserved strictly for timestamps, DOIs, and code.
- Dual light/dark adaptive token layers (`--stage-*`, `--interview-*`, `--viz-*`) with WCAG 2.1 AA/AAA verified pairs and dark-ink (`#0f1115`) foreground text on bright dark-mode semantic fills.
- Flat editorial surfaces with functional lift only on audio dock, poster, covers, Stories device, and drawers, plus wide-gutter-only (`>= 1400px`) paper margin rules.
- 44px primary controls, subtle 0.12–0.16s transitions, and reduced-motion-aware animations.

## Colors

A high-contrast archival palette supporting both light and dark modes through adaptive surface tokens: warm paper and sumi ink carry the page, research cobalt marks the interview series, hanko vermilion stamps identity and action, and matcha lime supplies dark-plate data ink and active-track signal. All values below are the incumbent Naruhodo palette tokens — the descriptive names are documentation labels, not replacements.

### Primary
- **Hanko Vermilion** (`#c81e2b` light) / **Hanko Vermilion Deep** (`#a91823` light hover): the single primary identity/action color — primary buttons, brand hanko chip, active nav/tab borders, reading-progress fill, hanko seal, selected-state rules, and primary links. In dark mode (`:root[data-theme="dark"]`), `--zine-hanko` shifts to **Hanko Vermilion Dark** (`#cf2433`, 5.31:1 contrast with `#ffffff`) and `--zine-hanko-hover` shifts to **Hanko Vermilion Dark Hover** (`#b51b28`, 6.66:1 contrast with `#ffffff`) so white-on-red primary buttons maintain strong AA contrast on obsidian plates.
- **Hanko Text Split** (`--zine-hanko-text`): accessible red foreground token kept separate from solid button fills — **Hanko Vermilion** (`#c81e2b`, 5.33:1 on warm paper) in light mode, brightening to **Hanko Soft Rose** (`#f87171`, 6.23:1 on dark paper `#161b26`, 5.60:1 on dark card `#1e2433`, 7.03:1 on dark stage `#0b0d12`) in dark mode for links, kickers, playhead keys, active series labels, seals, and icons. `--zine-hanko-dark` (`#f87171`) also carries the "CONFERIDO NO ÁUDIO" audit stamp on dark plates. Hanko red is used sparingly as a stamp, not as a background flood.

### Secondary
- **Matcha Lime** (`#d9f99d`): data ink and active-track signal on dark plates — chart fills, kickers (`.kicker-lime`), the dark-mode "Ouvir" ghost button, selected interview-track border/underline, active focus borders, bar gradients, and inline data highlights. On light stage plates, `--stage-accent` and `--stage-accent-alt` switch to hanko vermilion and research cobalt so light surfaces remain WCAG-safe.

### Tertiary
- **Research Cobalt** (`#14266b`) with **Research Cobalt Deep** (`#0e1b4d`) and **Research Cobalt Border** (`#2b4191`): the Naruhodo Entrevista plate. Light mode uses adaptive pale-cobalt surfaces (`#edf2fc`–`#e4ecfa` with `#c5d3f0` borders and `#101935` ink); dark mode uses the radial cobalt field around cobalt deep into `#080f2c` with `#2b4191` borders and `#d9f99d` active signals. Cobalt is a place, not a highlight.

### Semantic accents (speakers, bibliography, bridges)
- **Ken Amber** (`#fbbf24`) on dark / **Ken Russet** (`#9a4506`) on light paper: Ken Fujioka attribution, Ken-side data, and voice metrics.
- **Altay Sky** (`#60a5fa`) on dark / **Altay Cobalt** (`#1d4ed8`) on light paper: Altay de Souza attribution, audio-passage badges, and Altay-side data.
- **Bib Emerald** (`#34d399`) on dark / **Bib Forest** (`#047857`) on light paper: references, articles/books badges, and the bibliography action button.
- **Bridge Violet** (`#c084fc`) on dark / **Bridge Purple** (`#7e22ce`) on light paper: suggested semantic bridges and guest↔theme bridges — always paired with "relation suggested, never citation" copy.
- **Dark-mode button & block ink:** on dark plates where semantic fills brighten (`bib-emerald` 9.83:1, `bridge-violet` 7.15:1, `altay-sky` 7.43:1, `ken-amber` 11.32:1 vs `#0f1115`), foreground text on `.btn-zine-bib`, `.btn-zine-bridge`, and `.rhythm-block` switches from white to **Sumi Ink** (`#0f1115`), with hovers lightening to `#6ee7b7` (bib) and `#d8b4fe` (bridge).

### Neutral
- **Sumi Ink** (`#0f1115`) is the dark plate baseline; **Sumi Ink Card** (`#181c24`) is the dark card/forensic surface; **Sumi Ink Border** (`#2b303b`) is its 1px border/hairline. Dark-mode paper plates shift to warm obsidian surfaces (`#161b26` paper, `#1e2433` card, `#252d3f` muted, `#313b52` border) clearly separated from the `#0b0d12` stage.
- **Warm Paper** (`#f7f7f5`) is the light paper plate background; **Paper Card** (`#ffffff`) is the elevated paper surface for cards, inputs, and editorial rows; **Paper Muted** (`#ededeb`) is inline code and subtle fills; **Paper Border** (`#d8d7d2`) is the 1px paper hairline.
- **Text on Paper** (`#141414`) and **Text Paper Muted** (`#524d46`) serve light plates (shifting to `#f3efe6` and `#b0b8c9` on dark paper); **Text on Ink** (`#f6f1e6`) and **Text Ink Muted** (`#a8b0c0`) serve dark/cobalt plates. Body copy never crosses a plate without switching text tokens.
- **Adaptive Stage & Visualization Tokens:** `--stage-bg` (`#efede7` light / `#0b0d12` dark), `--stage-card`, `--stage-border`, `--stage-text`, and `--stage-text-muted` drive the topbar, series switcher, Hero Prólogo, Chapter 03, footer, persistent player, `.hero-cover-strip`, `.cover-pair-sep`, and `.player-auto-toggle`, while `scienceView.js` charts consume adaptive paper tokens (`--zine-paper*`, `--zine-text-paper*`) and visualization canvases consume `--viz-*`.

### Named Rules
**The Plate-and-Ink Rule.** Every section is a plate — stage, warm paper, or research cobalt. Text, border, and accent tokens must switch with the plate and color scheme; never carry paper text tokens onto dark ink or ink tokens onto light paper.

**The One Stamp Rule.** Hanko vermilion is the sole primary action and identity stamp (split into solid `--zine-hanko` fills and accessible `--zine-hanko-text` foregrounds); matcha lime is dark-plate data ink and active-track signal, never a second primary. Semantic accents (Ken amber, Altay sky, bib emerald, bridge violet) are evidence colors, not decoration.

**The Naruhodo Palette Rule.** Only incumbent Naruhodo palette tokens on WCAG-verified AA/AAA pairs may carry text and surfaces. On dark plates, bright semantic fills (`.btn-zine-bib`, `.btn-zine-bridge`, `.rhythm-block`) always use dark ink (`#0f1115`), never white text.

## Typography

**Display Font:** Bricolage Grotesque (Google Fonts 600/700/800; fallback `system-ui, -apple-system, sans-serif`)
**Body & UI Font:** DM Sans (Google Fonts 400/500/700 + italic; fallback `system-ui, -apple-system, sans-serif`)
**Quote Font:** Fraunces (Google Fonts italic 400/700; fallback `Georgia, serif`)
**Code / Timestamp Font:** System `ui-monospace, SFMono-Regular, Menlo, Consolas, monospace`

**Character:** Preserves the original Naruhodo! non-monospace voices (`Bricolage Grotesque` display, `DM Sans` prose and UI controls, `Fraunces` italic quotes), using clean sentence-case `DM Sans` with `tabular-nums` for buttons, kickers, pills, chips, counts, and credits. System `ui-monospace` (`--font-mono`) is reserved strictly for timestamps, DOIs, and code snippets.

### Hierarchy
- **Display** (800, `clamp(2.4rem, 4.6vw, 3.85rem)`, 1.05, -0.03em): retrospective hero `h1` ("10 anos perguntando 'por quê?'").
- **Headline** (800, `clamp(1.85rem, 3.2vw, 2.6rem)`, 1.1, -0.025em): band `h2` chapters; inner-tab hero headings use `clamp(1.75rem, 3.1vw, 2.45rem)` with -0.028em.
- **Title** (700, 1.05–1.25rem, 1.2–1.25): forensic card titles (1.22rem), result titles (1.25rem), interview guest names (1.05rem).
- **Body** (400, 0.92–1.05rem, 1.55–1.66): paragraphs, card copy, and search results; prose measure capped at 66–70ch (hero-lead 66ch, method body 70ch, retro lead 680px).
- **Quote** (Fraunces italic 700, 0.92rem, 1.55): audio excerpts and result pull-quotes; italic serif only, never body prose.
- **Button** (DM Sans 700, 0.86rem, 0.01em): tactile zine buttons; dense controls, pills, kickers, and credits drop to 0.60–0.78rem in DM Sans with `tabular-nums`.
- **Label / Mono** (`ui-monospace`, 0.75rem, 600, tracked 0.02em): timestamps, DOIs, and code snippets only — never decorative UI chrome or body prose.

### Named Rules
**The Tabular UI Metadata Rule.** UI controls, buttons, kickers, counts, badges, chips, and credits use DM Sans (`--font-body`) with `tabular-nums`; system `ui-monospace` (`--font-mono`) is reserved strictly for timestamps, DOIs, and code snippets, never as a costume for prose or navigation.

**The Tight Display Rule.** Bricolage Grotesque display/headline headings hold -0.025em to -0.03em tracking and 1.05–1.1 line-height; body copy keeps 1.55–1.66 and never drops below 1.4. Use `text-wrap: balance` on large headings.

## Layout

Full-bleed **chapter plates** with centered inner measures: `.retro-band` carries `4.25rem` vertical padding (`2.75rem` at ≤640px) and 1.5rem side gutters; `.retro-inner` maxes at 1296px; the sticky topbar inner maxes at 1360px. Paper plates are separated by 1px `paper-border` top/bottom rules.

- **Wide-gutter margin rule:** `.retro-band-paper::before` renders a 1.5px vertical hanko rule at `left: 24px` (`color-mix(in srgb, var(--zine-hanko-text) 24%, transparent)`, `pointer-events: none; z-index: 0`) **exclusively at `@media (min-width: 1400px)`**, so the editorial crop mark sits cleanly in the outer gutter and never intersects content or cards on laptops, tablets, or mobile.
- **Grid rhythm:** editorial two-column grids (`repeat(2, minmax(0, 1fr))`, gap 1.5rem) for chapter cards and method notes; hero split `minmax(0, 1.35fr) minmax(320px, 468px)` with 2.5rem gap; interview grid `repeat(auto-fill, minmax(285px, 1fr))` with 0.9rem gap; methodology asymmetric layout `230px` sticky TOC + `max-width: 70ch` body.
- **Ledger & hairline streams:** full-width KPI/ledger strips, hero headers, result lists, and methodology rows are square-cornered, separated with 1–2px rules rather than boxy cards; Busca/Trilhas cards flatten into hairline-ruled rows (`border-bottom: 1px paper-border`, radius 0).
- **Spacing rhythm:** 4.25rem band padding, 1.5–2rem between major blocks, 0.5–0.75rem inside control clusters, 1.25–1.6rem inside cards. Primary controls reserve 44px touch height; nav tabs 36px; dense chips/controls 30–34px.
- **Responsive:** ≤1024px collapses multi-column chapter grids to one column, KPI strips to two, TOC horizontal, and mission/disclaimer grids to one; ≤900/860/760px inner-tab grids (results/trilhas, charts, lifelines) collapse similarly. ≤640px reduces band padding to 2.75rem, stacks interview grid/hosts/series switcher, shrinks covers, pins the audio dock full width at `bottom: 0.5rem` / `right: 0.5rem` / `left: 0.5rem`, and lets the SVG field/bridge maps scroll horizontally (`min-width: 720px` / `760px`).
- **Floating player clearing:** `body.has-player` reserves 132px bottom padding; the dock is fixed bottom-right at width `min(710px, calc(100vw - 2rem))`.

### Named Rules
**The Chapter Plate Rule.** Chapters are full-bleed bands (4.25rem vertical padding, 1296px inner measure) that alternate stage / warm paper / research cobalt; the Entrevista track is always the cobalt plate, never a paper or stage plate.

**The 66–70ch Rule.** Prose stays inside 66–70ch (hero 66ch, method body 70ch, retro lead 680px) even when its plate is full-bleed; wide bands are for imagery, cards, and data, not long lines.

## Elevation & Depth

**Flat editorial with functional lift.** Surfaces sit flat at rest: depth comes from 1px borders (`--stage-border` / `--zine-paper-border` / `--zine-ink-border`), tonal paper-vs-stage-vs-cobalt plates, inset hanko/accent selection bars, and print-like rules. Shadows are reserved for objects that float above or overlay the page — the persistent audio dock, the commemorative poster, official cover tiles, the Stories device, and slide-in drawers. Editorial cards, KPI strips, and result rows never carry resting ambient shadows.

### Shadow Vocabulary
- **Audio dock lift** (`0 18px 42px rgba(0, 0, 0, 0.42)` dark / `0 18px 42px rgba(20, 20, 20, 0.14)` light via `--stage-shadow`): the fixed persistent player dock over content.
- **Stories device** (`0 28px 80px rgba(0, 0, 0, 0.60)`): the 9:16 story device floating over the blurred overlay.
- **Anniversary poster** (`inset 0 1px 0 rgba(255, 255, 255, 0.7), 0 18px 40px rgba(0, 0, 0, 0.28)`): the commemorative zine poster with a top paper edge highlight.
- **Poster / cover show art** (`0 12px 28px rgba(0, 0, 0, 0.36)` and `0 8px 20px rgba(0, 0, 0, 0.14)`): show covers inside the poster and Stories device.
- **Cover tiles / stack** (`0 8px 18px rgba(0, 0, 0, 0.34)` and `0 2px 6px rgba(0, 0, 0, 0.14)`): hero cover tiles and stacked trail covers.
- **Episode drawer** (`-8px 0 28px rgba(15, 23, 42, 0.20)`): the incumbent slide-in drawer edge from `search.css`.

### Named Rules
**The Functional Lift Rule.** Editorial cards and panels stay flat with 1px borders and tonal plates; a shadow is allowed only on something that floats or overlays the page (audio dock, poster, cover art, Stories device, drawer).

## Shapes

Crisp printed sheets with friendly but modest control corners. Full-width editorial constructs — hero headers, KPI/ledger strips, result streams, methodology TOC rows — keep **0px** square corners and rely on 1–2px rules. Interactive controls use small 4–10px radii (code 3px, chips 999px, buttons/search 5px, badges/pills 4–6px, small tabs 7–8px, series tabs 10px), cards/panels 12–14px, and the Stories device 28px. Borders are consistently 1px for structure, 1.2–1.5px for strong accents, 2px for section rules, and 3px for inset active-track underlines and the Entrevista plate edges.

**Signature geometry:** the carved **hanko seal** is a 112px square (82px small) with 15px/11px radius, 3.5px hanko border, inset 5px inner 1.2px border, and a -7deg rotation; the **B9 slash** is an 8×10px hanko parallelogram (`skewX(-18deg)`); the commemorative poster uses crop marks and a 1.5px hanko vertical rule at 34px. Hairline horizontal rules and dashed separators anchor lists; pill chips are reserved for small filter/action controls.

### Named Rules
**The Square Sheet Rule.** Full-width editorial constructs (hero, ledger strips, result streams, TOC rows) keep 0px corners; interactive controls stay between 4px and 10px, cards and panels between 12px and 14px, and chips are 999px pills.

**The Stamp-Only Rotation Rule.** The hanko seal is the one rotated element (-7deg); every other control and card stays upright, using only small `translateY` hover/press shifts.

## Components

### Buttons
- **Shape:** tactile zine buttons (`btn-zine`) at 5px radius (`rounded.sm`), minimum height 44px, padding 0.62rem 1.2rem, inline-flex centered with 0.45rem gap; DM Sans 700 at 0.86rem with 0.01em tracking. Hover/press micro-motion: `transform: translateY(1px)` on `:active`; transitions 0.12–0.15s.
- **Primary:** `--zine-hanko` background (`#c81e2b` light / `#cf2433` dark), white text; hover deepens (`#a91823` light / `#b51b28` dark).
- **Paper:** paper-card background, text-paper ink, 1px paper-border; hover sets border to text-paper (used for "Ver episódio" / secondary actions).
- **Ink / Stage:** `--stage-card` background, `--stage-text` color, 1px `--stage-border`; hover sets border to `--stage-text`.
- **Lime / Alt ghost:** transparent background, `--stage-accent-alt` text, `--stage-border` border; hover sets border to `--stage-accent-alt` (on Entrevista plates, switches to `--interview-accent` and `--interview-accent-border`).
- **Bib / Bridge:** `--zine-bib-paper` (`#047857` light, hover `#036449`) and `--zine-bridge-paper` (`#7e22ce` light, hover `#6b1ab0`) with white text in light mode. In dark mode (`:root[data-theme="dark"]`), bright semantic fills (`#34d399` / `#c084fc`, hover `#6ee7b7` / `#d8b4fe`) pair with dark **Sumi Ink** (`#0f1115`) foreground text.
- **Rhythm blocks (`.rhythm-block`):** 38px-tall 6px-radius timeline buttons colored with `--zine-altay-paper` / `--zine-ken-paper`; white text in light mode and dark `#0f1115` text in dark mode.
- **Dense variants:** inline min-height 34–40px overrides appear in tight card/row contexts; the 44px default is the normative touch target.

### Chips & Filters
- **Filter pills (`retro-chip`):** 999px pill, min-height 34px, padding 0.35rem 0.9rem, DM Sans 700 at 0.72rem; paper-card fill, text-paper ink, 1px paper-border. Active state inverts to text-paper background with paper text and dark border. On the Entrevista plate, pills switch to `--interview-pill-active-bg` / `--interview-pill-active-text` (`#14266b` + `#ffffff` light / `#d9f99d` + `#0f1115` dark).
- **Field / legend chips (`field-legend-btn`, `interview-field-pill`):** DM Sans 0.6–0.66rem pills with 999px radius and a colored field dot; adaptive `--interview-*` tokens.
- **Inner-tab chips (`chip`, `pill-btn`):** 4px radius, paper-card fill with paper-border, 0.8rem; active pill inverts to text-paper bg with paper text.
- **Bridge concept chips (`bridge-chip`):** stacked button cards with 12px radius, `--interview-card` fill, `--interview-text`, 1px `--interview-border`, 0.42rem 0.72rem padding; label 0.78rem/600 + count DM Sans 0.6rem/700 `tabular-nums` muted. Active state gets `--interview-accent` border and `--interview-accent-bg` fill; hover/focus-visible shows a 2px `--zine-hanko` outline with 2px offset.

### Cards & Containers
- **Forensic dark/stage cards (`forensic-card`):** 14px radius, `--stage-card` background, 1px `--stage-border`, padding 1.35rem 1.5rem, flex column with 0.75rem gap; title Bricolage 700 1.22rem, body `--stage-text-soft` at 0.88rem, credit/meta DM Sans 0.68rem `--stage-text-muted`. Special tints: bridge cards use `--stage-bridge` border; audit cards use `--stage-bib` border.
- **Hero cover strip (`hero-cover-strip`) & cover separators (`cover-pair-sep`):** consume adaptive `--stage-card`, `--stage-border`, `--stage-text`, and `--stage-text-muted` tokens (with `.graph-inspector .cover-pair-sep` falling back to `--zine-text-paper-muted` inside paper drawers).
- **Interview cards:** 12px radius, `--interview-card` fill, 1px `--interview-border`, padding 0.95rem 1rem, stacked flex column with 0.28rem gap: a top row holds the 72px square cover plus 1.05rem Bricolage guest name, 0.8rem muted role and field pill; a full-width footer sits flush with the card's left padding for the 0.76rem bio summary, suggested theme links, and play button. Hover lifts -1px with accented border.
- **Paper editorial cards & charts:** `zine-card` / `retro-res-card` are paper-card with 1px paper-border and 12px radius, padding 1.4–1.65rem; inner Busca/Trilhas result streams flatten cards into hairline-ruled rows (transparent, radius 0, bottom border only). Data visualizations in `scienceView.js` consume adaptive paper tokens so axes, labels, and surfaces invert cleanly across light and dark modes.
- **Series bridge card:** `--interview-bridge-bg` and `--interview-bridge-card` plate, 14px radius, 1px `--interview-border` plus a 2–4px hanko accent; editorial display title and DM Sans body.
- **Elevation:** flat at rest; see Elevation & Depth. **Padding scale:** 0.7–1rem compact rows, 1.35–1.65rem editorial cards.

### Inputs & Fields
- **Search inputs (`search-row`, `studio-toolbar`):** paper-card background, 1px paper-border, 5px radius, padding 0.68rem 0.9rem, DM Sans 0.92rem, text-paper ink; selects match with 0.62rem 0.78rem padding. Focus shows a 2px hanko outline with 1px offset (`search.css`) while global `:focus-visible` uses 2px hanko with 2px offset.
- **Retro search bar:** wrapper is paper-card, 12px radius, 1.5px `--zine-paper-border`, padding 0.45rem 0.5rem 0.45rem 1.1rem; inner input is borderless/transparent DM Sans 1rem text-paper with minimum width 160px; `:focus-within` shows a 2px hanko outline with 2px offset.
- **Browser surfaces:** caret uses hanko; `::selection` uses rgba(200, 30, 43, 0.18) with text-paper ink (and rgba(224, 52, 66, 0.36) with `#f6f1e6` in dark mode). No dedicated error/disabled field treatment is defined in the incumbent surface; keep native disabled affordance and do not invent color states.

### Navigation
- **Sticky topbar:** adaptive `--topbar-bg` (`rgba(247, 247, 245, 0.94)` light / `rgba(11, 13, 18, 0.96)` dark) with 1px `--stage-border` bottom and `--stage-text`; a 3px reading-progress rail (`--topbar-track` track, hanko fill, 0.12s linear width transition) sits at the very top.
- **Brand:** 30px square hanko mini (`10`) at 6px radius with white Bricolage 800 0.88rem; title Bricolage 800 1.05rem tight -0.02em; sub DM Sans 0.7rem `tabular-nums` in `--stage-text-muted`.
- **Tabs (`studio-tab`):** transparent, min-height 36px, padding 0.4rem 0.8rem, 7px radius, DM Sans 0.88rem/500 in `--stage-text-muted`; hover fills `--stage-card` and `--stage-text`; active fills `--stage-card`, `--stage-text`, 1px `--zine-hanko` border, and 700 weight, no shadow. 0.15s background/color/border transitions.
- **Topbar actions:** `⌘K Buscar` is a `--stage-card` 8px-radius DM Sans 0.74rem button with 1px `--stage-border`; Stories uses `--stories-btn-bg` / `--stories-btn-text` with a `--stories-btn-sparkle` icon (`#c81e2b` light / `#d9f99d` dark). On mobile the topbar inner wraps and tabs wrap.
- **Series switcher (`series-switch-tab`):** two-column track switcher above the retrospective; 10px radius cards, `--stage-card-muted` fill; active theme tab flips to `--stage-card` with `--stage-text`, `--zine-hanko` border, `--zine-hanko-text` kicker, and inset 3px `--zine-hanko` bottom bar; active Entrevista tab switches to `--interview-card-muted` with `--interview-text`, `--interview-accent` border, and inset 3px `--interview-accent` bottom bar. Stacks to one column at ≤640px.

### Persistent Audio Dock (signature)
Fixed bottom-right at `bottom: 1rem`, `right: 1.25rem`, width `min(710px, calc(100vw - 2rem))`; adaptive `--stage-card` background, `--stage-text`, 1.2px `--stage-border`, 14px radius, and `--stage-shadow` lift. Controls use DM Sans 700 with `tabular-nums` (`.player-auto-toggle` binds to `--stage-text-muted` at 0.78rem), 7px radius, min-height 30px; title DM Sans 0.86rem; timestamps alone use `ui-monospace`. At ≤640px it spans `left/right: 0.5rem`.

### Hanko Seal & Audit Stamp (signature)
Carved 112px square seal (82px small) rotated -7deg: 15px/11px radius, 3.5px hanko border, inset 5px 1.2px inner border, rgba(200, 30, 43, 0.08) fill, Bricolage 800 top line and tracked DM Sans 700 mid/bottom lines using `--zine-hanko-text`. The compact audit stamp is a 4px-radius DM Sans 0.65rem pill with `--hanko-stamp-border`, `--hanko-stamp-bg`, and `--hanko-stamp-text` for "CONFERIDO NO ÁUDIO".

### Stories 9:16 Device (signature)
Full-screen overlay rgba(9, 11, 15, 0.88) with `backdrop-filter: blur(10px)`; 396×820px rounded 28px device with 1.5px border, three theme plates (warm paper, cobalt, ink), 44px round controls, 48px hanko CTA at 12px radius (DM Sans 0.76rem 700, 0.04em tracking), 38px topic pills, and 5-segment progress bar.

## Do's and Don'ts

### Do:
- **Do** build pages as full-bleed stage / warm-paper / research-cobalt chapter plates with a 1296px inner measure, toggling adaptive text and border tokens when the plate or color scheme changes.
- **Do** use Hanko Vermilion as the single primary identity/action color, `--zine-hanko-text` (`#c81e2b` light / `#f87171` dark) for accessible red foregrounds, and Matcha Lime as dark-plate data ink/active-track signal; keep semantic accents strictly for their evidence meanings (Ken amber/russet, Altay sky/cobalt, bib emerald/forest, bridge violet/purple).
- **Do** use dark ink (`#0f1115`) foreground text on bright dark-mode semantic fills (`.btn-zine-bib`, `.btn-zine-bridge`, `.rhythm-block`).
- **Do** set display and headings in Bricolage Grotesque 700–800 with -0.025em to -0.03em tracking, body and UI controls/metadata in DM Sans with `tabular-nums`, passages in italic Fraunces 700, and reserve system `ui-monospace` strictly for timestamps, DOIs, and code snippets.
- **Do** keep 44px primary touch targets, 2px hanko focus outlines, WCAG-verified light/dark token pairs, and reduced-motion alternatives for animated maps and graph motion.
- **Do** keep editorial surfaces flat (1px borders and tonal plates first; shadows only on floating/modal layers) and constrain `.retro-band-paper::before` to wide gutters (`@media (min-width: 1400px)`).
- **Do** use square 0px corners for full-width editorial strips/lists/TOC rows and 5–14px radii for controls, cards, and panels; chips are 999px pills.
- **Do** label suggested bridges, cocitations, and semantic similar episodes as suggested relations with "never citation" copy and the bridge-violet accent; keep citations tied to audio passages or show-note evidence.
- **Do** preserve the Naruhodo independence footer/colophon and official feed/cover/Patrick Natan/OpenAlex credits.

### Don't:
- **Don't** introduce generic SaaS dashboard card grids, pastel pill soup, Tailwind-blue drift, gradient text, or glass/blur as decoration.
- **Don't** reuse warm-paper text tokens on dark plates or dark-ink text tokens on light paper plates, and never leave white text on bright dark-mode semantic fills.
- **Don't** add resting box-shadows to editorial cards, KPI strips, or result rows — shadows mean the element floats.
- **Don't** render the `.retro-band-paper::before` vertical hanko margin rule below 1400px where it can intersect content or cards on laptops, tablets, or mobile.
- **Don't** apply rounded corners, stickers, rotations, or offsets to full-width editorial sheets; only the hanko seal rotates (-7deg).
- **Don't** use decorative monospace (`JetBrains Mono` or `ui-monospace`) for UI controls, body prose, or navigation, use Bricolage Grotesque display at body sizes, or set body measure beyond 66–70ch inside full-bleed bands.
- **Don't** use hanko red as large background fills or lime as a general-purpose primary button color; both are signals with specific jobs.
- **Don't** invent colors, fonts, semantic speaker accents, or dark-mode inversions outside the incumbent Naruhodo token set.
- **Don't** remove the editorial hairline rules, wide-gutter hanko margin rule, or tabular evidence metadata to "simplify" a section — they are the system's print voice.
