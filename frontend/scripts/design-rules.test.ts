// Guards the concrete values in docs/design-rules.md across the source, so a
// stray utility class cannot drift from the design system unnoticed.
import { readFileSync, readdirSync, statSync } from 'node:fs'
import { join, relative } from 'node:path'
import { describe, expect, it } from 'vitest'
import {
  BADGE_ROOTS,
  badgePaintViolations,
  LANDING_ROOTS,
  MOMENT_ROOTS,
  PUBLIC_NO_TEXT,
  PUBLIC_ROOTS,
  SECTION_ROOTS,
  animationViolations,
  animationsIn,
  keyframeViolations,
  gradientViolations,
  lightColourViolations,
  momentGlowViolations,
  motionRulesPresent,
  parseRules,
  sectionOf,
  themeTokens,
  topLevel,
} from './css-guards.ts'
import { literalPaintViolations } from './svg-paint-guard.ts'

const SRC = new URL('../src/', import.meta.url).pathname

function sourceFiles(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name)
    if (statSync(path).isDirectory()) return name === 'test' ? [] : sourceFiles(path)
    if (/\.test\.tsx?$/.test(name) || name.endsWith('.d.ts')) return []
    return /\.(tsx?|css)$/.test(name) ? [path] : []
  })
}

const files = sourceFiles(SRC).map((path) => ({ path: relative(SRC, path), text: readFileSync(path, 'utf8') }))
const markup = files.filter((file) => file.path.endsWith('.tsx'))

/** Spacing steps allowed by design rules B2, as Tailwind multipliers of 4px. */
const SPACING = new Set(['0', '0.5', '1', '2', '3', '4', '6', '8', '10', '12', '16', '20', '24'])
const SPACING_CLASS =
  /(?<![\w-])-?(?:p[xytrblse]?|m[xytrblse]?|gap(?:-[xy])?|space-[xy]|inset(?:-[xy])?|top|right|bottom|left|start|end)-(\[[^\]]*\]|[\d.]+)(?![\w.-])/g

const CSS_FILES = files.filter((file) => file.path.endsWith('.css'))
const INDEX_CSS = CSS_FILES.find((file) => file.path === 'styles/index.css')?.text ?? ''
/** The luminous sections after the hero, split out so they load with their chunk (BelowTheFold.tsx). */
const SECTIONS_CSS = CSS_FILES.find((file) => file.path === 'styles/sections.css')?.text ?? ''
/** The app's earned light, split out so it loads with the round's chunk (RoundPage.tsx). */
const MOMENTS_CSS = CSS_FILES.find((file) => file.path === 'styles/moments.css')?.text ?? ''
/** The badge art, split out so it loads with the signed in pages that draw badges (BadgeArt.tsx). */
const BADGES_CSS = CSS_FILES.find((file) => file.path === 'styles/badges.css')?.text ?? ''
/** The focus timer's header control, split out so it loads with the signed in layout (AppLayout.tsx). */
const FOCUS_CSS = CSS_FILES.find((file) => file.path === 'styles/focus.css')?.text ?? ''
/** The public pages after the home page, split out so they load with those pages' chunks. */
const PUBLIC_CSS = CSS_FILES.find((file) => file.path === 'styles/public.css')?.text ?? ''
/** The stylesheet as the browser resolves it, all files as one: nesting flattened, colours and durations normalised (css-guards.ts). */
const RULES = parseRules(`${INDEX_CSS}\n${SECTIONS_CSS}\n${MOMENTS_CSS}\n${BADGES_CSS}\n${FOCUS_CSS}\n${PUBLIC_CSS}`)
/** Where each luminous root's one component lives. */
const ROOT_HOME: Record<string, RegExp> = {
  ...Object.fromEntries(LANDING_ROOTS.map((root) => [root, /^features\/landing\/\w+\.tsx$/])),
  'moment-stage': /^features\/round\/RoundSummary\.tsx$/,
  'moment-answer': /^features\/round\/AnswerMoment\.tsx$/,
  'moment-bar': /^features\/round\/RoundBar\.tsx$/,
  'badge-art': /^progression\/badges\/BadgeArt\.tsx$/,
  'scan-stage': /^features\/check\/CheckPage\.tsx$/,
  'shelf-stage': /^features\/guides\/GuidesPage\.tsx$/,
  'specimen-stage': /^features\/guides\/GuideStage\.tsx$/,
  'firm-stage': /^features\/business\/FirmStage\.tsx$/,
  'practice-stage': /^features\/reading\/PracticeCard\.tsx$/,
}
const DOCS = readFileSync(new URL('../../docs/design-rules.md', import.meta.url), 'utf8')

/** The component files that render each luminous section's root, and how many times. */
function rootUses(root: string): { path: string; count: number }[] {
  const pattern = new RegExp(`className=[^>]*?(?<![\\w-])${root}(?![\\w-])`, 'g')
  return markup.map((file) => ({ path: file.path, count: (file.text.match(pattern) ?? []).length })).filter((use) => use.count > 0)
}

/**
 * Strengths of light that sit behind text, and their caps (design rules B4):
 * 35% in the dark theme (20% for cyan), 18% in the light theme. The hero
 * halo's core, the bloom behind the card and a card's corner glow peak where
 * no text sits; e2e/hero.spec.ts measures the text on all of them.
 */
const TEXT_GLOW: Record<string, { dark: number; light: number }> = {
  '--halo-mid': { dark: 35, light: 18 },
  '--halo-edge': { dark: 35, light: 18 },
  '--cta-glow-a': { dark: 35, light: 18 },
  '--cta-glow-b': { dark: 35, light: 18 },
  // The app's moments (styles/moments.css): the only strengths their light behind text may take.
  '--moment-glow-a': { dark: 35, light: 18 },
  '--moment-glow-b': { dark: 35, light: 18 },
  '--moment-cyan': { dark: 20, light: 18 },
}
/** The strengths the app's moments may use for light behind text (momentGlowViolations). */
const MOMENT_TEXT_GLOW = ['--moment-glow-a', '--moment-glow-b', '--moment-cyan']
/** The same on the public pages, which take the final CTA's. */
const PUBLIC_TEXT_GLOW = ['--cta-glow-a', '--cta-glow-b']
const CAPPED_TEXT_GLOW = [...MOMENT_TEXT_GLOW, ...PUBLIC_TEXT_GLOW]

