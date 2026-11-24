// Guards the concrete values in docs/design-rules.md across the source, so a
// stray utility class cannot drift from the design system unnoticed.
import { readFileSync, readdirSync, statSync } from 'node:fs'
import { join, relative } from 'node:path'
import { describe, expect, it } from 'vitest'
import { PULSE_CYCLE_MS, PULSE_POINT_MS } from '../src/features/landing/conduits.ts'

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

/** One CSS rule's declarations, with the selector (and enclosing at-rules) it sits under. */
type CssRule = { selector: string; at: string[]; body: string }

/** Splits a stylesheet into its innermost rules. Comments are dropped first. */
function cssRules(css: string): CssRule[] {
  const text = css.replace(/\/\*[\s\S]*?\*\//g, (comment) => ' '.repeat(comment.length))
  const rules: CssRule[] = []
  const stack: { head: string; start: number; nested: boolean }[] = []
  let mark = 0
  for (let index = 0; index < text.length; index++) {
    const char = text[index]
    if (char === '{') {
      const parent = stack.at(-1)
      if (parent) parent.nested = true
      stack.push({ head: text.slice(mark, index).split(';').at(-1)?.trim() ?? '', start: index + 1, nested: false })
      mark = index + 1
    } else if (char === '}') {
      const block = stack.pop()
      if (block && !block.nested) {
        rules.push({ selector: block.head, at: stack.map((outer) => outer.head), body: text.slice(block.start, index) })
      }
      mark = index + 1
    } else if (char === ';' && stack.at(-1)?.nested) {
      mark = index + 1
    }
  }
  return rules
}

/**
 * The luminous moments (design rules B4): the hero stage, the tagline prism and the
 * final call to action. Only rules whose selectors all belong to one of these may
 * draw background light; the hero heading's text gradient is the B5 utility.
 */
const MOMENTS = ['hero', 'prism', 'cta'] as const
const LUMINOUS = new RegExp(`^(?:\\.(?:${MOMENTS.join('|')})-[\\w-]+|hero-gradient)`)

function momentOf(selector: string): string | null {
  // Every selector in a list, ignoring a theme or state prefix such as :root[data-theme='light'].
  const parts = selector.split(',').map((part) => part.trim().replace(/^:root(?:\[[^\]]*\])?\s+/, '').replace(/^@utility\s+/, ''))
  const moments = new Set(parts.map((part) => (LUMINOUS.test(part) ? (/^\.?(\w+)/.exec(part)?.[1] ?? null) : null)))
  return moments.size === 1 ? ([...moments][0] ?? null) : null
}

/** The colours a luminous gradient may use: the brand light stops and their per theme strengths. */
const LIGHT_TOKENS = /^--(?:glow-(?:violet|blue|cyan|pink)|pulse-core|hero-(?:from|to)|halo-[\w-]+|flash-core|stage-bloom-[abc]|cta-glow-[ab]|reed-light|spacing|fish-w)$/

