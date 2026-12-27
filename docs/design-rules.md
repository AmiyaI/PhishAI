# Landing Page Design

A landing page is not a homepage. A homepage serves multiple intents. A landing page wins one intent:

**one offer → one audience → one primary action.**

This skill has two halves. **Part A** decides what the page says and how it is structured. **Part B** is the non negotiable visual system. Work through A before touching B.

## Scope

Apply to all web UI work: landing pages, marketing sites, components, dashboards, prototypes, and design reviews. When a rule here conflicts with a framework default, this file wins. When the user's explicit prompt conflicts with a rule, the user wins.

---

# PART A — Strategy and structure

## A1. Intake

Settle these before designing or writing.

**Purpose**
- What is the ONE primary action? (trial, demo, buy, waitlist, download)
- What is the offer, exactly what do they get?
- What counts as a conversion? (click, signup, purchase)

**Audience and context**
- Who is the ICP?
- What problem are they trying to solve?
- Top three objections, meaning why they do not convert today
- Traffic source: ads, search, social, email
- What do visitors already know when they land?

**Proof and assets**
- Proof points: logos, testimonials, numbers, case studies
- Screenshots, demo video, product GIFs
- Guarantees, refund terms, cancellation terms

**Constraints**
- Brand voice: casual or professional
- Design direction: minimal editorial, playful 3D, glass UI
- Mobile priority?

If the user cannot answer, make a reasonable assumption, state it in one line, and continue. Do not stall the build.

## A2. Page structure

**Above the fold (required)**
1. Headline, outcome plus audience
2. Subheadline, clarifies how and adds specificity
3. Primary CTA, clear verb plus what they get
4. One proof signal, logo strip, stat, or short testimonial
5. Hero visual, product screenshot or video, or a strong illustration

**Mid page (the argument)**
6. Problem to solution, one section
7. Benefits, three to five, outcome driven
8. How it works, three steps
9. Social proof, testimonials or a case study

**Bottom (objection handling)**
10. FAQ, six to twelve questions
11. Risk reversal, trial, cancel anytime, guarantee
12. Final CTA, identical to the top

Include the mandatory tagline reveal section from B11 somewhere in the mid page argument, typically right after the hero or after benefits.

## A3. Layout selection

Pick one and say why.

| Type | Use when |
|---|---|
| **A. Classic hero plus sections** | The product is understandable from a hero screenshot. Most common. |
| **B. Long form story** | You need to educate and overcome skepticism. |
| **C. Minimal conversion page** | High intent traffic (email to known users), or a short offer like a download or waitlist. |
| **D. Comparison page** | Search intent includes alternatives ("X vs Y", "best for"). Usually paired with SEO pages. |

## A4. Conversion rules

**Match message to source.** If traffic comes from ads, mirror the ad headline in the hero and keep the same promise and visual tone.

**Make the next step obvious.** One primary CTA. Never place competing CTAs above the fold.

**Write benefit first.** Features are what it does. Benefits are what that means for them.

**Be specific.**
- ❌ "Save time and streamline"
- ✅ "Cut your weekly reporting from 4 hours to 15 minutes"

**Reduce risk.** Pick at least one: free trial, free plan, no credit card, cancel anytime, money back guarantee.

**Treat objections as a section, not a footnote.** Move the FAQ earlier for high friction offers. Put proof directly beside the claim it supports.

## A5. Copywriting

**Headline formulas**
- "{Outcome} without {pain}"
- "The {category} for {audience}"
- "Ship {result} in {time}"

**Subheadline.** One or two sentences. Clarify what it is and who it is for.

**CTA.** Verb plus what they get. Never "Learn more" or "Submit". Use "Start free trial", "Book a demo", "Get the checklist".

**Benefit bullets.** Bold benefit, then the proof or detail. Example: **Faster iteration** — generate three layout variants in one click.

Note: the copy rules in B1 still apply. No hyphens inside sentences, no orphaned words.

## A6. Build order

Work section by section, in this order:

1. Hero
2. Benefits
3. How it works
4. Proof
5. FAQ
6. Final CTA

Never rebuild the whole page on each iteration. Section by section keeps control and keeps diffs reviewable.

## A7. SEO and AEO

**Do not index** ad only campaign pages or highly time bound offers. Use `noindex` or keep them behind a non indexed path.

**Do index** evergreen offers and pages where search intent matches the promise. Add a clear title and meta description, internal links from the homepage and feature pages, and the FAQ in plain question and answer form for AEO. Add FAQ schema if appropriate.

## A8. Pitfalls

- Too many CTAs above the fold
- Vague value prop: "streamline", "optimize"
- A large feature list with no outcomes
- Proof buried at the bottom
- Mobile layout that breaks readability
- No clear next step

