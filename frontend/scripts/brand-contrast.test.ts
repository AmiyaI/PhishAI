// Every company's colour, in both themes, meets WCAG AA wherever a branded layout uses
// it. The companies are the backend's own list (backend/tests/fixtures/organizations.json,
// kept equal to organizations.py by a backend test), so a new company is checked the day
// it is added.
import { readFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'
import type { Organization } from '../src/api/types.ts'
import { GRAPHIC_MINIMUM, TEXT_MINIMUM, WHITE, contrast, isHex, type Hex } from '../src/scenario/brand/color.ts'
import { SIM, brandPalette, hasIcon } from '../src/scenario/brand/palette.ts'
import type { OrganizationsFixture } from '../src/test/served.ts'

const css = readFileSync(new URL('../src/styles/index.css', import.meta.url), 'utf8')
const ORGANIZATIONS: Organization[] = (
  JSON.parse(readFileSync(new URL('../../backend/tests/fixtures/organizations.json', import.meta.url), 'utf8')) as OrganizationsFixture
).organizations
const byId = (id: string): Organization => {
  const found = ORGANIZATIONS.find((organization) => organization.id === id)
  if (!found) throw new Error(`${id} is not in organizations.json`)
  return found
}

/** The custom properties a CSS block declares, by the block's selector. */
function block(selector: string): Record<string, string> {
  const start = css.indexOf(`${selector} {`)
  if (start === -1) throw new Error(`index.css has no ${selector} block`)
  const body = css.slice(start, css.indexOf('}', start))
  const declarations: Record<string, string> = {}
  for (const [, name, value] of body.matchAll(/(--[\w-]+):\s*([^;]+);/g)) if (name && value) declarations[name] = value.trim()
  return declarations
}

function hex(value: string | undefined): Hex {
  const upper = value?.toUpperCase() ?? ''
  if (!isHex(upper)) throw new Error(`Not a hex colour: ${String(value)}`)
  return upper
}

const SIM_TOKENS = block('.sim')
const THEMES = {
  dark: block(":root[data-theme='dark']"),
  light: block(":root[data-theme='light']"),
} as const

describe('the simulated message keeps its own colours', () => {
  it('matches the --sim-* tokens in index.css', () => {
    expect(hex(SIM_TOKENS['--sim-paper'])).toBe(SIM.paper)
    expect(hex(SIM_TOKENS['--sim-ink'])).toBe(SIM.ink)
    expect(hex(SIM_TOKENS['--sim-muted'])).toBe(SIM.muted)
  })

  it('has readable text on its paper and canvas', () => {
    const canvas = hex(SIM_TOKENS['--sim-canvas'])
    for (const ground of [SIM.paper, canvas]) {
      expect(contrast(SIM.ink, ground)).toBeGreaterThanOrEqual(TEXT_MINIMUM)
      expect(contrast(SIM.muted, ground)).toBeGreaterThanOrEqual(TEXT_MINIMUM)
    }
  })

  it('keeps the red flag marks readable on its light paper in both themes', () => {
    const mark = hex(SIM_TOKENS['--mark'])
    expect(contrast(hex(SIM_TOKENS['--ink']), mark)).toBeGreaterThanOrEqual(TEXT_MINIMUM)
    expect(contrast(hex(SIM_TOKENS['--accent-ink']), SIM.paper)).toBeGreaterThanOrEqual(TEXT_MINIMUM)
  })
})

describe('brand colours', () => {
  it('checks every organization the backend can return', () => {
    expect(ORGANIZATIONS.length).toBeGreaterThanOrEqual(50)
  })

  // The cases that fail when a brand colour is drawn straight on a surface: these are why
  // the mechanism exists, and it must handle each of them.
  it.each(['robinhood', 'dhl', 'snapchat', 'norton'])('%s would vanish on white, so its logo gets a brand fill', (id) => {
    const organization = byId(id)
    expect(contrast(hex(organization.color), WHITE)).toBeLessThan(GRAPHIC_MINIMUM)
    const palette = brandPalette(organization)
    expect(palette.filled).toBe(true)
    expect(contrast(palette.logo, palette.ground)).toBeGreaterThanOrEqual(TEXT_MINIMUM)
  })

  it.each(['apple', 'tiktok', 'roblox', 'uber', 'github'])('%s would vanish on the dark theme, but never sits on it', (id) => {
    const organization = byId(id)
    expect(contrast(hex(organization.color), hex(THEMES.dark['--surface']))).toBeLessThan(GRAPHIC_MINIMUM)
    const palette = brandPalette(organization)
    expect(palette.ground).toBe(WHITE)
    expect(contrast(palette.logo, palette.ground)).toBeGreaterThanOrEqual(GRAPHIC_MINIMUM)
  })

  for (const theme of ['light', 'dark'] as const) {
    describe(`in the ${theme} theme`, () => {
      it.each(ORGANIZATIONS.map((organization) => [organization.id, organization] as const))('%s meets AA everywhere it is used', (_id, organization) => {
        const palette = brandPalette(organization)
        // No brand element takes its background from the theme: each sits on its own ground
        // (the band, the badge) or is a brand fill (the button), so the ratios below hold in
        // either theme. What the theme does decide is the surface the badge sits on (the
        // mail app header and the call screen on --surface-2, the browser tab on --surface):
        // its edge, its own ground or its ring in --line, must stand out there.
        const line = hex(THEMES[theme]['--line'])
        for (const token of ['--surface', '--surface-2']) {
          const surface = hex(THEMES[theme][token])
          expect(Math.max(contrast(palette.ground, surface), contrast(line, surface)), token).toBeGreaterThanOrEqual(1.2)
        }

        // The logo on its ground: 3:1 for an icon, 4.5:1 for a wordmark or an initial.
        const logoMinimum = hasIcon(organization) ? GRAPHIC_MINIMUM : TEXT_MINIMUM
        expect(contrast(palette.logo, palette.ground)).toBeGreaterThanOrEqual(logoMinimum)
        // The name beside an icon, the button label and the red flag number on a fill.
        expect(contrast(palette.name, palette.ground)).toBeGreaterThanOrEqual(TEXT_MINIMUM)
        expect(contrast(palette.onBrand, palette.brand)).toBeGreaterThanOrEqual(TEXT_MINIMUM)
        // The marker number in the band: purple on white, the fill's foreground on a fill.
        const marker = palette.filled ? palette.onBrand : hex(SIM_TOKENS['--accent-ink'])
        expect(contrast(marker, palette.ground)).toBeGreaterThanOrEqual(TEXT_MINIMUM)
        // The brand keeps its own colour: it is the button fill, and the logo or its ground.
        expect(palette.brand).toBe(hex(organization.color))
        expect([palette.logo, palette.ground]).toContain(palette.brand)
      })
    })
  }

  it('falls back to a neutral colour for a value outside the contract', () => {
    const palette = brandPalette({ id: 'x', name: 'X', logo: null, color: 'orange' })
    expect(isHex(palette.brand)).toBe(true)
    expect(contrast(palette.logo, palette.ground)).toBeGreaterThanOrEqual(TEXT_MINIMUM)
  })
})
