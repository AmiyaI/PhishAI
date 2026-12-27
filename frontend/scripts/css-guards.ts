// Reads a stylesheet the way the browser will, and checks it against the
// luminous sections rule (design rules B4) and the ambient loops rule (B7).
// Used by design-rules.test.ts on src/styles/index.css, and on known ways
// round the rules, which must each be caught.
//
// The stylesheet is first lowered with lightningcss (the CSS engine Tailwind
// and Vite already use), so nested rules become the flat, fully resolved
// selectors the browser applies, colour names become hex, and durations are
// normalised. Then every rule is split into its own declarations, including a
// block's declarations when it also holds nested blocks.
import { transform } from 'lightningcss'

export type Declaration = { property: string; value: string; important: boolean }
export type FlatRule = { selector: string; at: string[]; declarations: Declaration[] }

/** The stylesheet with nesting resolved, comments dropped and values normalised. */
export function flatten(css: string): string {
  return transform({
    filename: 'guard.css',
    code: Buffer.from(css),
    errorRecovery: true,
    minify: false,
    // Old enough to need nesting lowered; new enough to keep color-mix() and the rest.
    targets: { chrome: 111 << 16 },
  }).code.toString()
}

function declarationsOf(text: string): Declaration[] {
  return text
    .split(';')
    .map((part) => part.trim())
    .filter((part) => part.includes(':'))
    .map((part) => {
      const colon = part.indexOf(':')
      const raw = part.slice(colon + 1).trim()
      const important = /!\s*important\s*$/.test(raw)
      return { property: part.slice(0, colon).trim().toLowerCase(), value: raw.replace(/!\s*important\s*$/, '').trim(), important }
    })
}

/** Every rule in a stylesheet, with its own declarations, its selector and the at-rules around it. */
export function parseRules(css: string): FlatRule[] {
  const text = flatten(css).replace(/\/\*[\s\S]*?\*\//g, (comment) => ' '.repeat(comment.length))
  const rules: FlatRule[] = []
  type Block = { head: string; own: string[]; segment: number }
  const stack: Block[] = []
  let mark = 0
  for (let index = 0; index < text.length; index++) {
    const char = text[index]
    if (char === '"' || char === "'") {
      // Skip strings, which may hold braces or semicolons.
      const end = text.indexOf(char, index + 1)
      index = end < 0 ? text.length : end
      continue
    }
    if (char === '(') {
      // Skip parentheses (a data: URI, a gradient), which may hold semicolons.
      let depth = 1
      while (depth > 0 && ++index < text.length) {
        if (text[index] === '(') depth++
        else if (text[index] === ')') depth--
      }
      continue
    }
    if (char === '{') {
      const segment = text.slice(mark, index)
      const parent = stack.at(-1)
      const semicolon = segment.lastIndexOf(';')
      if (parent) parent.own.push(semicolon < 0 ? '' : segment.slice(0, semicolon))
      stack.push({ head: (semicolon < 0 ? segment : segment.slice(semicolon + 1)).trim(), own: [], segment: index + 1 })
      mark = index + 1
    } else if (char === '}') {
      const block = stack.pop()
      if (block) {
        block.own.push(text.slice(mark, index))
        const declarations = declarationsOf(block.own.join(';'))
        if (declarations.length > 0 || !block.head.startsWith('@')) {
          rules.push({ selector: block.head.replace(/\s+/g, ' '), at: stack.map((outer) => outer.head), declarations })
        }
      }
      mark = index + 1
    }
  }
  return rules
}

/** The landing page's luminous sections, each styled only under its own root class, which one component renders once. */
export const LANDING_ROOTS = ['hero-stage', 'stakes-stage', 'benefits-stage', 'steps-stage', 'trace-stage', 'prism-stage', 'cta-stage'] as const

/**
 * The app's earned light (styles/moments.css): the round summary, and after an answer the
 * round's result panel and round bar. Everything else in the signed in app is flat and still.
 */
export const MOMENT_ROOTS = ['moment-stage', 'moment-answer', 'moment-bar'] as const

/**
 * The badge art (styles/badges.css, BadgeArt.tsx): an earned badge is glass that holds light.
 * Its light sits inside the glass; the soft cast under it is the only light outside, and it
 * takes the capped strengths, as the moments' light behind text does. It never animates itself.
 */
export const BADGE_ROOTS = ['badge-art'] as const

/** The signed in app's luminous roots: light there is earned, and behind text it takes only the capped strengths. */
export const APP_ROOTS = [...MOMENT_ROOTS, ...BADGE_ROOTS] as const

/**
 * The public pages after the home page (styles/public.css): the link checker, the index of guides,
 * a guide's opening message, the first screen of the pages for firms, and the way on to the demo.
 * Light behind text there takes only the capped strengths, as in the app.
 */
export const PUBLIC_ROOTS = ['scan-stage', 'shelf-stage', 'specimen-stage', 'firm-stage', 'practice-stage'] as const

/** Every luminous root: light, gradients and animation beyond the interface's own states live only under these. */
export const SECTION_ROOTS = [...LANDING_ROOTS, ...APP_ROOTS, ...PUBLIC_ROOTS] as const

const ROOT = new RegExp(`^(?:(?::root|html)(?:\\[[^\\]]*\\])*\\s+)?\\.(${SECTION_ROOTS.join('|')})(?![\\w-])`)

/**
 * The section a selector is confined to, or null. Every part of a selector
 * list must start at the same section root, and may only reach its own
 * descendants: a sibling combinator (~ or +) would paint the sections next to
 * it.
 */
export function sectionOf(selector: string): string | null {
  const sections = new Set(
    topLevel(selector, ',').map((part) => {
      const trimmed = part.trim()
      const match = ROOT.exec(trimmed)
      if (!match) return null
      return /[~+]/.test(trimmed.replace(/\[[^\]]*\]|\([^)]*\)/g, '')) ? null : (match[1] ?? null)
    }),
  )
  return sections.size === 1 ? ([...sections][0] ?? null) : null
}