/** The argument text of every gradient in a declaration block, parentheses balanced. */
function gradientsIn(body: string): string[] {
  return [...body.matchAll(/(?:repeating-)?(?:linear|radial|conic)-gradient\(/g)].map((match) => {
    let depth = 0
    for (let index = match.index; index < body.length; index++) {
      if (body[index] === '(') depth++
      else if (body[index] === ')' && --depth === 0) return body.slice(match.index, index + 1)
    }
    return body.slice(match.index)
  })
}

const CSS_FILES = files.filter((file) => file.path.endsWith('.css'))
const RULES = CSS_FILES.flatMap((file) => cssRules(file.text).map((rule) => ({ ...rule, path: file.path })))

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

  it('keeps surfaces flat: light lives only in the luminous moments (B4)', () => {
    // No gradient utilities in markup, and no gradient anywhere but the stylesheet.
    expect(findAll(/(?<![\w-])(?:bg-(?:gradient|linear|radial|conic)\S*|from-\S+|via-\S+|to-\S+)/g)).toEqual([])
    for (const file of files.filter((candidate) => !candidate.path.endsWith('.css'))) {
      expect(file.text.match(/(?:linear|radial|conic)-gradient\(/g) ?? [], `${file.path} gradients`).toEqual([])
    }
    const lit = RULES.filter((rule) => /(?:linear|radial|conic)-gradient\(/.test(rule.body))
    expect(lit.length, 'the luminous rules are found').toBeGreaterThan(5)
    for (const rule of lit) {
      expect(rule.path, rule.selector).toBe('styles/index.css')
      // Every gradient belongs to one luminous moment...
      expect(momentOf(rule.selector), `${rule.selector} is not a luminous moment`).not.toBeNull()
      // ...and is painted only with the brand light stops: no literal colours, only the light tokens.
      for (const gradient of gradientsIn(rule.body)) {
        expect(gradient, rule.selector).not.toMatch(/#[0-9a-f]{3,8}\b|\b(?:rgba?|hsla?|oklch|oklab|lab|lch|hwb)\(/i)
        for (const [, name] of gradient.matchAll(/var\((--[\w-]+)/g)) expect(name, rule.selector).toMatch(LIGHT_TOKENS)
        const words = gradient.match(/(?<![\w-])(?:white|black|red|blue|purple|pink|cyan|violet|magenta|orange)(?![\w-])/g) ?? []
        // Masks are drawn in black and transparent; no other named colour.
        expect(words.filter((word) => word !== 'black'), rule.selector).toEqual([])
      }
    }
    // At most three moments on the page.
    const moments = new Set(lit.map((rule) => momentOf(rule.selector)))
    expect([...moments].sort()).toEqual(['cta', 'hero', 'prism'])
  })

  it('never uses the light colours for text, icons, control borders or focus rings (B4)', () => {
    expect(findAll(/(?<![\w-])(?:text|border|outline|ring|fill|stroke|decoration|caret|accent)-glow-\w+/g)).toEqual([])
    // The theme maps the tokens to utilities; everything else that paints with them is a luminous moment.
    for (const rule of RULES.filter((candidate) => candidate.body.includes('var(--glow-') && !candidate.selector.startsWith('@theme'))) {
      expect(momentOf(rule.selector), `${rule.selector} uses a light colour outside a luminous moment`).not.toBeNull()
      expect(rule.body, rule.selector).not.toMatch(/(?:^|;)\s*(?:color|border(?:-color)?|outline(?:-color)?|fill|stroke|caret-color|text-decoration-color)\s*:[^;]*var\(--glow-/)
    }
  })

  it('keeps Display 1 for the hero heading (B1)', () => {
    const uses = markup.filter((file) => /(?<![\w-])display-1(?![\w-])/.test(file.text)).map((file) => file.path)
    expect(uses).toEqual(['features/landing/HeroStage.tsx'])
  })

  it('only loops inside a luminous moment, slowly, pausably and never under reduced motion (B7)', () => {
    const css = CSS_FILES.find((file) => file.path === 'styles/index.css')?.text ?? ''
    const paused = RULES.find((rule) => rule.selector.includes("[data-ambient='paused']") && rule.body.includes('animation-play-state: paused'))
    const still = RULES.filter((rule) => rule.at.some((at) => at.includes('prefers-reduced-motion')) && /animation:\s*none/.test(rule.body))
    const loops = RULES.filter((rule) => /animation:[^;]*\binfinite\b/.test(rule.body))
    expect(loops.length).toBeGreaterThan(3)
    for (const rule of loops) {
      // The loading skeleton is a state, not decoration, and stops under reduced motion on its own.
      if (rule.selector === '.skeleton') continue
      const name = rule.selector.replace(/^\./, '')
      expect(momentOf(rule.selector), `${rule.selector} loops outside a luminous moment`).not.toBeNull()
      const declaration = /animation:\s*[\w-]+\s+(\d+)ms[^;]*;/.exec(rule.body)
      const alternate = /\balternate\b/.test(declaration?.[0] ?? '')
      // 4 seconds or longer per cycle (an alternating loop's cycle is there and back).
      expect(Number(declaration?.[1]) * (alternate ? 2 : 1), rule.selector).toBeGreaterThanOrEqual(4000)
      expect(paused?.selector, `${rule.selector} is not stopped by the pause control`).toContain(`.${name}`)
      expect(still.some((stop) => stop.selector.split(',').some((part) => part.trim() === `.${name}`)), `${rule.selector} runs under reduced motion`).toBe(true)
      if (rule.body.includes('var(--ease-sine)')) continue
      // A loop that is not a sine wave is the pulse sequence, on the base curve.
      expect(rule.body, rule.selector).toContain('var(--ease-base)')
    }
    // The sine curve is for ambient loops only.
    expect(RULES.filter((rule) => rule.body.includes('var(--ease-sine)')).every((rule) => /\binfinite\b/.test(rule.body))).toBe(true)
    // The pulse keyframes match the timing the hero schedules them with (conduits.ts).
    expect(css).toContain(`animation: hero-pulse ${String(PULSE_CYCLE_MS)}ms`)
    const point = String((PULSE_POINT_MS / PULSE_CYCLE_MS) * 100)
    expect(css).toMatch(new RegExp(`@keyframes hero-pulse \\{[^@]*\\b${point}%,\\s*100% \\{\\s*opacity: 0;`))
  })

  it('never borders only one side of a box (B4)', () => {
    expect(findAll(/(?<![\w-])border-[tbrlxyse](?:-\S+)?(?![\w-])/g)).toEqual([])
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