function findAll(pattern: RegExp): string[] {
  return markup.flatMap((file) => [...file.text.matchAll(pattern)].map((match) => `${file.path}: ${match[0]}`))
}

describe('design rules', () => {
  it('scans the source', () => {
    expect(markup.length).toBeGreaterThan(10)
  })

  it('uses only the spacing scale (B2)', () => {
    const offenders = markup.flatMap((file) =>
      [...file.text.matchAll(SPACING_CLASS)]
        .filter((match) => !SPACING.has(match[1] ?? ''))
        .map((match) => `${file.path}: ${match[0]}`),
    )
    expect(offenders).toEqual([])
  })

  it('sets text through the named text styles only (B1)', () => {
    expect(findAll(/(?<![\w-])text-(?:xs|sm|base|lg|xl|[2-9]xl|\[[^\]]*\])(?![\w-])/g)).toEqual([])
    expect(findAll(/(?<![\w-])(?:font-(?:thin|extralight|light|normal|medium|semibold|bold|extrabold|black)|leading-\S+)(?![\w-])/g)).toEqual([])
  })

  it('never uses italics or ultra bold weights (B1)', () => {
    expect(findAll(/(?<![\w-])(?:italic|font-black|font-extrabold)(?![\w-])/g)).toEqual([])
    const css = files.filter((file) => file.path.endsWith('.css'))
    for (const file of css) {
      expect(file.text).not.toMatch(/font-style:\s*italic/)
      expect(file.text).not.toMatch(/font-weight:\s*(?:800|900)/)
    }
  })

  it('keeps the sections after the hero out of the first paint\'s stylesheet', () => {
    expect(SECTIONS_CSS).not.toBe('')
    const css = CSS_FILES.filter((file) => file.path.startsWith('styles/')).map((file) => file.path).sort()
    expect(css).toEqual(['styles/badges.css', 'styles/focus.css', 'styles/index.css', 'styles/moments.css', 'styles/public.css', 'styles/sections.css'])
    // index.css (loaded before the first paint) styles the hero; every later section lives in sections.css.
    const later = LANDING_ROOTS.filter((root) => root !== 'hero-stage')
    const lateIndex = parseRules(INDEX_CSS).filter((rule) => later.some((root) => rule.selector.startsWith(`.${root}`)))
    expect(lateIndex.map((rule) => rule.selector)).toEqual([])
    expect(parseRules(SECTIONS_CSS).some((rule) => rule.selector.includes('hero-'))).toBe(false)
    for (const root of later) expect(SECTIONS_CSS, root).toContain(`.${root} {`)
    // Only the chunk after the hero brings it in.
    expect(files.filter((file) => file.text.includes("styles/sections.css'")).map((file) => file.path)).toEqual(['features/landing/BelowTheFold.tsx'])
    // The app's moments live only in moments.css, which only the round page brings in, so the landing page never loads them.
    for (const root of MOMENT_ROOTS) expect(MOMENTS_CSS, root).toContain(`.${root} {`)
    const elsewhere = parseRules(`${INDEX_CSS}\n${SECTIONS_CSS}`).filter((rule) => MOMENT_ROOTS.some((root) => rule.selector.includes(root)))
    expect(elsewhere.map((rule) => rule.selector)).toEqual([])
    expect(parseRules(MOMENTS_CSS).filter((rule) => !rule.at.some((at) => at.startsWith('@keyframes')) && sectionOf(rule.selector) === null && !rule.selector.startsWith(':root[data-theme')).map((rule) => rule.selector)).toEqual([])
    expect(files.filter((file) => file.text.includes("styles/moments.css'")).map((file) => file.path)).toEqual(['features/round/RoundPage.tsx'])
    // The public pages' light lives only in public.css, which only those pages bring in, so the landing page never loads it.
    for (const root of PUBLIC_ROOTS) expect(PUBLIC_CSS, root).toContain(`.${root} {`)
    expect(parseRules(`${INDEX_CSS}\n${SECTIONS_CSS}\n${MOMENTS_CSS}\n${BADGES_CSS}`).filter((rule) => PUBLIC_ROOTS.some((root) => rule.selector.includes(root))).map((rule) => rule.selector)).toEqual([])
    expect(files.filter((file) => file.text.includes("styles/public.css'")).map((file) => file.path).sort()).toEqual([
      'features/business/FirmStage.tsx',
      'features/check/CheckPage.tsx',
      'features/guides/GuideStage.tsx',
      'features/guides/GuidesPage.tsx',
      'features/reading/PracticeCard.tsx',
    ])
    // The badge art lives only in badges.css, which only BadgeArt.tsx brings in (the signed in pages' chunks), so the landing page never loads it.
    for (const root of BADGE_ROOTS) expect(BADGES_CSS, root).toContain(`.${root} {`)
    const badgesElsewhere = parseRules(`${INDEX_CSS}\n${SECTIONS_CSS}\n${MOMENTS_CSS}`).filter((rule) => BADGE_ROOTS.some((root) => sectionOf(rule.selector) === root))
    expect(badgesElsewhere.map((rule) => rule.selector)).toEqual([])
    // Besides the art, only the shelf's own flat styles (achievement-…), which the light guards hold like any other rule.
    expect(parseRules(BADGES_CSS).filter((rule) => !BADGE_ROOTS.some((root) => sectionOf(rule.selector) === root) && !topLevel(rule.selector, ',').every((part) => /^(?::root\[data-motion=["']?still["']?\]\s+)?\.achievement-[a-z]+\S*$/.test(part.trim()))).map((rule) => rule.selector)).toEqual([])
    expect(files.filter((file) => file.text.includes("styles/badges.css'")).map((file) => file.path).sort()).toEqual(['progression/badges/AchievementShelf.tsx', 'progression/badges/BadgeArt.tsx'])
    // The focus timer's header control lives only in focus.css, which only the signed in layout brings in, so the landing page never loads it; and the other stylesheets hold none of it.
    expect(FOCUS_CSS).toContain('.focus-dock {')
    expect(parseRules(`${INDEX_CSS}\n${SECTIONS_CSS}\n${MOMENTS_CSS}\n${BADGES_CSS}`).filter((rule) => rule.selector.includes('.focus-')).map((rule) => rule.selector)).toEqual([])
    expect(parseRules(FOCUS_CSS).filter((rule) => !rule.selector.startsWith('.focus-')).map((rule) => rule.selector)).toEqual([])
    expect(files.filter((file) => file.text.includes("styles/focus.css'")).map((file) => file.path)).toEqual(['layout/AppLayout.tsx'])
  })

  it('paints the badge art only from the tokens and keeps its light at the theme’s caps (B4)', () => {
    expect(badgePaintViolations(RULES, MOMENT_TEXT_GLOW)).toEqual([])
    const caught = (css: string) => badgePaintViolations(parseRules(css), MOMENT_TEXT_GLOW)
    // A literal colour in an SVG paint, which the gradient checks never see (Codex's review of #33).
    expect(caught('.badge-art .ba-core-0 { stop-color: #ff0000; }')).not.toEqual([])
    expect(caught('.badge-art .x { fill: red; }')).not.toEqual([])
    expect(caught(":root[data-theme='light'] .badge-art .x { stroke: rgb(255 0 0); }")).not.toEqual([])
    expect(caught('.badge-art .x { color: oklch(70% 0.2 30); }')).not.toEqual([])
    // Or kept in a custom property, to be painted through it.
    expect(caught('.badge-art .badge-svg { --ba-x: hsl(0 100% 50%); }')).not.toEqual([])
    expect(caught('.badge-art { --ba-x: color-mix(in oklab, var(--glow-violet) 30%, gold); }')).not.toEqual([])
    // A capped strength raised for the badge alone, past the cap the theme's root holds (Codex's review of #33).
    expect(caught(':root[data-theme=light] .badge-art { --moment-glow-a: 100%; }')).not.toEqual([])
    expect(caught('.badge-art .badge-cast { --moment-cyan: 40%; }')).not.toEqual([])
    // The real thing passes: tokens, mixes of tokens, the highlight's white, transparent and currentColor.
    expect(caught('.badge-art .ba-core-0 { stop-color: var(--glow-violet); stop-opacity: 0.9; }')).toEqual([])
    expect(caught('.badge-art .badge-svg { --ba-lilac: color-mix(in oklab, var(--glow-violet) 30%, white); --ba-tint-mid: 0.42; }')).toEqual([])
    expect(caught('.badge-art .ba-highlight { stroke: white; } .badge-art .x { fill: currentColor; stroke: transparent; }')).toEqual([])
    // A token with a fallback is a token: the fallback is read as a paint of its own (Codex's verification of #33).
    expect(caught('.badge-art .x { stop-color: var(--ink, white); fill: var(--glow-violet, var(--ink)); }')).toEqual([])
    expect(caught('.badge-art .x { stop-color: var(--ink, red); }')).not.toEqual([])
    expect(caught('.badge-art .x { stop-color: var(--ink, #ff0000); }')).not.toEqual([])
    // A colour function, wherever it sits (Codex's third pass on #32: these passed after the fallback change).
    expect(caught('.badge-art .x { stop-color: color(srgb 1 0 0); }')).not.toEqual([])
    expect(caught('.badge-art .x { stop-color: var(--missing, color(srgb 1 0 0)); }')).not.toEqual([])
    expect(caught('.badge-art .badge-svg { --ba-x: color(srgb 1 0 0); }')).not.toEqual([])
  })

  it('keeps the badge art still: it never animates itself, and a forming badge is the round summary’s moment (B4, B7)', () => {
    const badgeRules = RULES.filter((rule) => BADGE_ROOTS.some((root) => sectionOf(rule.selector) === root))
    expect(badgeRules.length).toBeGreaterThan(10)
    expect(animationsIn(badgeRules).animated).toEqual([])
    expect(badgeRules.filter((rule) => rule.declarations.some((d) => d.property.startsWith('transition'))).map((rule) => rule.selector)).toEqual([])
    expect(BADGES_CSS).not.toMatch(/@keyframes/)
    // A badge forms only in the summary's reveal, timed by the summary's step, under its root.
    expect(MOMENTS_CSS).toMatch(/\.moment-reveal-badge \{[^}]*animation: moment-badge-settle calc\(var\(--step-duration\)/)
    // Its glass assembles there, part by part, each under the summary's root: the body, the band, the highlight, the caustic, the fringe last.
    // At 128 its volume takes part too: the light deep in the glass travels through it, and the hot spot catches with the highlight.
    for (const part of ['ba-glass', 'ba-sheen', 'ba-highlight', 'ba-caustic', 'ba-fringe', 'ba-v-inside', 'ba-v-cut', 'ba-v-light', 'ba-v-glints']) {
      expect(MOMENTS_CSS, part).toMatch(new RegExp(`\\.moment-reveal-badge \\.${part} \\{[^}]*animation: moment-badge-[a-z]+ calc\\(var\\(--step-duration\\)`))
    }
  })

  it('gives the large badges’ volume a plain fallback and takes every one of its colours from the stylesheet (B4)', () => {
    // Forced colours, less transparency and print drop the volume, in the stylesheet and in the drawing, under one query.
    const plain = readFileSync(new URL('../src/progression/badges/plainGlass.ts', import.meta.url), 'utf8')
    const query = /PLAIN_GLASS_QUERY = '([^']+)'/.exec(plain)?.[1] ?? ''
    expect(query).toBe('(forced-colors: active), (prefers-reduced-transparency: reduce), print')
    expect(BADGES_CSS).toContain(`@media ${query} {\n    .badge-art .ba-volume {\n      display: none;`)
    // The drawing holds no colour of its own, so the paint guard above reads every one. The badge
    // components are read with the TypeScript compiler (svg-paint-guard.ts), whatever the syntax: a
    // paint (fill, stroke, stop, flood, lighting colour, color) is only none, the inherited colour
    // or a reference to the badge's own gradient or filter, through every expression, helper,
    // constant, spread and style object it comes from.
    const art = files.find((file) => file.path === 'progression/badges/BadgeArt.tsx')?.text ?? ''
    expect(art).toMatch(/<filter /)
    const badgeComponents = markup.filter((file) => file.path.startsWith('progression/badges/'))
    expect(badgeComponents.map((file) => file.path)).toContain('progression/badges/BadgeArt.tsx')
    for (const file of badgeComponents) expect(literalPaintViolations(file.text, file.path), file.path).toEqual([])
    // The light outside the glass is still only the cast: every filter's region is the badge's own box.
    expect(art).toMatch(/filterUnits: 'userSpaceOnUse' as const, x: 0, y: 0, width: size, height: size/)
  })

  it('reads the stylesheet as the browser resolves it, nested rules included', () => {
    expect(RULES.length).toBeGreaterThan(100)
    // A rule nested under its section comes out with its full selector.
    expect(RULES.some((rule) => rule.selector === '.hero-stage .hero-halo')).toBe(true)
    // A block's own declarations are kept when it also holds nested rules.
    const stage = RULES.find((rule) => rule.selector === '.hero-stage' && rule.declarations.some((d) => d.property === 'isolation'))
    expect(stage?.declarations.map((d) => d.property)).toContain('overflow')
  })

  it('keeps surfaces flat: light lives only in the luminous sections (B4)', () => {
    // No gradient utilities in markup, and no gradient anywhere but the stylesheet.
    expect(findAll(/(?<![\w-])(?:bg-(?:gradient|linear|radial|conic)\S*|from-\S+|via-\S+|to-\S+)/g)).toEqual([])
    for (const file of files.filter((candidate) => !['styles/index.css', 'styles/sections.css', 'styles/moments.css', 'styles/badges.css', 'styles/public.css'].includes(candidate.path))) {
      expect(file.text.match(/(?:linear|radial|conic)-gradient\(/g) ?? [], `${file.path} gradients`).toEqual([])
    }
    // Every gradient sits under a section root, painted only with the brand light stops.
    expect(gradientViolations(RULES)).toEqual([])
    const lit = new Set(RULES.filter((rule) => rule.declarations.some((d) => d.value.includes('gradient('))).map((rule) => sectionOf(rule.selector)))
    lit.delete(null)
    expect([...lit].sort()).toEqual([...SECTION_ROOTS].sort())
    // Each section root is one element in one component: a name alone cannot spread the light.
    for (const root of SECTION_ROOTS) {
      const uses = rootUses(root)
      expect(uses.map((use) => use.count), root).toEqual([1])
      expect(uses[0]?.path, root).toMatch(ROOT_HOME[root] ?? /^$/)
    }
  })

  it('catches the known ways round the light rule', () => {
    const caught = (css: string) => gradientViolations(parseRules(css))
    // A gradient in a rule that also holds a nested rule.
    expect(caught('.demo { background: linear-gradient(#f00, #00f); &:hover { opacity: 0.9; } }')).not.toEqual([])
    // A sibling combinator from a section root paints the sections next to it.
    expect(caught('.hero-stage ~ * { background: linear-gradient(var(--glow-violet), transparent); }')).not.toEqual([])
    expect(caught('.hero-stage + section { background: linear-gradient(var(--glow-violet), transparent); }')).not.toEqual([])
    // A class that only borrows a section's prefix.
    expect(caught('.hero-promo { background: radial-gradient(var(--glow-violet), transparent); }')).not.toEqual([])
    // Colours that are not the light stops: named, system, functional, other tokens.
    for (const colour of ['yellow', 'rebeccapurple', 'gold', 'Canvas', 'ButtonFace', 'rgb(255 0 0)', 'oklch(70% 0.2 30)', 'var(--accent)']) {
      expect(caught(`.hero-stage .x { background: radial-gradient(${colour}, transparent); }`), colour).not.toEqual([])
    }
    // A gradient inside keyframes, where no section scopes it.
    expect(caught('@keyframes shift { from { background: linear-gradient(red, blue); } }')).not.toEqual([])
    // And the real thing passes.
    expect(caught('.hero-stage .x { background: radial-gradient(color-mix(in srgb, var(--glow-violet) var(--halo-core), transparent), transparent); }')).toEqual([])
  })

  it('never uses the light colours for text, icons, control borders or focus rings (B4)', () => {
    expect(findAll(/(?<![\w-])(?:text|border|outline|ring|fill|stroke|decoration|caret|accent)-glow-\w+/g)).toEqual([])
    expect(lightColourViolations(RULES)).toEqual([])
    const caught = (css: string) => lightColourViolations(parseRules(css))
    expect(caught('.text-link { color: var(--glow-cyan); }')).not.toEqual([])
    expect(caught('.hero-stage .label { color: var(--glow-cyan); }')).not.toEqual([])
    expect(caught('.prism-stage .chip { border: 1px solid var(--glow-pink); }')).not.toEqual([])
    expect(caught('.faq-item { box-shadow: 0 0 8px var(--glow-violet); }')).not.toEqual([])
    expect(caught('@keyframes glow { to { box-shadow: 0 0 8px var(--glow-violet); } }')).not.toEqual([])
  })

  it('keeps Display 1 for the hero heading (B1)', () => {
    const uses = markup.filter((file) => /(?<![\w-])display-1(?![\w-])/.test(file.text)).map((file) => file.path)
    expect(uses).toEqual(['features/landing/HeroStage.tsx'])
  })

  it('only animates inside the luminous sections or as an interface state, and loops slowly (B7)', () => {
    expect(animationViolations(RULES)).toEqual([])
    const { loops } = animationsIn(RULES)
    expect(loops.length).toBeGreaterThan(4)
    // No Tailwind animation utilities in markup, and scripted animation only through the motion hook.
    expect(findAll(/(?<![\w-])animate-[a-z]/g)).toEqual([])
    expect(files.filter((file) => file.text.includes('.animate(')).map((file) => file.path)).toEqual(['motion/useScriptedMotion.ts'])
    const caught = (css: string) => animationViolations(parseRules(css))
    // A loop written with longhands, outside any section.
    expect(caught('.demo { animation-name: hero-float; animation-duration: 1s; animation-iteration-count: infinite; }')).not.toEqual([])
    // A fast loop inside a section, and an alternating one whose cycle is still too short.
    expect(caught('.hero-stage .x { animation: hero-float 1000ms var(--ease-sine) infinite; }')).not.toEqual([])
    expect(caught('.hero-stage .x { animation: hero-float 1.5s var(--ease-sine) infinite alternate; }')).not.toEqual([])
    // A one off animation outside a section.
    expect(caught('.faq-item { animation: hero-rise 600ms var(--ease-base) both; }')).not.toEqual([])
    // A selector that only mentions the motion state attribute is not a motion state rule.
    expect(caught('.demo[data-motion="running"] { animation: spin 100ms linear infinite; }')).not.toEqual([])
    // The still state may only swap an interface state's own animation, never animate anything else.
    expect(caught(":root[data-motion='still'] .demo { animation: fade 1s both; }")).not.toEqual([])
    expect(caught(":root[data-motion='still'] .enter { animation-name: enter-fade; }")).toEqual([])
    // Every animation in a list is checked, not just the first.
    expect(caught('.hero-stage .x { animation: slow 6s infinite, fast 100ms infinite; }')).not.toEqual([])
    expect(caught('.hero-stage .x { animation-name: a, b; animation-duration: 6s, 100ms; animation-iteration-count: infinite; }')).not.toEqual([])
    expect(caught('.hero-stage .x { animation: hero-float 3500ms var(--ease-sine) infinite alternate both; }')).toEqual([])
  })

  it('animates only transform and opacity in every keyframe (B7)', () => {
    expect(keyframeViolations(RULES)).toEqual([])
    expect(keyframeViolations(parseRules('@keyframes grow { from { width: 0; } }'))).not.toEqual([])
    expect(keyframeViolations(parseRules('@keyframes glow { to { box-shadow: 0 0 8px black; } }'))).not.toEqual([])
    expect(keyframeViolations(parseRules('@keyframes fade { from { opacity: 0; transform: translateY(8px); } }'))).toEqual([])
  })

  it('makes every animation obey the motion state of its section: held off screen, gone when paused or reduced (B7)', () => {
    expect(motionRulesPresent(RULES)).toEqual({ paused: true, still: true })
    expect(motionRulesPresent(parseRules("[data-motion='paused'] .x { animation-play-state: paused; }"))).toEqual({ paused: false, still: false })
    // Every section that animates renders its motion state on its root, from the shared controller.
    const animatedSections = new Set(animationsIn(RULES).animated.map(sectionOf))
    animatedSections.delete(null)
    expect(animatedSections.size).toBeGreaterThan(2)
    for (const root of animatedSections) {
      const [use] = rootUses(String(root))
      const file = markup.find((candidate) => candidate.path === use?.path)
      expect(file?.text, String(root)).toMatch(/useSectionMotion\(/)
      expect(file?.text, String(root)).toMatch(/data-motion=\{motion\}/)
    }
    // Before the app knows the setting, reduced motion still stops every section.
    expect(INDEX_CSS).toMatch(/@media \(prefers-reduced-motion: reduce\) \{\s*:is\(\.hero-stage, \.stakes-stage, \.benefits-stage, \.steps-stage, \.trace-stage, \.prism-stage, \.cta-stage\)/)
    expect(MOMENTS_CSS).toMatch(/@media \(prefers-reduced-motion: reduce\) \{\s*\.moment-stage,\s*\.moment-stage \* \{\s*animation: none !important;/)
    for (const root of ['moment-answer', 'moment-bar']) {
      expect(MOMENTS_CSS, root).toMatch(new RegExp(String.raw`@media \(prefers-reduced-motion: reduce\) \{\s*\.${root},\s*\.${root} \*,\s*\.${root} \*::before,\s*\.${root} \*::after \{\s*animation: none !important;`))
    }
  })

  it('times every moment by its ladder step: no duration or delay in moments.css but the step’s own (B7, src/reward/ladder.ts)', () => {
    const timed = (css: string) => {
      const found: string[] = []
      for (const rule of parseRules(css)) {
        if (rule.at.some((at) => at.startsWith('@keyframes'))) continue
        for (const { property, value } of rule.declarations) {
          if (!/^animation(?:-duration|-delay)?$/.test(property) || value === 'none') continue
          // Every time in the value must be built from a step token; a bare time is a value the ladder does not own.
          const bare = value.replace(/calc\((?:[^()]|\([^()]*\))*\)/g, (expression) => (/var\(--step-(?:duration|stagger|count)\)/.test(expression) && !/\d(?:ms|s)\b/.test(expression) ? ' ' : expression)).replace(/var\(--step-(?:duration|stagger|count)\)/g, ' ')
          if (/(?<![\w-])[\d.]+m?s\b/.test(bare)) found.push(`${rule.selector} { ${property}: ${value} }`)
        }
      }
      return found
    }
    expect(timed(MOMENTS_CSS)).toEqual([])
    expect(timed('.moment-stage .x { animation: moment-rise 500ms var(--ease-base) both; }')).not.toEqual([])
    expect(timed('.moment-stage .x { animation-delay: calc(var(--step-stagger) + 70ms); }')).not.toEqual([])
    expect(timed('.moment-stage .x { animation: moment-rise calc(var(--step-duration) * 0.6) var(--ease-base) calc(var(--order) * var(--step-stagger)) both; }')).toEqual([])
  })

  it('keeps the round bar flat and still while the learner decides: its light and motion only after an answer (B4)', () => {
    const lit = (rule: { declarations: readonly { property: string; value: string }[] }) =>
      rule.declarations.some(({ property, value }) => /var\(--(?:glow-|tone\b|pulse-core)/.test(value) || value.includes('gradient(') || (property.startsWith('animation') && value !== 'none'))
    const bar = RULES.filter((rule) => sectionOf(rule.selector) === 'moment-bar' && !rule.at.some((at) => at.startsWith('@media')))
    expect(bar.length).toBeGreaterThan(3)
    expect(bar.filter(lit).filter((rule) => !rule.selector.startsWith(".moment-bar[data-phase='result']") && !rule.selector.startsWith('.moment-bar[data-phase="result"]')).map((rule) => rule.selector)).toEqual([])
    // The answer's panel is rendered only once the answer is graded (RoundPlayer.tsx), so its light cannot reach a screen being read.
    const player = files.find((file) => file.path === 'features/round/RoundPlayer.tsx')?.text ?? ''
    expect(player).toMatch(/\{result && moment \? \(\s*<AnswerMoment/)
    // The rules name the amendment and the roots it allows.
    expect(DOCS).toMatch(/moment-answer/)
    expect(DOCS).toMatch(/moment-bar/)
    expect(DOCS).toMatch(/`badge-art`, `BadgeArt\.tsx`/)
  })

  /** Every capped strength set past its cap in either theme, as the browser would resolve it. */
  const overCaps = (rules: Parameters<typeof themeTokens>[0]) => {
    const { dark, light } = themeTokens(rules)
    return Object.entries(TEXT_GLOW).flatMap(([token, cap]) => [
      ...(Number.parseFloat(dark.get(token) ?? 'NaN') <= cap.dark ? [] : [`${token} dark`]),
      ...(Number.parseFloat(light.get(token) ?? 'NaN') <= cap.light ? [] : [`${token} light`]),
    ])
  }

  it('keeps the glow behind text within the caps the rules state (B4)', () => {
    expect(overCaps(RULES)).toEqual([])
    // The rules state the same caps.
    expect(DOCS).toMatch(/35% alpha in dark \(20% for cyan\) and 18% in light/)
  })

  it('reads every theme root the colour-cap guard exempts, so a selector list cannot slip a strength past the cap (Codex’s review of #32)', () => {
    // Codex's reproduction: after the themes' own rules, a selector list of theme roots. The guard
    // exempts it as a theme root, so the cap reader has to read it too: the browser applies 90%.
    const smuggled = [...RULES, ...parseRules(':root, :root[data-theme="light"] { --moment-glow-a: 90%; }')]
    expect(momentGlowViolations(smuggled, CAPPED_TEXT_GLOW)).toEqual([])
    expect(themeTokens(smuggled).light.get('--moment-glow-a')).toBe('90%')
    // In dark the theme's own `:root[data-theme='dark']` still wins over a bare `:root`; in light the later list's own selector wins.
    expect(overCaps(smuggled)).toEqual(['--moment-glow-a light'])
    // As in the browser: `:root` alone sets both themes but loses to a theme's own selector, whatever the order.
    const weaker = [...RULES, ...parseRules(':root { --moment-glow-a: 90%; }')]
    expect(overCaps(weaker)).toEqual([])
    // A theme root inside an at-rule is not read as a theme's value, so it is not exempt either.
    expect(momentGlowViolations(parseRules('@media (min-width: 1px) { :root[data-theme="light"] { --moment-glow-a: 90%; } }'), MOMENT_TEXT_GLOW)).not.toEqual([])
  })

  it('resolves a capped strength by the whole cascade, importance first, so `!important` cannot slip one past the cap (Codex’s verification of #32)', () => {
    // Codex's declaration: a bare `:root` loses to a theme's own selector on specificity, but an important declaration wins over every normal one.
    const important = [...RULES, ...parseRules(':root { --moment-glow-a: 90% !important; }')]
    expect(themeTokens(important).dark.get('--moment-glow-a')).toBe('90%')
    expect(themeTokens(important).light.get('--moment-glow-a')).toBe('90%')
    expect(overCaps(important)).toEqual(['--moment-glow-a dark', '--moment-glow-a light'])
    // Among important declarations, specificity and then order decide again; a later normal one never overrides an important one.
    const both = parseRules(':root[data-theme="light"] { --moment-glow-a: 12% !important; } :root { --moment-glow-a: 90% !important; }')
    expect(themeTokens(both).light.get('--moment-glow-a')).toBe('12%')
    expect(themeTokens(both).dark.get('--moment-glow-a')).toBe('90%')
    expect(themeTokens(parseRules(':root { --moment-glow-a: 10% !important; } :root[data-theme="light"] { --moment-glow-a: 50%; }')).light.get('--moment-glow-a')).toBe('10%')
    // Within one rule, the later declaration wins, unless the earlier is important.
    expect(themeTokens(parseRules(':root[data-theme="light"] { --moment-glow-a: 10%; --moment-glow-a: 30%; }')).light.get('--moment-glow-a')).toBe('30%')
    expect(themeTokens(parseRules(':root[data-theme="light"] { --moment-glow-a: 10% !important; --moment-glow-a: 30%; }')).light.get('--moment-glow-a')).toBe('10%')
  })

  it('holds the moments’ and the badge art’s light together: every probe from the reviews of #32 and #33 is caught by the combined guards, and the real stylesheet passes them all', () => {
    /** Every light guard at once, as CI runs them over the one stylesheet, and the caps as the cascade resolves them. */
    const guarded = (css: string) => {
      const rules = [...RULES, ...parseRules(css)]
      return [...momentGlowViolations(rules, CAPPED_TEXT_GLOW), ...badgePaintViolations(rules, MOMENT_TEXT_GLOW), ...gradientViolations(rules), ...lightColourViolations(rules), ...overCaps(rules)]
    }
    expect(guarded('')).toEqual([])
    const probes = [
      // #32: a selector list of theme roots, an important bare root, a flat colour and a light kept in a custom property behind text.
      ':root, :root[data-theme="light"] { --moment-glow-a: 90%; }',
      ':root { --moment-glow-a: 90% !important; }',
      '.moment-stage .moment-light { background-color: color-mix(in srgb, var(--glow-violet) 90%, transparent); }',
      '.moment-stage { --lit: color-mix(in srgb, var(--glow-violet) 90%, transparent); }',
      '.moment-stage { --moment-glow-a: 90%; }',
      // #33: a literal SVG paint, a capped strength raised for the badge alone, and the cast light at full strength, as a gradient or a flat colour.
      '.badge-art .ba-core-0 { stop-color: #ff0000; }',
      ':root[data-theme=light] .badge-art { --moment-glow-a: 100%; }',
      '.badge-art .badge-cast { background: radial-gradient(var(--glow-blue), transparent); }',
      '.badge-art .badge-cast { background-color: var(--glow-violet); }',
      ":root[data-theme='light'] .badge-art .badge-cast { background-color: color-mix(in srgb, var(--glow-violet) 40%, transparent); }",
      // A token's fallback is a paint too.
      '.badge-art .x { stop-color: var(--ink, red); }',
      // Every colour function and literal, in a paint, in a token's fallback, and in a custom property under the badge (Codex's third pass on #32).
      '.badge-art .x { stop-color: color(srgb 1 0 0); }',
      '.badge-art .x { stop-color: var(--missing, color(srgb 1 0 0)); }',
      '.badge-art .badge-svg { --ba-x: color(srgb 1 0 0); }',
      '.badge-art .x { fill: rgb(255 0 0); }',
      '.badge-art .x { fill: rgba(255, 0, 0, 0.5); }',
      '.badge-art .x { stroke: hsl(0 100% 50%); }',
      '.badge-art .x { stroke: hsla(0, 100%, 50%, 0.5); }',
      '.badge-art .x { fill: hwb(0 0% 0%); }',
      '.badge-art .x { fill: lab(50% 40 20); }',
      '.badge-art .x { fill: lch(50% 40 20); }',
      '.badge-art .x { fill: oklab(0.6 0.1 0.1); }',
      '.badge-art .x { fill: oklch(70% 0.2 30); }',
      '.badge-art .x { fill: color-mix(in srgb, red 50%, blue); }',
      '.badge-art .x { fill: color-mix(in oklab, var(--glow-violet) 30%, rgb(255 0 0)); }',
      '.badge-art .x { fill: #ff0000; }',
      '.badge-art .x { fill: var(--ink, #123456); }',
      '.badge-art .x { fill: gold; }',
      '.badge-art .badge-svg { --ba-y: var(--glow-violet, oklch(70% 0.2 30)); }',
    ]
    for (const probe of probes) expect(guarded(probe), probe).not.toEqual([])
    // The badge-svg exemption still holds: its drawing may be at full strength, where no text sits.
    expect(guarded('.badge-art .badge-svg { --ba-lit: var(--glow-violet); } .badge-art .ba-core-0 { stop-color: var(--glow-violet); }')).toEqual([])
  })

  it('takes the light behind text in the app’s moments only from the capped strengths, in both themes (B4)', () => {
    expect(MOMENT_TEXT_GLOW.every((token) => token in TEXT_GLOW)).toBe(true)
    expect(momentGlowViolations(RULES, CAPPED_TEXT_GLOW)).toEqual([])
    const caught = (css: string) => momentGlowViolations(parseRules(css), MOMENT_TEXT_GLOW)
    // A literal strength in the light theme's own rule (the bypass this guard was written for).
    expect(caught(":root[data-theme='light'] .moment-stage .moment-light { background: radial-gradient(70% 90% at 22% 0%, color-mix(in srgb, var(--glow-violet) 42%, transparent), transparent 72%); }")).not.toEqual([])
    // A calculation, an uncapped token, a bare stop, and a background-image.
    expect(caught('.moment-answer .x { background: linear-gradient(color-mix(in srgb, var(--glow-blue) calc(10% + 30%), transparent), transparent); }')).not.toEqual([])
    expect(caught('.moment-stage .x { background: radial-gradient(color-mix(in srgb, var(--glow-violet) var(--halo-core), transparent), transparent); }')).not.toEqual([])
    expect(caught('.moment-stage .x { background: linear-gradient(90deg, transparent, var(--glow-violet), transparent); }')).not.toEqual([])
    expect(caught('.moment-bar .moment-run { background-image: linear-gradient(color-mix(in srgb, var(--glow-cyan) 60%, transparent), transparent); }')).not.toEqual([])
    // A flat colour behind text, not a gradient (Codex's review of #29).
    expect(caught('.moment-stage .moment-light { background-color: color-mix(in srgb, var(--glow-violet) 90%, transparent); }')).not.toEqual([])
    expect(caught('.moment-answer .x { background: var(--glow-blue); }')).not.toEqual([])
    // A capped strength overridden under a moment root, past the theme's cap (Codex's review of #29).
    expect(caught('.moment-stage { --moment-glow-a: 90%; }')).not.toEqual([])
    expect(caught(":root[data-theme='light'] .moment-answer { --moment-cyan: 40%; }")).not.toEqual([])
    // A light stop kept in a custom property of a moment root, to be painted behind text through it.
    expect(caught('.moment-stage { --lit: color-mix(in srgb, var(--glow-violet) 90%, transparent); }')).not.toEqual([])
    // The capped strengths are set only by the themes' own roots, which the cap test above reads.
    expect(caught(":root[data-theme='light'] { --moment-glow-a: 18%; }")).toEqual([])
    expect(caught('.moment-stage .x { background-color: color-mix(in srgb, var(--glow-violet) var(--moment-glow-b), transparent); }')).toEqual([])
    // The badge art's cast light, in either theme, the same way.
    expect(caught(":root[data-theme='light'] .badge-art .badge-cast { background: radial-gradient(color-mix(in srgb, var(--glow-violet) 40%, transparent), transparent); }")).not.toEqual([])
    expect(caught('.badge-art .badge-cast { background: radial-gradient(var(--glow-blue), transparent); }')).not.toEqual([])
    expect(caught('.badge-art .badge-cast { background: radial-gradient(color-mix(in srgb, var(--glow-violet) var(--moment-glow-a), transparent), transparent); }')).toEqual([])
    // A part where no text sits may be at full strength; the real thing passes.
    expect(caught('.moment-stage .moment-edge::before { background: linear-gradient(90deg, transparent, var(--glow-violet) 30%, transparent); }')).toEqual([])
    expect(caught('.moment-stage .x { background: radial-gradient(color-mix(in srgb, var(--glow-violet) var(--moment-glow-a), transparent), transparent); }')).toEqual([])
  })

  it('takes the light behind text on the public pages only from the capped strengths, and stills it under reduced motion (B4, B7)', () => {
    expect(PUBLIC_TEXT_GLOW.every((token) => token in TEXT_GLOW)).toBe(true)
    const caught = (css: string) => momentGlowViolations(parseRules(css), CAPPED_TEXT_GLOW)
    expect(caught('.scan-stage .scan-glow { background: radial-gradient(color-mix(in srgb, var(--glow-violet) 60%, transparent), transparent); }')).not.toEqual([])
    expect(caught('.firm-stage .firm-glow { background: radial-gradient(var(--glow-blue), transparent); }')).not.toEqual([])
    expect(caught('.practice-stage::before { background: radial-gradient(color-mix(in srgb, var(--glow-violet) var(--stage-bloom-a), transparent), transparent); }')).not.toEqual([])
    expect(caught('.specimen-stage { --cta-glow-a: 90%; }')).not.toEqual([])
    expect(caught('.shelf-stage { --lit: var(--glow-violet); }')).not.toEqual([])
    // The parts no text sits on may be at full strength.
    expect(caught('.scan-stage .scan-fan { background: conic-gradient(from 72deg at 0% 50%, transparent, var(--glow-violet), transparent); }')).toEqual([])
    // The parts are elements of their own, hidden from assistive technology, with no text in them.
    for (const name of PUBLIC_NO_TEXT) {
      // Either written closed, or, as the beam, with nothing in it but another such part.
      const uses = markup.flatMap((file) => [...file.text.matchAll(new RegExp(`<span(?: aria-hidden)? className="${name}"(?: />|>\\s*(<span className="(?:${PUBLIC_NO_TEXT.join('|')})" />)?\\s*</span>)`, 'g'))])
      const named = markup.flatMap((file) => [...file.text.matchAll(new RegExp(`(?<![\\w-])${name}(?![\\w-])`, 'g'))])
      expect(uses.length, name).toBeGreaterThan(0)
      expect(uses.length, name).toBe(named.length)
    }
    // public.css carries its own reduced motion rule, for every root in it that moves.
    const { animated } = animationsIn(parseRules(PUBLIC_CSS))
    const moving = [...new Set(animated.map((selector) => sectionOf(selector)))].sort()
    expect(moving).toEqual(['firm-stage', 'scan-stage', 'specimen-stage'])
    const still = parseRules(PUBLIC_CSS).filter((rule) => rule.at.includes('@media (prefers-reduced-motion: reduce)') && rule.declarations.some((d) => d.property === 'animation' && d.value === 'none' && d.important))
    for (const root of moving) expect(still.some((rule) => rule.selector.includes(`.${String(root)}`)), String(root)).toBe(true)
  })

  it('never borders only one side of a box (B4)', () => {
    expect(findAll(/(?<![\w-])border-[tbrlxyse](?:-\S+)?(?![\w-])/g)).toEqual([])
    // A line between sections or rows is not a card's edge: what carries one has no background, radius or border of its own.
    const lined = findAll(/["'`][^"'`]*(?<![\w-])(?:line-(?:above|below|around)|divide-y)(?![\w-])[^"'`]*["'`]/g)
    expect(lined.length).toBeGreaterThan(10)
    expect(lined.filter((use) => /(?<![\w:-])(?:bg-\S+|rounded(?:-\S+)?|border(?:-\S+)?)(?![\w-])/.test(use))).toEqual([])
    expect(INDEX_CSS.match(/border-(?:top|bottom|left|right|block|inline)(?:-(?:start|end))?:/g)).toHaveLength(3)
  })

  it('takes colors from the theme tokens, not literals', () => {
    expect(findAll(/#[0-9a-fA-F]{3,8}\b/g)).toEqual([])
  })

  it('uses Phosphor icons only (B6)', () => {
    // Company logos are not interface icons: they are part of the simulated message, which
    // shows the impersonated company's own design, and come only from Simple Icons, only
    // in the brand folder (src/scenario/brand/logos.ts and the store that loads it).
    const BRAND = /^scenario\/brand\/[^/]+\.ts$/
    const imports = files.flatMap((file) =>
      [...file.text.matchAll(/from '([^']*icon[^']*)'/gi)].map((match) => ({ path: file.path, name: match[1] })),
    )
    const offenders = imports.filter(
      ({ path, name }) => name !== '@phosphor-icons/react' && !(name === 'simple-icons' && BRAND.test(path)),
    )
    expect(offenders).toEqual([])
    expect(imports.some(({ name }) => name === 'simple-icons'), 'the logos are found by this check').toBe(true)
  })

  it('never injects HTML', () => {
    expect(files.filter((file) => file.text.includes('dangerouslySetInnerHTML')).map((file) => file.path)).toEqual([])
    expect(files.filter((file) => /\.innerHTML\s*=/.test(file.text)).map((file) => file.path)).toEqual([])
  })

  it('never animates with a browser default curve (B7)', () => {
    for (const file of files) {
      expect(file.text, file.path).not.toMatch(/(?<![\w-])(?:ease-in-out|ease-in|ease-linear|transition-all)(?![\w-])/)
      expect(file.text, file.path).not.toMatch(/transition:\s*all\b/)
    }
  })
})
