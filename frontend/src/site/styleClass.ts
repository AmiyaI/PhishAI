import type { CSSProperties } from 'react'

/*
 * A per element style that the Content-Security-Policy allows and that server and browser render
 * identically.
 *
 * `style-src 'self'` blocks a style attribute parsed from HTML, so the prerendered public pages
 * cannot carry one. So a
 * component of a public page that needs a per element value (a stagger delay, an index, a brand
 * colour) asks for a class instead: styleClass(style) names the declarations `s-<hash>`, the same
 * name on the server and in the browser, because the name is a function of the declarations alone.
 * (Components of the signed in app, which is never prerendered, still use style props.)
 *
 * The build collects what the server asked for and writes it as one stylesheet (a file, which the
 * policy allows) that every prerendered page links (scripts/prerender.ts). The browser adds the rule
 * for the styles it renders through the stylesheet object model; the policy governs markup and style
 * elements, not rules a page's script adds, which e2e/brand-style.spec.ts and e2e/csp.spec.ts check
 * in Chromium, Firefox and WebKit. A rule that cannot be added is reported, never swallowed.
 *
 * Safe by construction: only the properties and value shapes below are accepted, so a value cannot
 * carry a second declaration, a URL or anything else (see `declarationsOf`).
 */

const names = new Map<string, string>()
/** Every style asked for, by class name: the prerender writes out what the build's render asked for. */
export const knownStyles = new Map<string, string>()
/** The declarations behind each class name, to tell a collision from a repeat. */
const byName = new Map<string, string>()

let sheet: CSSStyleSheet | null | undefined
/** The build's render and the tests refuse a bad style (a failure there is found at once); a visitor's browser degrades instead. */
let strict = typeof document === 'undefined'

const TIME = /^\d+(?:\.\d+)?(?:ms|s)$/
const NUMBER = /^-?\d+(?:\.\d+)?$/
const HEX = /^#(?:[0-9a-fA-F]{3,4}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$/
const RATIO = /^\d+(?:\.\d+)?(?: \/ \d+(?:\.\d+)?)?$/
const CUSTOM_PROPERTY = /^--[a-z][a-z0-9-]*$/

/** The properties a style may set, each with the one shape of value it accepts. */
// A Map, so a name such as `constructor` or `__proto__` is never found on the prototype chain of an object.
const PROPERTIES: ReadonlyMap<string, (value: string) => boolean> = new Map([
  ['transition-delay', (value: string) => TIME.test(value)],
  ['aspect-ratio', (value: string) => RATIO.test(value)],
])

/** A custom property carries a colour, a number, a time or `transparent`: what the brand and the stagger need. */
function validCustomValue(value: string): boolean {
  return HEX.test(value) || NUMBER.test(value) || TIME.test(value) || value === 'transparent'
}

function kebab(property: string): string {
  return property.replace(/[A-Z]/g, (letter) => `-${letter.toLowerCase()}`)
}

/**
 * The declarations of a style in one canonical form: properties sorted by name, each value checked
 * against its property's shape. Anything else throws, so no caller can inject a declaration.
 */
export function declarationsOf(style: CSSProperties): string {
  const entries: [string, string][] = []
  for (const [raw, value] of Object.entries(style)) {
    if (value === undefined || value === null || value === false) continue
    if (typeof value !== 'string' && typeof value !== 'number') throw new Error(`styleClass: ${raw} is not text or a number.`)
    const property = raw.startsWith('--') ? raw : kebab(raw)
    const text = String(value).trim()
    const valid = CUSTOM_PROPERTY.test(property) ? validCustomValue(text) : (PROPERTIES.get(property)?.(text) ?? false)
    if (!valid) throw new Error(`styleClass: ${property} cannot be set to ${JSON.stringify(text)}; only the properties and value shapes in styleClass.ts are accepted.`)
    entries.push([property, text])
  }
  return entries
    .sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0))
    .map(([property, text]) => `${property}:${text}`)
    .join(';')
}

/** cyrb53: a 53 bit hash of the text, as fourteen hex digits. Not secret, only wide enough that names do not collide. */
function hash(text: string): string {
  let h1 = 0xdeadbeef
  let h2 = 0x41c6ce57
  for (let index = 0; index < text.length; index++) {
    const code = text.charCodeAt(index)
    h1 = Math.imul(h1 ^ code, 2654435761)
    h2 = Math.imul(h2 ^ code, 1597334677)
  }
  h1 = Math.imul(h1 ^ (h1 >>> 16), 2246822507) ^ Math.imul(h2 ^ (h2 >>> 13), 3266489909)
  h2 = Math.imul(h2 ^ (h2 >>> 16), 2246822507) ^ Math.imul(h1 ^ (h1 >>> 13), 3266489909)
  return (4294967296 * (2097151 & h2) + (h1 >>> 0)).toString(16).padStart(14, '0')
}

/** The rule as the stylesheet holds it: doubled, so it wins over a single class rule as an inline style would. */
export function ruleOf(name: string, declarations: string): string {
  return `.${name}.${name}{${declarations}}`
}

/** Tests have no stylesheet files: src/test/setup.ts gives them one (a style element, which the production page's policy would block). */
export function installStyleSheetForTests(target: CSSStyleSheet | null): void {
  sheet = target
  strict = true
}

/** A test of the browser's degraded mode switches strictness off, and back. */
export function setStrictForTests(next: boolean): void {
  strict = next
}

function insert(name: string, declarations: string): void {
  if (sheet === undefined) {
    try {
      sheet = new CSSStyleSheet()
      document.adoptedStyleSheets = [...document.adoptedStyleSheets, sheet]
    } catch {
      // No constructable stylesheets: the rules go into the page's own first stylesheet.
      sheet = Array.from(document.styleSheets).find((candidate) => candidate.href?.startsWith(window.location.origin)) ?? null
    }
  }
  try {
    if (!sheet) throw new Error('there is no stylesheet to add it to')
    sheet.insertRule(ruleOf(name, declarations), sheet.cssRules.length)
  } catch (error) {
    // Reported, not swallowed: an element left unstyled by a rule that could not be added must be found.
    console.error(`styleClass: could not add the rule for ${name} (${declarations}):`, error)
  }
}

/**
 * The class that gives an element this style. Safe to call on every render. A style that is refused (a value that
 * is not an accepted shape, a name that collides) throws in the build and in tests; in a visitor's browser it is
 * reported and the element simply has no such style, so a bad value cannot take a page down.
 */
export function styleClass(style: CSSProperties): string {
  try {
    return classFor(style)
  } catch (error) {
    if (strict) throw error
    console.error(error)
    return ''
  }
}

function classFor(style: CSSProperties): string {
  const declarations = declarationsOf(style)
  const known = names.get(declarations)
  if (known) return known
  const name = `s-${hash(declarations)}`
  const clash = byName.get(name)
  if (clash !== undefined && clash !== declarations) throw new Error(`styleClass: ${name} names both "${clash}" and "${declarations}"; use a longer hash.`)
  byName.set(name, declarations)
  names.set(declarations, name)
  knownStyles.set(name, declarations)
  if (typeof document !== 'undefined') insert(name, declarations)
  return name
}