/** Splits on a separator outside parentheses and brackets: `:is(.a, .b)` stays one part. */
export function topLevel(text: string, separator: string): string[] {
  const parts: string[] = []
  let depth = 0
  let start = 0
  for (let index = 0; index < text.length; index++) {
    const char = text[index]
    if (char === '(' || char === '[') depth++
    else if (char === ')' || char === ']') depth--
    else if (char === separator && depth === 0) {
      parts.push(text.slice(start, index))
      start = index + 1
    }
  }
  parts.push(text.slice(start))
  return parts
}

const isKeyframes = (rule: FlatRule) => rule.at.some((at) => at.startsWith('@keyframes'))
const isTheme = (rule: FlatRule) => rule.selector.startsWith('@theme') || /^:root(?:\[[^\]]*\])?(?:,\s*:root(?:\[[^\]]*\])?)*$/.test(rule.selector)

/** The colours a luminous gradient may use: the brand light stops and their per theme strengths, and the masks' black and transparent. */
export const LIGHT_TOKENS =
  /^--(?:glow-(?:violet|blue|cyan|pink|orange)|tone|pulse-core|hero-(?:from|to)|halo-[\w-]+|stage-bloom-[abc]|tone-glow|cta-glow-[ab]|moment-glow-[ab]|moment-cyan|reed-light|spacing|fish-w|intro-top)$/
/**
 * The only words a luminous gradient may hold besides the light tokens: its
 * own syntax and the masks' black and transparent. Any other word (a named
 * colour such as gold, a system colour such as Canvas) is a colour that is not
 * one of the brand's light stops.
 */
const GRADIENT_WORDS = new Set([
  'linear', 'radial', 'conic', 'repeating', 'gradient', 'color', 'mix', 'in', 'srgb', 'oklab', 'to', 'at', 'from',
  'circle', 'ellipse', 'closest', 'farthest', 'side', 'corner', 'left', 'right', 'top', 'bottom', 'center',
  'deg', 'turn', 'px', 'rem', 'em', 'vw', 'vh', 'calc', 'var', 'transparent', 'black', 'content', 'box', 'exclude',
])