---

# PART B — Visual system

Every visual value must resolve through these rules instead of being invented ad hoc.

## B1. Typography

### Fonts

**Use:** Geist, Manrope, Geist Mono, Poppins.

**Never use:** Inter, Roboto, Arial, Open Sans, Helvetica.

**Never use italic fonts** anywhere in the interface.

**One typeface per site.** Do not pair two fonts unless the prompt explicitly asks for it. Geist Mono is allowed alongside a primary font only for code, data, or numeric UI where a monospace is functionally required.

**Never use ultra bold weights** (900 / black). Cap at semibold or bold.

### Copy rules

**No hyphens in text.** Do not use `-` inside body copy, headings, or labels. Rewrite the phrase instead.

**No orphaned words.** A single word must never sit alone on the last line. Apply `text-wrap: balance` for headings and `text-wrap: pretty` for body copy.

### Type scale

Always resolve font sizes to Tailwind's default type scale. Never leave arbitrary values in place, including `text-[19px]`, `font-size: 22px`, or `1.4rem`.

If an existing size does not land exactly on a step, snap it to the **closest step below**, taking both the size and its paired line height.

| Class | Size | Line height |
|---|---|---|
| `text-xs` | 12px (0.75rem) | 16px |
| `text-sm` | 14px (0.875rem) | 20px |
| `text-base` | 16px (1rem) | 24px |
| `text-lg` | 18px (1.125rem) | 28px |
| `text-xl` | 20px (1.25rem) | 28px |
| `text-2xl` | 24px (1.5rem) | 32px |
| `text-3xl` | 30px (1.875rem) | 36px |
| `text-4xl` | 36px (2.25rem) | 40px |
| `text-5xl` | 48px (3rem) | 1 |
| `text-6xl` | 60px (3.75rem) | 1 |
| `text-7xl` | 72px (4.5rem) | 1 |
| `text-8xl` | 96px (6rem) | 1 |
| `text-9xl` | 128px (8rem) | 1 |

Do not combine scale snapping with independently set custom line heights elsewhere in an audit. Tracking and line height may only be adjusted **within** the value the matched step already provides, so the two rules never fight each other.

### Text styles

Every piece of text uses one of these named styles. Never style text with a loose size and weight. Use the names exactly as written, including capitalization.

| Style | Scale step | Size / line height | Weight |
|---|---|---|---|
| Display 1 | `text-7xl` | 72 / 72 | Semibold |
| Heading 1 | `text-6xl` | 60 / 60 | Semibold |
| Heading 2 | `text-5xl` | 48 / 48 | Semibold |
| Heading 3 | `text-4xl` | 36 / 40 | Semibold |
| Heading 4 | `text-3xl` | 30 / 36 | Semibold |
| Heading 5 | `text-2xl` | 24 / 32 | Semibold |
| Heading 6 | `text-xl` | 20 / 28 | Semibold |
| Title 1 | `text-xl` | 20 / 28 | Medium |
| Title 2 | `text-lg` | 18 / 28 | Medium |
| Title 3 | `text-base` | 16 / 24 | Medium |
| Title 4 | `text-sm` | 14 / 20 | Medium |
| Title 5 | `text-xs` | 12 / 16 | Medium |
| Body 1 | `text-base` | 16 / 24 | Semibold |
| Body 2 | `text-base` | 16 / 24 | Medium |
| Body 3 | `text-base` | 16 / 24 | Regular |
| Body 4 | `text-sm` | 14 / 20 | Semibold |
| Body 5 | `text-sm` | 14 / 20 | Medium |
| Body 6 | `text-sm` | 14 / 20 | Regular |
| Button-lg | `text-lg` | 18 / 28 | Semibold |
| Button-md | `text-base` | 16 / 24 | Semibold |
| Button-sm | `text-sm` | 14 / 20 | Semibold |
| Button-Xsm | `text-xs` | 12 / 16 | Semibold |
| Caption 1 | `text-sm` | 14 / 20 | Medium |
| Caption 2 | `text-sm` | 14 / 20 | Regular |
| Caption 3 | `text-xs` | 12 / 16 | Semibold |
| Caption 4 | `text-xs` | 12 / 16 | Medium |
| Caption 5 | `text-xs` | 12 / 16 | Regular |

Display 1 is used only for the hero heading, from the `lg` breakpoint up. Below that the hero uses Heading 1 (tablet) and Heading 3 (phone).

How the groups work:

- **Display** for the hero heading on large screens only (Display 1).
- **Heading** for page and section headings, largest to smallest. Heading 1 is the hero below `lg`.
- **Title** for card titles, list item titles, labels that lead a block, and nav items.
- **Body** for running text. Within each size, 1 is the strongest weight and the last is regular.
- **Button** for text inside buttons only. Main buttons use Button-md, small header buttons use Button-sm.
- **Caption** for metadata, helper text, badges, timestamps, and fine print.

