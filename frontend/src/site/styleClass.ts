import type { CSSProperties } from 'react'

/*
 * A per element style that the Content-Security-Policy allows and that server and browser render
 * identically.
 *
 * `style-src 'self'` blocks a style attribute parsed from HTML, so the prerendered pages cannot carry
 * one, and React does not repair an attribute that differs on hydration. So a component that needs a
 * per element value (a stagger delay, an index, a brand colour) asks for a class instead:
 * styleClass(style) names the declarations `s-<hash>`, the same name on the server and in the
 * browser, because the name is a function of the declarations alone.
 *
 * The build collects what the server asked for and writes it as one stylesheet (a file, which the
 * policy allows) that every prerendered page links (scripts/prerender.ts). The browser inserts the
 * rule for the styles it renders through the stylesheet object model, which the policy allows as
 * well (it governs markup and style elements, not rules added by the page's own script).
 */

const names = new Map<string, string>()
/** Every style asked for, by class name: the prerender writes out what the build's render asked for. */
export const knownStyles = new Map<string, string>()

let sheet: CSSStyleSheet | null | undefined

function kebab(property: string): string {
  return property.replace(/[A-Z]/g, (letter) => `-${letter.toLowerCase()}`)
}

/** The declarations of a style, in the order given: a custom property keeps its name and takes its value as written. */
export function declarationsOf(style: CSSProperties): string {
  const parts: string[] = []
  for (const [property, value] of Object.entries(style)) {
    if (value === undefined || value === null || value === false) continue
    const text = typeof value === 'number' && !property.startsWith('--') && value !== 0 ? `${String(value)}px` : String(value)
    parts.push(`${property.startsWith('--') ? property : kebab(property)}:${text}`)
  }
  return parts.join(';')
}

/** 32 bit FNV-1a, as eight hex digits: the same on every machine, with nothing to load. */
function hash(text: string): string {
  let value = 0x811c9dc5
  for (let index = 0; index < text.length; index++) {
    value ^= text.charCodeAt(index)
    value = Math.imul(value, 0x01000193)
  }
  return (value >>> 0).toString(16).padStart(8, '0')
}

/** The rule as the stylesheet holds it: doubled, so it wins over a single class rule as an inline style would. */
export function ruleOf(name: string, declarations: string): string {
  return `.${name}.${name}{${declarations}}`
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
    sheet?.insertRule(ruleOf(name, declarations), sheet.cssRules.length)
  } catch {
    // A rule the browser cannot parse does nothing, as an invalid inline style would.
  }
}

/** The class that gives an element this style. Safe to call on every render. */
export function styleClass(style: CSSProperties): string {
  const declarations = declarationsOf(style)
  const known = names.get(declarations)
  if (known) return known
  const name = `s-${hash(declarations)}`
  names.set(declarations, name)
  knownStyles.set(name, declarations)
  if (typeof document !== 'undefined') insert(name, declarations)
  return name
}