/** The argument text of every gradient in a value, parentheses balanced. */
export function gradientsIn(value: string): string[] {
  return [...value.matchAll(/(?:repeating-)?(?:linear|radial|conic)-gradient\(/g)].map((match) => {
    let depth = 0
    for (let index = match.index; index < value.length; index++) {
      if (value[index] === '(') depth++
      else if (value[index] === ')' && --depth === 0) return value.slice(match.index, index + 1)
    }
    return value.slice(match.index)
  })
}

/** Gradients outside a section root, or painted with anything but the brand light stops. */
export function gradientViolations(rules: readonly FlatRule[]): string[] {
  const found: string[] = []
  for (const rule of rules) {
    for (const { property, value } of rule.declarations) {
      const gradients = gradientsIn(value)
      if (gradients.length === 0) continue
      // Keyframes belong to no section, and a gradient is never animated (design rules B7).
      if (isKeyframes(rule)) {
        found.push(`${rule.at.join(' ')} ${rule.selector} { ${property} } animates a gradient`)
        continue
      }
      // The hero heading's text gradient is design rules B5's own utility.
      if (rule.selector === '@utility hero-gradient') continue
      if (!sectionOf(rule.selector)) found.push(`${rule.selector} { ${property} } paints light outside a luminous section`)
      for (const gradient of gradients) {
        for (const [, name] of gradient.matchAll(/var\((--[\w-]+)/g)) {
          if (!LIGHT_TOKENS.test(name ?? '')) found.push(`${rule.selector} { ${property} } uses ${String(name)} in a gradient`)
        }
        const literals = (gradient.match(/#[0-9a-f]{3,8}\b/gi) ?? []).filter((hex) => !/^#0{3,4}$/i.test(hex))
        if (literals.length > 0) found.push(`${rule.selector} { ${property} } uses ${literals.join(', ')} in a gradient`)
        const words = gradient
          .replace(/var\(--[\w-]+\)/g, ' ')
          .replace(/#[0-9a-f]{3,8}\b/gi, ' ')
          .match(/[a-z][a-z]*/gi) ?? []
        const strangers = words.filter((word) => !GRADIENT_WORDS.has(word.toLowerCase()))
        if (strangers.length > 0) found.push(`${rule.selector} { ${property} } uses ${[...new Set(strangers)].join(', ')} in a gradient`)
      }
    }
  }
  return found
}

/**
 * The parts of the app's luminous roots where no text sits, so their light may be at full
 * strength (design rules B4): a round bar segment, the level bar's glint, the glass edges along a
 * panel's border, and the badge art's drawing. Everything else in those roots sits behind or
 * beside text.
 */
export const MOMENT_NO_TEXT = ['moment-segment', 'moment-level-glint', 'moment-edge', 'moment-answer-edge', 'moment-reveal-edge', 'badge-svg'] as const

/**
 * The same for the public pages: the beam that enters the checker's glass and the fan that leaves it,
 * the lit rims of the panes, and the light that passes over an address or a message once and is gone.
 * The sonar's sweep counts too, because everything written on the sonar has a flat ground of its own.
 */
export const PUBLIC_NO_TEXT = ['scan-beam', 'scan-packet', 'scan-fan', 'scan-rim', 'scan-sweep', 'shelf-rim', 'specimen-sweep', 'firm-rim', 'firm-sweep'] as const

const CAPPED_ROOTS: readonly string[] = [...APP_ROOTS, ...PUBLIC_ROOTS]
const NO_TEXT: readonly string[] = [...MOMENT_NO_TEXT, ...PUBLIC_NO_TEXT]

/**
 * Light behind text in the luminous roots of the app (the moments and the badge art) and of the public pages that does not take its strength from a capped token:
 * a brand light stop in a background gradient must be `color-mix(in srgb, var(--glow-…) var(--capped), transparent)`
 * with a token from `capped` (whose per theme values the caller holds to B4's caps). A literal
 * percentage, a calculation, an uncapped token or a bare full strength stop is caught, in either
 * theme's rules, except on a part where no text sits (MOMENT_NO_TEXT, PUBLIC_NO_TEXT).
 */
export function momentGlowViolations(rules: readonly FlatRule[], capped: readonly string[]): string[] {
  const found: string[] = []
  const strength = new RegExp(`^color-mix\\(in srgb, var\\(--glow-[a-z]+\\) var\\((${capped.map((token) => token.replace(/[-]/g, '\\-')).join('|')})\\), transparent\\)$`)
  // A capped strength is set by the themes' own roots alone, where the cap test reads it: set anywhere else, it would escape the cap.
  for (const rule of rules) {
    if (isThemeRoot(rule)) continue
    for (const { property } of rule.declarations) {
      if (capped.includes(property)) found.push(`${rule.selector} { ${property} } sets a capped strength outside a theme's root`)
    }
  }
  for (const rule of rules) {
    if (isKeyframes(rule)) continue
    const section = sectionOf(rule.selector)
    if (!section || !CAPPED_ROOTS.includes(section)) continue
    const target = topLevel(rule.selector, ',').map((part) => part.trim().split(/\s+/).at(-1) ?? '')
    if (target.every((part) => NO_TEXT.some((name) => new RegExp(`\\.${name}(?![\\w-])`).test(part)))) continue
    for (const { property, value } of rule.declarations) {
      // Every way of painting a colour behind the part (a gradient or a flat colour), and a light kept in a custom property to be painted through it.
      if (!/^background(?:-image|-color)?$/.test(property) && !property.startsWith('--')) continue
      // Every colour-mix of a light stop, and every bare light stop left once those are taken out.
      const mixes = [...value.matchAll(/color-mix\((?:[^()]|\([^()]*\))*\)/g)].map((match) => match[0])
      for (const mix of mixes) {
        if (mix.includes('var(--glow-') && !strength.test(mix.replace(/\s+/g, ' '))) found.push(`${rule.selector} { ${property} } puts ${mix} behind text: take the strength from a capped token`)
      }
      const bare = mixes.reduce((rest, mix) => rest.replace(mix, ' '), value)
      if (bare.includes('var(--glow-')) found.push(`${rule.selector} { ${property} } puts a light stop at full strength behind text`)
    }
  }
  return found
}

export type Theme = 'dark' | 'light'

/**
 * The themes a rule sets at the root, with each one's specificity, or null when the rule is not
 * purely a theme's root (every part of its selector list `:root`, or `:root` in one theme, outside
 * any at-rule). The one reading of a theme root: `themeTokens` reads exactly these rules and the
 * colour-cap guard exempts exactly these (momentGlowViolations), so nothing can be exempted that
 * the cap test does not read. `:root` alone sets both themes, at a lower specificity than a
 * theme's own selector, as in the browser.
 */
export function themeRootOf(rule: Pick<FlatRule, 'selector' | 'at'>): { theme: Theme; specificity: number }[] | null {
  if (rule.at.length > 0) return null
  const themes: { theme: Theme; specificity: number }[] = []
  for (const part of topLevel(rule.selector, ',')) {
    const match = /^:root(?:\[data-theme=(["'])(dark|light)\1\])?$/.exec(part.trim())
    if (!match) return null
    const theme = match[2] as Theme | undefined
    if (theme) themes.push({ theme, specificity: 2 })
    else themes.push({ theme: 'dark', specificity: 1 }, { theme: 'light', specificity: 1 })
  }
  return themes.length > 0 ? themes : null
}

function isThemeRoot(rule: FlatRule): boolean {
  return themeRootOf(rule) !== null
}

const OFF_LIMITS = /^(?:color|border(?:-[\w-]+)?|outline(?:-color)?|caret-color|text-decoration(?:-color)?|fill|accent-color|column-rule(?:-color)?)$/

/** The light colours used outside a luminous section, or for text, borders, outlines or fills. */
export function lightColourViolations(rules: readonly FlatRule[]): string[] {
  const found: string[] = []
  for (const rule of rules) {
    if (isTheme(rule)) continue
    for (const { property, value } of rule.declarations) {
      if (!/var\(--(?:glow-|tone\b)/.test(value)) continue
      if (isKeyframes(rule)) found.push(`${rule.at.join(' ')} ${rule.selector} { ${property} } animates a light colour`)
      else if (!sectionOf(rule.selector)) found.push(`${rule.selector} { ${property} } uses a light colour outside a luminous section`)
      else if (OFF_LIMITS.test(property)) found.push(`${rule.selector} { ${property} } uses a light colour on ${property}`)
    }
  }
  return found
}

/** Animation in the interface itself, outside the luminous sections: states that arrive once, never loops but the loading skeleton. */
export const UI_ANIMATIONS = new Set(['.faq-item[open] .faq-answer', '.bar-fill', '.skeleton', '.enter'])

/** The root's still state (paused or reduced motion), as a prefix of a selector. */
const STILL_SCOPE = /^:root\[data-motion=["']?still["']?\]\s+/

function milliseconds(token: string): number | null {
  const match = /^(-?[\d.]+)(ms|s)$/.exec(token)
  if (!match) return null
  return Number(match[1]) * (match[2] === 's' ? 1000 : 1)
}

export type Loop = { selector: string; section: string | null; cycle: number }

type Animation = { duration: number; infinite: boolean; alternate: boolean }

const DIRECTIONS = new Set(['normal', 'reverse', 'alternate', 'alternate-reverse'])

/**
 * Every animation a rule declares, one per entry of its shorthand list or of
 * its longhand lists (cycled as the browser cycles them), each with its own
 * duration, iteration count and direction.
 */
export function animationsOf(declarations: readonly Declaration[]): Animation[] {
  const list = (property: string) => {
    const declaration = [...declarations].reverse().find((d) => d.property === property)
    return declaration ? topLevel(declaration.value, ',').map((item) => item.trim()) : []
  }
  const shorthand = list('animation').filter((item) => item !== 'none')
  const fromShorthand = shorthand.map((item): Animation => {
    const words = item.split(/\s+/)
    const times = words.map(milliseconds).filter((value): value is number => value !== null)
    return { duration: times[0] ?? 0, infinite: words.includes('infinite'), alternate: words.some((word) => word.startsWith('alternate')) }
  })
  const names = list('animation-name').filter((name) => name !== 'none')
  const durations = list('animation-duration').map((value) => milliseconds(value) ?? 0)
  const counts = list('animation-iteration-count')
  const directions = list('animation-direction').filter((value) => DIRECTIONS.has(value))
  const count = Math.max(fromShorthand.length, names.length, durations.length > 0 || counts.length > 0 ? 1 : 0)
  return Array.from({ length: count }, (_, index) => {
    const base = fromShorthand[index % Math.max(fromShorthand.length, 1)] ?? { duration: 0, infinite: false, alternate: false }
    const pick = <T,>(values: readonly T[]) => (values.length > 0 ? values[index % values.length] : undefined)
    const duration = pick(durations)
    const iteration = pick(counts)
    const direction = pick(directions)
    return {
      duration: duration ?? base.duration,
      infinite: iteration !== undefined ? iteration === 'infinite' : base.infinite,
      alternate: direction !== undefined ? direction.startsWith('alternate') : base.alternate,
    }
  })
}

/**
 * Every rule that declares an animation, and every infinite one with the
 * length of its full cycle (there and back for an alternating one). Only the
 * declarations that disable animation are left out (animation: none, and the
 * play state the motion rules hold), whatever their selector.
 */
export function animationsIn(rules: readonly FlatRule[]): { animated: string[]; loops: Loop[] } {
  const animated: string[] = []
  const loops: Loop[] = []
  for (const rule of rules) {
    if (isKeyframes(rule)) continue
    const animations = animationsOf(rule.declarations)
    if (animations.length === 0) continue
    animated.push(rule.selector)
    for (const animation of animations) {
      if (!animation.infinite) continue
      loops.push({ selector: rule.selector, section: sectionOf(rule.selector), cycle: animation.duration * (animation.alternate ? 2 : 1) })
    }
  }
  return { animated, loops }
}

/** Keyframes that animate anything but transform and opacity, the properties the compositor can run (design rules B7). */
export function keyframeViolations(rules: readonly FlatRule[]): string[] {
  const allowed = /^(?:transform|translate|rotate|scale|opacity|animation-timing-function)$/
  return rules
    .filter(isKeyframes)
    .flatMap((rule) => rule.declarations.filter((d) => !allowed.test(d.property)).map((d) => `${rule.at.join(' ')} ${rule.selector} animates ${d.property}`))
}

/** Animations outside the luminous sections and the interface's own states, and loops that are fast or outside a section. */
export function animationViolations(rules: readonly FlatRule[]): string[] {
  const { animated, loops } = animationsIn(rules)
  const found: string[] = []
  for (const selector of animated) {
    // The still state may swap an interface state's animation for a gentler one; it is the same element.
    const target = selector.replace(STILL_SCOPE, '')
    if (!sectionOf(selector) && !UI_ANIMATIONS.has(target)) found.push(`${selector} animates outside a luminous section`)
  }
  for (const loop of loops) {
    if (loop.selector === '.skeleton') continue
    if (!loop.section) found.push(`${loop.selector} loops outside a luminous section`)
    else if (loop.cycle < 4000) found.push(`${loop.selector} loops every ${String(loop.cycle)}ms, under 4 seconds`)
  }
  return found
}

/**
 * The motion state rules every section's animations obey (src/motion): a
 * paused section holds all of them, a still one removes all of them, and
 * neither can be overridden.
 */
export function motionRulesPresent(rules: readonly FlatRule[]): { paused: boolean; still: boolean } {
  const covers = (rule: FlatRule, state: string): boolean =>
    topLevel(rule.selector, ',').some((part) => new RegExp(`\\[data-motion=["']?${state}["']?\\]\\s+\\*$`).test(part.trim()))
  return {
    paused: rules.some((rule) => covers(rule, 'paused') && rule.declarations.some((d) => d.property === 'animation-play-state' && d.value === 'paused' && d.important)),
    still: rules.some((rule) => covers(rule, 'still') && rule.declarations.some((d) => d.property === 'animation' && d.value === 'none' && d.important)),
  }
}

/** A custom property's value in each theme's root rule. */
export function themeTokens(rules: readonly FlatRule[]): { dark: Map<string, string>; light: Map<string, string> } {
  // Each theme's value of each custom property, as the cascade picks it among the theme roots
  // (themeRootOf): an important declaration over a normal one, then the higher specificity, then
  // the later declaration.
  const read = (wanted: Theme) => {
    const won = new Map<string, { value: string; important: boolean; specificity: number }>()
    for (const rule of rules) {
      const specificity = Math.max(0, ...(themeRootOf(rule) ?? []).filter((part) => part.theme === wanted).map((part) => part.specificity))
      if (specificity === 0) continue
      for (const { property, value, important } of rule.declarations) {
        if (!property.startsWith('--')) continue
        const before = won.get(property)
        const wins = !before || (important !== before.important ? important : specificity >= before.specificity)
        if (wins) won.set(property, { value, important, specificity })
      }
    }
    return new Map([...won].map(([property, { value }]) => [property, value]))
  }
  return { dark: read('dark'), light: read('light') }
}

/** The properties that paint the badge art (its SVG and its flat parts), and the custom properties that carry colours to them. */
const BADGE_PAINTS = /^(?:stop-color|fill|stroke|color|flood-color|lighting-color|background-color|border(?:-[\w-]+)?-color|outline-color|--[\w-]+)$/

/** The only words a badge paint may hold once its tokens are taken out: colour-mix syntax, units, the keywords that are no colour of their own, and the highlight's white and the shade's black. */
const BADGE_PAINT_WORDS = new Set(['color', 'mix', 'in', 'srgb', 'oklab', 'transparent', 'currentcolor', 'none', 'calc', 'px', 'rem', 'em', 'ms', 's', 'deg', 'turn', 'white', 'black'])

/**
 * The badge art (BADGE_ROOTS) painted with anything but the tokens, or with its own caps.
 *
 * Its SVG takes colours through `stop-color`, `fill` and `stroke`, which the gradient checks
 * never read. Every paint there, and every custom property that may carry one, holds only
 * tokens (`var(--…)`), mixes of them, `transparent`, `currentColor`, and the white of a specular
 * highlight or the black of shade (by name or as #fff and #000; the reader writes transparent as #0000). A capped strength (`capped`, held to B4's caps on the themes' own roots) is never set
 * under the badge root, in either theme, where it would escape the cap.
 */
export function badgePaintViolations(rules: readonly FlatRule[], capped: readonly string[]): string[] {
  const found: string[] = []
  for (const rule of rules) {
    if (isKeyframes(rule)) continue
    const section = sectionOf(rule.selector)
    if (!section || !(BADGE_ROOTS as readonly string[]).includes(section)) continue
    for (const { property, value } of rule.declarations) {
      if (capped.includes(property)) {
        found.push(`${rule.selector} { ${property} } sets a capped strength for the badge alone`)
        continue
      }
      if (!BADGE_PAINTS.test(property)) continue
      // A token is taken out, and its fallback, if any, is left to be read as a paint of its own:
      // colour functions are found first, while their parentheses are there, then the words.
      const unwrapped = value.replace(/var\(\s*--[\w-]+\s*,?/g, ' ')
      const functions = unwrapped.match(/\b(?:rgba?|hsla?|hwb|lab|lch|oklab|oklch|color)\(/gi) ?? []
      const bare = unwrapped.replace(/[()]/g, ' ')
      const literals = (bare.match(/#[0-9a-f]{3,8}\b/gi) ?? []).filter((hex) => !/^#(?:f{3}|f{6}|0{3,4}|0{6}|0{8})$/i.test(hex))
      const words = (bare.replace(/#[0-9a-f]{3,8}\b/gi, ' ').match(/[a-z]+/gi) ?? []).filter((word) => !BADGE_PAINT_WORDS.has(word.toLowerCase()))
      const strangers = [...literals, ...functions, ...new Set(words)]
      if (strangers.length > 0) found.push(`${rule.selector} { ${property} } paints the badge with ${strangers.join(', ')}: take it from a token`)
    }
  }
  return found
}