The sizes come from the type scale above, so a style never introduces an off scale value. If a project needs a new style, add the next number in its group (for example Body 7) built from a scale step, rather than inventing a new name.

In code, define each style once as a reusable class or token with the same name in kebab case (`heading-1`, `body-4`, `button-md`, `caption-2`) and apply that, instead of repeating size and weight utilities on every element.

## B2. Spacing

Only these values. Nothing between them, nothing outside them.

| Token | Value |
|---|---|
| Spacing-0 | 0 |
| Spacing-25 | 2px |
| Spacing-50 | 4px |
| Spacing-75 | 8px |
| Spacing-100 | 12px |
| Spacing-200 | 16px |
| Spacing-300 | 24px |
| Spacing-400 | 32px |
| Spacing-500 | 40px |
| Spacing-600 | 48px |
| Spacing-700 | 64px |
| Spacing-800 | 80px |
| Spacing-900 | 96px |

**Main buttons:** 8px vertical padding, 12px horizontal padding.

## B3. Corner radius

Only use Tailwind's radius values.

**Nested radius formula.** When a shape sits inside another shape and the gap between them is **less than 32px**:

```
inner radius = outer radius − gap
```

Apply this only when the result is **greater than 2**. Below that, leave the inner shape square or unchanged.

Example: an outer card at `rounded-2xl` (16px) with 8px of internal padding gives an inner element an 8px radius (`rounded-lg`).

## B4. Borders and backgrounds

