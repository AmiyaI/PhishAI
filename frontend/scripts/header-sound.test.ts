// The header's sound control is in the bar from one width and in the menu under it (src/styles/focus.css):
// the two conditions must be exact complements, so at no width are both hidden (a gap) or both shown (an overlap).
// An earlier draft used Tailwind's min and max variants, whose edges are both inclusive in some versions and left 359 px with neither.
import { readFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'

const css = readFileSync(new URL('../src/styles/focus.css', import.meta.url), 'utf8')

/** The media condition each rule is hidden under: `(width < X)` or `(width >= X)`. */
function hiddenUnder(selector: string): { op: '<' | '>='; rem: number }[] {
  const found: { op: '<' | '>='; rem: number }[] = []
  for (const [, condition = '', body = ''] of css.matchAll(/@media\s*\(([^)]*)\)\s*\{([\s\S]*?\n\})\s*(?=\n|$)/g)) {
    if (!body.includes(selector) || !/display:\s*none/.test(body)) continue
    const parsed = /^width\s*(<|>=)\s*([\d.]+)rem$/.exec(condition.trim())
    if (!parsed) throw new Error(`${selector} is hidden under a condition this guard does not read: (${condition})`)
    found.push({ op: parsed[1] as '<' | '>=', rem: Number(parsed[2]) })
  }
  return found
}

/** Rules for the selector, outside every media block, that hide it. */
function unconditionalHides(source: string, selector: string): string[] {
  const outside = source.replace(/@media[^{]*\{[\s\S]*?\n\}/g, '')
  return [...outside.matchAll(/([^{}]+)\{([^}]*)\}/g)].filter(([, selectors = '', body = '']) => selectors.includes(selector) && /display:\s*none/.test(body)).map(([rule = '']) => rule)
}

describe('the header sound control’s two places', () => {
  const bar = hiddenUnder('.focus-header-sound-bar')
  const menu = hiddenUnder('.focus-header-sound-menu')

  it('each is hidden under exactly one range condition', () => {
    expect(bar).toHaveLength(1)
    expect(menu).toHaveLength(1)
  })

  it('are complements: the bar is hidden under a width, the menu one from that same width', () => {
    expect(bar[0]?.op).toBe('<')
    expect(menu[0]?.op).toBe('>=')
    expect(bar[0]?.rem).toBe(menu[0]?.rem)
  })

  it('shows exactly one of them at every width from 280 to 1200 px, in half pixel steps', () => {
    const [hideBar, hideMenu] = [bar[0], menu[0]]
    if (!hideBar || !hideMenu) throw new Error('missing rule')
    const hidden = (rule: { op: '<' | '>='; rem: number }, width: number) => (rule.op === '<' ? width < rule.rem * 16 : width >= rule.rem * 16)
    for (let width = 280; width <= 1200; width += 0.5) {
      const shown = [!hidden(hideBar, width), !hidden(hideMenu, width)].filter(Boolean).length
      expect(shown, `${String(width)} px`).toBe(1)
    }
  })

  it('never hides either one unconditionally: no display none outside a media condition', () => {
    expect(unconditionalHides(css, '.focus-header-sound-bar')).toEqual([])
    expect(unconditionalHides(css, '.focus-header-sound-menu')).toEqual([])
  })

  it('sees an unconditional hide when there is one', () => {
    expect(unconditionalHides('.focus-header-sound-bar {\n  display: none;\n}\n', '.focus-header-sound-bar')).toHaveLength(1)
    expect(unconditionalHides('.a { display: none; }\n@media (width < 1rem) {\n  .focus-header-sound-bar {\n    display: none;\n  }\n}\n', '.focus-header-sound-bar')).toEqual([])
  })
})
