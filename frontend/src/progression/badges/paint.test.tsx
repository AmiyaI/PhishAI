// What every badge actually draws, checked on the rendered markup. The static guard
// (scripts/svg-paint-guard.ts) is a lint of the source's forms; this is the proof for the art
// the site ships, whatever form its source takes: every paint attribute and every inline style
// paint of every badge, in every state, size, tier and variant, is a reference or a colourless
// keyword, never a colour of its own (docs/design-rules.md, B4). It enumerates from the
// registry and the contract, so a new badge cannot be missed.
import { render } from '@testing-library/react'
import { afterEach, describe, expect, it } from 'vitest'
import { SCHEMAS } from '../../api/responseSchemas.ts'
import { mockMatchMedia } from '../../test/media.ts'
import { BadgeArt } from './BadgeArt.tsx'
import { BADGES } from './catalogue.ts'
import { PLAIN_GLASS_QUERY } from './plainGlass.ts'
import { BADGE_SIZES } from './shapes.ts'
import type { BadgeState } from './state.ts'

/** The attributes (and style properties) that paint, as the guard names them. */
const PAINTS = ['fill', 'stroke', 'stop-color', 'flood-color', 'lighting-color', 'color']
const KEYWORD = /^(?:none|currentcolor|transparent|inherit|initial|unset|revert|revert-layer|context-fill|context-stroke)$/i
/** A plain id's reference, or a theme token with no fallback (a fallback could be a colour of its own). */
const REFERENCE = /^(?:url\(#[\w:-]+\)|var\(--[\w-]+\))$/
const allowedPaint = (value: string) => KEYWORD.test(value.trim()) || REFERENCE.test(value.trim())

/** Every paint the rendered markup carries that is not allowed, with where. */
function disallowed(root: Element): string[] {
  const found: string[] = []
  for (const element of [root, ...root.querySelectorAll('*')]) {
    for (const name of PAINTS) {
      const value = element.getAttribute(name)
      if (value !== null && !allowedPaint(value)) found.push(`${element.tagName.toLowerCase()} ${name}="${value}"`)
    }
    const style = element.getAttribute('style')
    if (style) {
      for (const declaration of style.split(';')) {
        const [property, ...rest] = declaration.split(':')
        const value = rest.join(':').trim()
        if (property && PAINTS.includes(property.trim().toLowerCase()) && !allowedPaint(value)) found.push(`${element.tagName.toLowerCase()} style ${property.trim()}: ${value}`)
      }
    }
  }
  return found
}

const CONTRACT_IDS = (SCHEMAS['AchievementId'] as { enum?: readonly string[] } | undefined)?.enum ?? []
const REGISTRY_IDS = Object.keys(BADGES)
/** One id this build does not know (the generic ring) joins the registry's. */
const IDS = [...new Set([...REGISTRY_IDS, ...CONTRACT_IDS]), 'an_id_this_build_does_not_know']
const STATES: readonly BadgeState[] = ['locked', 'progress', 'earned']

afterEach(() => {
  mockMatchMedia()
})

describe('the allowlist applied to rendered paint', () => {
  it('allows references and colourless keywords, and nothing that can carry a colour', () => {
    for (const ok of ['none', 'currentColor', 'currentcolor', 'url(#ba-1)', 'url(#_r_2_-body)', 'var(--moment-cyan)', 'transparent', 'inherit']) expect(allowedPaint(ok), ok).toBe(true)
    for (const bad of ['red', '#fff', 'rgb(0 0 0)', 'url(#a) red', 'url(#a, red)', 'var(--x, red)', 'var(--x) red', 'url(https://example.test/a.svg#a)', '']) expect(allowedPaint(bad), bad).toBe(false)
  })

  it('finds a colour in markup, in an attribute and in a style', () => {
    const parsed = new DOMParser().parseFromString('<svg><path fill="red"/><stop style="stop-color: #fff; opacity: 1"/><g fill="none" stroke="url(#a)"/></svg>', 'text/html')
    expect(disallowed(parsed.body)).toEqual(['path fill="red"', 'stop style stop-color: #fff'])
  })
})

describe('every badge the site ships', () => {
  it('is enumerated from the registry the site draws from, and the contract names the same', () => {
    expect(REGISTRY_IDS.length).toBe(15)
    expect([...REGISTRY_IDS].sort()).toEqual([...CONTRACT_IDS].sort())
  })

  it.each([[false], [true]])('draws no colour of its own, in every id, state, size, tier and variant (plain glass %s)', (plain) => {
    mockMatchMedia({ [PLAIN_GLASS_QUERY]: plain })
    let drawn = 0
    const problems: string[] = []
    for (const id of IDS) {
      for (const state of STATES) {
        for (const size of BADGE_SIZES) {
          for (const [tier, tierCount] of [[1, 1], [3, 3]] as const) {
            for (const forming of [false, true]) {
              const { container, unmount } = render(<BadgeArt id={id} state={state} size={size} tier={tier} tierCount={tierCount} forming={forming} progress={{ current: 1, target: 2 }} />)
              drawn += 1
              for (const found of disallowed(container)) problems.push(`${id}/${state}/${String(size)}/t${String(tier)}${forming ? '/forming' : ''}: ${found}`)
              expect(container.querySelectorAll('svg').length, `${id}/${state}/${String(size)} drew nothing`).toBeGreaterThan(0)
              unmount()
            }
          }
        }
      }
    }
    // Nothing skipped: ids x states x sizes x tiers x forming.
    expect(drawn).toBe(IDS.length * STATES.length * BADGE_SIZES.length * 2 * 2)
    expect(problems).toEqual([])
  })
})