- **Never apply a border to only one side of a card.** Borders go all the way around or not at all. A line between two sections, or between the rows of a list, is not a card's edge: `line-above`, `line-below`, `line-around` and `divide-y` draw it on the page itself, and nothing that carries one has a background, a radius or a border of its own (the guard reads both).
- **Surfaces are flat. Light lives in the luminous sections.** The demo, the FAQ, forms, the navigation and the footer use flat colours only. Gradients, glow and glass are allowed only in the page's luminous sections: the hero stage, why this matters, the key features (root class `benefits-stage`), how it works, the tagline's envelope, the prism and the final CTA. Each is styled only under its own root class, which one component renders once; the stylesheet guard holds every gradient, light colour and animation to those roots. The sections after the hero keep their styles in `styles/sections.css`, which arrives with their chunk, so the first paint's stylesheet carries only the hero's. The signed in app is flat and still while the learner reads and decides. Light there is earned: it follows something the learner got right, at the size of that moment's step on the intensity ladder (`src/reward/ladder.ts`: Steady, Tick, Glint, Glow, Refraction, Spectrum), which holds every step's timing in one table; moving a moment to another step is an owner decision recorded here. It lives under four roots, each written in one component only: three moments, each rendered once on its screen, and the badge art, which its one component draws wherever a badge appears. After an answer, and only then, the round's result panel (`moment-answer`, `AnswerMoment.tsx`, which exists only once the answer is graded) and the round bar (`moment-bar`, `RoundBar.tsx`, lit only while it carries `data-phase="result"`) may carry steps 1 and 2: a soft glow behind a right answer's outcome, one sweep of light for a hard catch or a run of 3, 5 or 8, the new segment lighting and XP rising into the counter. A miss (Steady) has no light. Nothing above a Glint plays mid round, and at most three Glints play in a round. The round summary (`moment-stage`, `RoundSummary.tsx`) is the peak of a round that earned it: a round that counted, with at least 6 of its 8 first answers right (`GLOW_MIN_RIGHT` in `src/reward/moments.ts`), glows, or refracts for a new title or a hidden achievement found: the panel's light blooms and one band crosses it, the parts arrive in reading order, the XP counts up into the level bar, and the biggest thing earned is revealed last. Any other finished round is Steady: the same information, calm, with one line about what comes next, and no light. A level, a new title or an achievement reached in it still plays its own moment, because its XP was earned. Its light stays violet and blue (cyan only in a refraction's band), behind the heading panel alone (the blocks below sit on flat surfaces), with no loop. Each step's limits are held step by step in `ladder.test.ts`: Steady 200 ms; Tick 180 ms with a 300 ms count up; Glint 300 ms; Glow 900 ms with parts 70 ms apart and XP counting up for at most 600 ms; Refraction 700 ms. Owner decision (25 November 2026), for stronger peaks: a round complete with a level reached may run to about 1.8 seconds in all, and a new title to 2 seconds. A moment plays once per earned event, only where it was earned (a summary drawn again after a reload, one asked for on a round this page's own answer did not finish, or an answer shown again, is at its final state at once; a second tab or device that also answered the last message, as the only one left and with the same verdict, and completed the round celebrates too, until the completion can say whether this request closed the round), and starts once the page has stopped scrolling. Nothing waits on any moment: everything is in the page and legible at once, the next control works from the first frame, and any key or press shows the final state, for as long as the moment is on screen. Each earned thing is said once, on screen and to assistive technology. The styles are in `styles/moments.css`, which arrives with the round's chunk, so the landing page never loads them; the guard reads the files (`index.css`, `sections.css`, `moments.css`, `badges.css` and `public.css`) as one stylesheet and takes every duration in it from the step's own tokens. The badge art (`badge-art`, `BadgeArt.tsx`) is the fourth of those roots: an earned achievement is drawn as cut glass with light passing through it, in the glass fish's family (a tinted body the surface shows through, deeper toward its lower edge; a violet core; a bevel lit on the side facing the light, with a fine inner line for its thickness; a caustic low in the face; a thin specular highlight along the lit bevel; the dispersion fringe, cyan with pink split inside it, on the edge the light leaves by; the glyph cut into the glass), with a shape per group, a glyph per achievement and a tier material named Clear, Prism or Spectrum. A locked badge has no glass and no light: a calm silhouette, its outline at 3:1 or more against the page. At 128 pixels and up (the detail and the achievement earned moment), and only there, the earned glass has volume, as the fish has: light blurred deep inside it, a violet core and a gathering of light at the wall it leaves by; the thickness of its walls with a sharp lip, lit where they face the light and cyan then pink where it leaves; a reflection of the room; a hot spot; the glyph's cut in shadow. It is drawn with SVG filters every engine draws alike, each over the badge's own box and clipped to the glass; the sizes shown many at once (24, 40 and 64) have no filter, mask or clip; and forced colours, a request for less transparency or print draw the plain glass instead. Its light sits inside the glass, where no text does; the only light outside it is the soft cast under the 64 and 128 pixel sizes (at 128 with a small caustic, cyan with pink beside it, over the violet pool), which stays within the badge's own box and takes its strength only from `--moment-glow-a`, `--moment-glow-b` and `--moment-cyan`. Its paints (`stop-color`, `fill`, `stroke` and the custom properties that carry them) take only tokens, mixes of them and the white of a highlight, and no rule under its root sets a capped strength of its own. The drawing itself holds no colour: in the badge components a paint is only `none`, the inherited colour or a reference to the badge's own gradient or filter, which two layers hold. First, what is drawn: `src/progression/badges/paint.test.tsx` renders every badge the site ships (every achievement in the registry and the contract, in every state, size, tier and variant, with and without plain glass) and checks the markup itself: every `fill`, `stroke`, `stop-color`, `flood-color`, `lighting-color` and `color` attribute and every inline style paint is `none`, `currentColor` or another colourless keyword, `var(--token)` with no fallback, or `url(#id)` with a plain id. That is exact for the shipped art, whatever form its source takes. Second, how it is written: `frontend/scripts/svg-paint-guard.ts` is a source lint with an allowlist of forms that fails closed, so a colour cannot be introduced in a way the first layer has not yet been run on. A paint may be a literal from the allowlist, a `url(#${id}-name)` reference (built in place or by a `ref()` helper declared in the file), a read by literal key of an `as const` token table of literals that the file never writes to or aliases, or a component's destructured paint prop with a default in these forms; a spread is an inline object checked key by key or an object that holds no paint and no style. Anything else (a helper that returns a colour, interpolation, a cast, a computed key, `__proto__`, a table that is written or aliased) is reported with the form to use. The lint proves the source names no colour of its own in those places; the render test proves the output; neither reads the stylesheet, which the paint guard in `css-guards.ts` holds. The art never animates itself: a badge forms only inside the round summary's reveal, timed by that moment's step (at 128 the light in its volume travels through the glass to where it gathers). Its styles are in `styles/badges.css`, which arrives with the signed in pages that draw badges, never with the landing page. Luminous gradients use only the brand light stops (`--glow-violet #9333ea`, `--glow-blue #0676f2`, `--glow-cyan #5dc3db`, `--glow-pink #f56aa3`, `--glow-orange #e3895f`), with violet covering at least half the glow area. The warm orange comes from the owner's own site; it is light only, used sparingly (one key feature card, the worldwide total in why this matters and the final CTA, never How it works, which keeps to the hero's violet, blue and cyan), and never on text, states, or anything that could read as an error (red flags keep violet, blue, cyan and pink). Behind text, glow is capped at 35% alpha in dark (20% for cyan) and 18% in light, and running text there uses the full ink colour (in the app's moments the light behind text takes its strength only from `--moment-glow-a`, `--moment-glow-b` and `--moment-cyan`, never a number of its own, and reads on the light page by a glass edge where no text sits, not by a stronger fill); stronger light sits only where no text does (the hero halo's core, the bloom behind the hero card, a card's corner glow, the art panels). Dark gradients carry a static grain overlay at about 6% to prevent banding. Glow colours are never used for text, icons, control borders or focus rings.
- **The public pages after the home page have one light each.** The link checker, the guides and the pages for firms carry the home page's signature under five more roots, each written in one component: `scan-stage` (`CheckPage.tsx`), `shelf-stage` (`GuidesPage.tsx`), `specimen-stage` (`GuideStage.tsx`), `firm-stage` (`FirmStage.tsx`) and `practice-stage` (`PracticeCard.tsx`). It says one thing on all of them: light passes over something and shows what it is made of. In the checker, white light enters the glass on the left and leaves on the right as its colours; an answer is crossed by one sweep of 640 ms, and its verdict is on screen and legible from the first frame. In a guide the light passes over the first message once. On Brand watch it is a sonar, whose rings count the characters that differ. The guide for somebody who has just clicked has no light and no motion at all. Behind text these roots take their strength only from `--cta-glow-a` and `--cta-glow-b`; stronger light sits only on the parts the guard names (`PUBLIC_NO_TEXT`), which hold no text. Their styles are in `styles/public.css`, which arrives with those pages, so the landing page never loads them.
- **A verdict is flat and never looks like decoration.** The checker's four outcomes are told by their icon, their words and one state colour (`--danger`, `--warning`, `--success`, or ink for nothing found), which fills the part of the address that counts. No light colour is used for any of it.
- **Evidence is highlighted, never underlined.** A red flag's words carry the fill `--mark` (`#6B21A8` dark, `#E9D5FF` light) and a number, as a highlighter would leave them. An underline on these pages is a link, and nothing in an example may look like something to press. The mark is not a surface, so it is not one of the flat colours below.

### Dark mode background colors

Use only these:

`#000000` · `#181818` · `#1F1F1F` · `#272727` · `#313131` · `#131209`

These are the only flat dark surfaces. Luminous layers (B4) may paint the brand light stops at the alphas above over `#000000` or `#181818`; the ground beneath them is always one of the listed colours.

## B5. Hero section

### Heading color

- **Dark theme:** left to right gradient on the heading text, `#FFFFFF` → `#9B9B9B`.
- **Light theme:** left to right gradient on the heading text, `#000000` → `#666666`.

The hero heading keeps this text gradient. Background light follows the luminous sections rule in B4.

### Layout

- The subheading gets a **max width of 680px**. The hero heading gets 680px with Heading 1, or 800px when it uses Display 1.
- Read the heading copy and insert line breaks at **meaningful** points.
- Never break a line in a way that cuts a phrase awkwardly or makes the sentence harder to read. Break where the thought breaks.

## B6. Icons

**Use:** Phosphor, Solar, or Iconamoon.

**Never use:** Material Icons, Material Symbols.

## B7. Motion

Motion should feel weighted and decelerate into place. Never ship a browser default curve (`ease`, `linear`, `ease-in-out`).

**Base curve:** `ease-[cubic-bezier(0.22,1,0.36,1)]` with `duration-500` for layout and position changes. Color and opacity shifts on hover may use `duration-300`, never shorter than 200ms.

Animate only `transform` and `opacity`. Never animate `top`, `left`, `width`, or `height`.

Respect `prefers-reduced-motion`: replace movement with a plain opacity change.

**Ambient loops.** Decorative loops inside a luminous section may use `cubic-bezier(0.37,0,0.63,1)` (sine) and must last 4s or longer per cycle. They animate transform and opacity only.

**Sound and vibration.** Optional, never alone, and never motion. Sound is on by default and vibration is off (the owner's decisions of 2026-12-10), each has its own setting, kept per learner on the device. A choice is a stored `on` or `off`; no stored choice reads as the default, and an explicit off is always honoured: it survives a sign out of its account on that device (everything else of the learner is removed then), and is removed when another account signs in. A learner of the build before sound was on by default, whose off was then an absent entry, has it written as an explicit off once, on first reading (`migrateLegacyChoices`). Where the choice cannot be read, or the default of on could not be turned off because the browser would not keep the choice, nothing sounds. A mute that could not be saved is held by the page and recorded in the tab's session storage, so a reload of the tab keeps it, and the learner is told it could not be saved; where neither storage can be written and an earlier on is stored, it holds only while the page lives and sound returns after a reload (a known limit, pinned by a test). A tab of the old build left open across the deploy is not handled. The signed in header carries one speaker button on every page, beside the focus timer and the theme buttons: the master switch for every sound, one press to mute or unmute, a press area of at least 44 px, its name saying the state and the press ("Sound on, turn off"), the same width in both states so the bar never shifts, and under 360 px, where the bar has no room, in the menu instead. The round bar carries no speaker (the header is in view during a round). Sound and motion in the footer of the signed in pages has every setting, and vibration only where the device can. Nothing is offered or asked: the learner is not interrupted to choose. Every step of the intensity ladder has exactly one sound and one vibration in `src/reward/ladder.ts`, never longer than the step's own motion (the owner's decision, for a stronger reward feel; the proposal's lengths were 120 ms to 1.2 s), synthesised in the page as struck glass on one E major pentatonic scale: no audio files, centred, never clipping. Loudness climbs the ladder by a clear step (each step 1.5 to 5 LU louder than the one below, as the loudest 400 ms; round complete at least 2 LU over the richest run milestone; the rarest step peaks near -3 dBTP), measured by `e2e/reward-sound.spec.ts`. Crisp but never harsh, every step and every form it takes (a run's lifted ticks, the milestones' harmonies): a struck step reaches its first peak within 6 ms, its brightness belongs to that strike (after the first 30 ms, under 4% of the energy is above 4 kHz, where sustained energy tires the ear), in all under 12% above 4 kHz and under 1% above 8 kHz (no hiss or sizzle), and its ring's centroid stays under 2.6 kHz. A miss is a soft frosted tap that falls a step, never a buzzer, and never rises: a third miss in a row goes lower. A run climbs the scale one note per right answer, a little louder each step; its milestones land on the run's note and grow richer; round complete starts where the longest run ends and resolves onto the tonic chord. No sound plays more than twice in a row. Sound starts only after a press (with sound on by default, the first press anywhere starts the reward sounds' audio), plays once per earned moment as it starts, one per screen, and stops at once when the moment is skipped; every output reads the learner's stored setting at the moment it plays (a change made in another tab counts at once, without waiting for its event; where storage cannot be read, nothing sounds; an off this page could not save holds in this page), and turning a setting off, a skip, moving to another page or leaving cancels anything still on its way. The motion controller does not touch it: reduced motion, the motion pause and a hidden tab change how a moment looks, not whether it is heard. Everything a sound or a vibration says is also on screen in words.

**Focus timer.** The signed in header carries a compact timer control (a disclosure that opens a plain panel under the bar, never a dialog, never opened by the app, never taking focus), built only from the existing tokens, text styles and spacing, and the same width in every state so the bar never shifts; under 420 px the control is its icon alone (its name still holds the time), which is what leaves room for the sound button beside it. The timer belongs to its tab: it is kept in the tab's own session storage and nothing about it is shared with another tab; only the preferences (lengths, the sound's switch, kind and volume) are shared, as plain per learner values. The tab title shows the time left while it runs or is paused. The end of a phase is said through a polite live region, and a break starts by itself without asking anything, so it never interrupts a round; the next focus block waits for the learner's Start. The optional chime follows the reward Sound setting (the header's speaker) and rings in the tab whose phase ended. Optional focus sound (brown noise, pink noise, soft rain) is synthesised in the page, on by default (the owner's decision of 2026-12-10) with its own switch, kind and volume, read from its stored setting at the moment of output like the reward sounds, plays only while the header's Sound (the master) is on and a focus phase runs, and its audio is made only when it is about to play: inside the press that starts or resumes a phase, or, with a phase already running (restored by a reload), at the next press anywhere; a press with no focus phase running makes none (with the master off nothing sounds, the focus sound and the chime included, and the panel says so), and fades in over about 1.5 s and out in under 1.5 s, after which the audio is suspended. Its loudest setting is measured by `e2e/focus-sound.spec.ts` at under -25 LUFS integrated (under the reward Tick's -25.2 LUFS) with a sample peak under -9 dBFS, all three beds within 1 LU of each other, and the volume control a square law. The timer awards nothing: no XP, achievement or score.

**One motion controller.** Every animation, whether an entrance, a loop or scroll driven, follows the motion state of the section it sits in: held when the section is off screen or the tab is hidden, and removed entirely, showing the composed final state, when the visitor pauses animations or prefers reduced motion. The visitor pauses from a visible, keyboard reachable control in the footer of every page (WCAG 2.2.2); the choice is remembered and announced. Scroll driven sequences use CSS scroll timelines where the browser has them, with a reveal on entry where it does not.

### Navigation

**Resting state.** A compact bar that floats off the top edge rather than sitting flush against it, centered and sized to its content. It uses a translucent surface over a background blur so page content stays faintly visible behind it. Spacing comes from B2, radius from B3. During a round (owner decision), a frosted band in the page's own colour runs behind the bar and the round bar under it, from the top edge to just under the round bar, so scrolled content never shows between them or around them; its height is measured from the real bars, and so is the scroll padding that keeps a focused control clear of both.

**Menu toggle.** The open and close icon transforms between its two states instead of swapping instantly. Use an icon from B6 or draw the lines yourself; either way the change is animated with the base curve.

**Mobile menu.** Opens as a full height panel, not a small dropdown. The panel background uses the theme's base surface at high opacity with a strong blur.

**Link entrance.** Links inside the open menu arrive one after another in reading order, each moving up a short distance (Spacing-300, 24px) while fading in. Step each item 60ms after the previous one and cap the total sequence at 400ms so long menus never feel slow.

### Scroll reveals

Sections entering the viewport rise a short distance (Spacing-400, 32px) and fade from 0 to full opacity over 600 to 800ms on the base curve. Reveal each section once; do not replay on scroll back up.

Trigger reveals with `IntersectionObserver` or Framer Motion's `whileInView`. Never attach work to an unthrottled `window.addEventListener('scroll')`, since it runs on every frame and drags down mobile performance.

---

## B8. Content realism

Every piece of sample content should read like it came from a real product with real users.

- **Write the copy.** No placeholder Latin, no "Your headline here". Draft real sentences in the product's voice.
- **People.** Give testimonials and team members full, specific names that fit the product's audience and region. Never reuse one face for two people.
- **Brands and logos.** Invent names that sound like they belong in the product's industry. A logistics tool's customers sound like logistics companies, not generic tech startups.
- **Never invent facts.** On a real product's page, prices, guarantees, statistics, customer counts, testimonials, and logos must come from the user or a real source. When a fact is missing, use a clearly marked placeholder such as `{{price}}` or `{{testimonial}}` instead of making one up. On the PhishAI landing page every figure lives in `frontend/src/features/landing/stakes.ts` with its source's name, year and link, shown and linked beside the figure, worded as the source states it (reported, estimated, in a test, in a study); `stakes.test.ts` fails on a figure without one and on the claims the research rules out.
- **Sample numbers.** In fictional demos and prototypes (where the invented names and brands above are fine), avoid suspiciously round figures. Pricing should look like real pricing, metrics should carry a decimal or an odd final digit, and dates across a list should vary.
- **Banned filler words.** Do not write "revolutionize", "supercharge", "cutting edge", "effortless", "transform your workflow", "take it to the next level", "harness the power", or "world class". Say what the product does in plain terms instead.
- **Scenario frames.** The simulated message sits in a neutral frame that looks like the real client: a mail reading pane (decorative toolbar, subject, sender row), a browser window (tab strip with the page title, address bar, and the page showing its own brand name), or a phone call screen (caller, decorative controls, and the recording's elapsed time only while it plays). The frame follows the theme tokens, is built only from the scenario's own fields, invents nothing the scenario does not carry (no recipient, time, call state or timer), shows every field a red flag may quote, hides decorative controls from assistive technology, and shows nothing that could be read as a clue: the padlock appears only where the scenario's address is https. Elsewhere the frame is as tall as its message; in the demo it is at most as tall as the room left on screen (so the answer buttons stay in view on laptops) and a longer message scrolls inside it, in a named, focusable region, which keeps at least 10rem: when long bars leave less, the whole frame scrolls instead. On phones the answer buttons are sticky at the bottom edge of the viewport while the scenario is on screen.
- **Sentence case** for headings and buttons.
- **System messages.** Confirmations are calm and specific ("Invoice sent to Dana"). Errors say what failed and what to do next ("Upload failed. The file is over 20 MB."). No cute interjections, no exclamation marks.

## B9. States

Every interactive element ships with its full state set:

- **Hover** — background shift, slight scale, or translate
- **Active** — `scale(0.98)` or `translateY(1px)` for physical feedback
- **Focus** — a visible focus ring. Accessibility requirement, not optional.
- **Loading** — skeleton loaders shaped like the real layout, not circular spinners
- **Empty** — a composed "getting started" view, never a blank panel
- **Error** — inline and specific. Never `window.alert()`.

No dead links. A button pointing at `#` is either linked or visually disabled. The current page must be indicated in the navigation.

## B10. Ship requirements

Things that get forgotten and make a page feel unfinished:

- Privacy policy and terms links in the footer
- A custom, branded 404
- Client side form validation for email format and required fields
- A skip to content link for keyboard users
- Cookie consent where the jurisdiction requires it
- A branded favicon
- `<title>`, meta description, `og:image`, and social sharing tags
- Alt text on every meaningful image
- Semantic HTML: `<nav>`, `<main>`, `<article>`, `<aside>`, `<section>`
- A way back from every page
- A check at 390px wide: no horizontal overflow, buttons keep their text inside, and the primary action is visible in the first screen
- Art that is sharp where it is seen: every picture ships at least as many pixels as it covers on screen, on phones at 2x and 3x and on tablets, laptops and wide desktops at 2x, in AVIF and in the WebP a browser without AVIF takes (`e2e/landing-art.spec.ts` checks both). Every browser the build supports decodes WebP, so new art ships no JPEG or PNG fallback. Never upscale a render to get there: size the picture on the page so the model's largest render covers it (the prism's glass fish shows at most 400px wide, 280px on phones, from an 860px file), or, where that cannot work for something with crisp edges, draw it in SVG instead (the envelope scene). Only soft, edgeless light may ship at the model's largest size whatever it covers (the hero conduits, named in `heroPictures.ts`)

## B11. Tagline reveal section (mandatory)

Every landing page includes one large type section stating the core benefit or tagline, separate from the hero. It sits further down the page as its own moment, not stacked directly under the hero.

**Copy**
- Minimum two lines of text.
- A benefit statement or tagline, written in the voice of A5, not a generic section heading.

**Typography**
- Use Heading 3 to Heading 1 from the B1 text styles, depending on line count.
- Max width capped like the hero, so lines break at meaningful points per B5.

**Animation**
- Text starts in a subtle, muted tone, roughly 25 to 35% opacity of the theme's base text color.
- As the section scrolls into view, each word transitions individually from that muted tone to the full text color, in reading order.
- Words activate one at a time as they cross a trigger line, not the entire block flipping at once. The transition uses the base curve from B7, never a linear fade.
- Implement with `IntersectionObserver` per word, or a single scroll listener throttled through `requestAnimationFrame`. Never an unthrottled `window.addEventListener('scroll')`, per B7.
- Under `prefers-reduced-motion`, show the final text at full color right away, with no word by word animation.

---

# Output format

When generating a landing page from scratch, return these in order before writing code:

1. **Page outline** — sections and their order
2. **Hero copy** — headline, subheadline, CTA, proof line
3. **Benefits** — three to five outcome driven bullets
4. **How it works** — three steps
5. **FAQ** — six to twelve questions and answers
6. **SEO / AEO** — index or noindex recommendation, plus title and meta if indexed
7. **Layout recommendation** — A, B, C, or D, and why

Then build section by section per A6.

---

# Quick checklist

**Strategy**
- [ ] One offer, one audience, one primary action
- [ ] No competing CTAs above the fold
- [ ] Specific numbers instead of vague verbs
- [ ] At least one risk reversal
- [ ] Proof sits next to the claim it supports
- [ ] Layout type chosen deliberately

**Visual**
- [ ] Single approved typeface, no italics, no ultra bold
- [ ] No hyphens in copy, no orphaned words
- [ ] Every font size lands on a Tailwind scale step
- [ ] Every text element uses a named text style (Heading, Title, Body, Button, Caption)
- [ ] Every spacing value comes from the spacing table
- [ ] Nested radii follow the formula
- [ ] No single sided card borders; gradients, glow and glass only in the luminous sections (B4)
- [ ] Hero subheading capped at 680px, heading at 680px (Heading 1) or 800px (Display 1), with meaningful line breaks
- [ ] Icons from Phosphor, Solar, or Iconamoon
- [ ] Every transition uses the B7 base curve, scroll reveals use IntersectionObserver, ambient loops follow B7 (sine, 4s or longer), and every animation follows its section's motion state and the footer control
- [ ] Tagline reveal section present, minimum two lines, words activate one at a time on scroll
- [ ] No invented prices, stats, or testimonials; missing facts use marked placeholders
- [ ] Checked at 390px with no overflow

**Content and ship**
- [ ] Real draft copy, believable names and numbers, no banned filler words
- [ ] Hover, active, focus, loading, empty, and error states all present
- [ ] No dead links, current nav item indicated
- [ ] 404, legal links, form validation, favicon, meta tags, alt text

---

## Credits

The no invented facts rule and reduced motion support for the tagline reveal were suggested by [@allen-baler](https://github.com/allen-baler) in [#1](https://github.com/elayadesign/ai-design-skills/pull/1).

Parts of this skill were adapted from [taste-skill](https://github.com/Leonxlnx/taste-skill) by Leon Lin ([@LexnLin](https://x.com/LexnLin)), MIT licensed. Its redesign audit structure, content realism checks, and motion and navigation ideas informed the matching sections here, which have since been rewritten.

<details>
<summary>taste-skill license</summary>

```
MIT License

Copyright (c) 2026 Leonxlnx

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```
</details>
