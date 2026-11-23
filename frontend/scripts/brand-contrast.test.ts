// Every company's colours, in both themes, meet WCAG AA wherever a branded layout uses
// them, with the general rule and with each company's own presentation. The companies are
// the backend's own list (backend/tests/fixtures/organizations.json, kept equal to
// organizations.py by a backend test), so a new company is checked the day it is added.
// e2e/brand-contrast.spec.ts measures the same in a real browser for a sample.
import { readFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'
import type { Organization } from '../src/api/types.ts'
import { BLACK, GRAPHIC_MINIMUM, TEXT_MINIMUM, WHITE, contrast, isHex, type Hex } from '../src/scenario/brand/color.ts'
import { BUTTON_VISIBLE, SIM, brandPalette, hasIcon, type Surface } from '../src/scenario/brand/palette.ts'
import { PRESENTATION } from '../src/scenario/brand/presentation.ts'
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

const SURFACES: Record<Surface, Record<string, string>> = { light: block('.sim'), dark: block(".sim[data-page='dark']") }
const THEMES = {
  dark: block(":root[data-theme='dark']"),
  light: block(":root[data-theme='light']"),
} as const

describe('the simulated message keeps its own colours', () => {
  it.each(['light', 'dark'] as const)('matches the --sim-* tokens in index.css on a %s page', (surface) => {
    const tokens = SURFACES[surface]
    for (const name of ['canvas', 'paper', 'ink', 'muted', 'line'] as const) expect(hex(tokens[`--sim-${name}`]), name).toBe(SIM[surface][name])
  })

  it.each(['light', 'dark'] as const)('has readable text and red flag marks on a %s page', (surface) => {
    const tokens = SURFACES[surface]
    const neutrals = SIM[surface]
    for (const ground of [neutrals.paper, neutrals.canvas]) {
      expect(contrast(neutrals.ink, ground)).toBeGreaterThanOrEqual(TEXT_MINIMUM)
      expect(contrast(neutrals.muted, ground)).toBeGreaterThanOrEqual(TEXT_MINIMUM)
      // The red flag number sits on the paper, the marked text on the mark.
      expect(contrast(hex(tokens['--accent-ink']), ground)).toBeGreaterThanOrEqual(TEXT_MINIMUM)
    }
    expect(contrast(hex(tokens['--ink']), hex(tokens['--mark']))).toBeGreaterThanOrEqual(TEXT_MINIMUM)
  })
})

describe('company presentations', () => {
  it('are only for companies the backend can return', () => {
    const ids = new Set(ORGANIZATIONS.map((organization) => organization.id))
    expect(Object.keys(PRESENTATION).filter((id) => !ids.has(id))).toEqual([])
  })

  it('use only #RRGGBB colours', () => {
    const colours = Object.values(PRESENTATION).flatMap((presentation) =>
      [presentation.band, presentation.badge].flatMap((pair) => (pair ? [pair.ground, pair.logo] : [])).concat(presentation.button ? [presentation.button.fill, presentation.button.label] : []),
    )
    expect(colours.filter((colour) => !isHex(colour))).toEqual([])
  })

  it('apply to the companies whose real pages the general rule would get wrong', () => {
    expect(brandPalette(byId('amazon')).band.light.ground).toBe('#232F3E')
    expect(brandPalette(byId('ebay')).button.fill).toBe('#3665F3')
    expect(brandPalette(byId('google')).button.label).toBe(WHITE)
    expect(brandPalette(byId('netflix')).page).toBe('dark')
    expect(brandPalette(byId('dhl')).band.light).toMatchObject({ ground: '#FFCC00', logo: '#D40511' })
  })
})

describe('brand colours', () => {
  it('checks every organization the backend can return', () => {
    expect(ORGANIZATIONS.length).toBeGreaterThanOrEqual(50)
  })

  // The cases that fail when a brand colour is drawn straight on a surface: these are why
  // the mechanism exists, and it must handle each of them.
  it.each(['robinhood', 'snapchat', 'norton'])('%s would vanish on white, so its logo gets a brand fill', (id) => {
    const organization = byId(id)
    expect(contrast(hex(organization.color), WHITE)).toBeLessThan(GRAPHIC_MINIMUM)
    const { ground, logo } = brandPalette(organization).band.light
    expect(ground).toBe(hex(organization.color))
    expect(contrast(logo, ground)).toBeGreaterThanOrEqual(TEXT_MINIMUM)
  })

  it.each(['apple', 'tiktok', 'roblox', 'uber', 'github'])('%s would vanish on the dark theme, but never sits on it', (id) => {
    const organization = byId(id)
    expect(contrast(hex(organization.color), hex(THEMES.dark['--surface']))).toBeLessThan(GRAPHIC_MINIMUM)
    const { ground, logo } = brandPalette(organization).band.light
    expect(ground).toBe(WHITE)
    expect(contrast(logo, ground)).toBeGreaterThanOrEqual(GRAPHIC_MINIMUM)
  })

  for (const theme of ['light', 'dark'] as const) {
    describe(`in the ${theme} theme`, () => {
      it.each(ORGANIZATIONS.map((organization) => [organization.id, organization] as const))('%s meets AA everywhere it is used', (id, organization) => {
        const palette = brandPalette(organization)
        // No brand element takes its background from the theme: each sits on its own ground
        // (the band, the badge) or is a brand fill (the button), so the ratios below hold in
        // either theme. What the theme does decide is the surface the badge sits on (the
        // call screen on --surface-2, the browser tab on --surface): its edge, its own
        // ground or its ring in --line, must stand out there.
        const line = hex(THEMES[theme]['--line'])
        for (const token of ['--surface', '--surface-2']) {
          const surface = hex(THEMES[theme][token])
          expect(Math.max(contrast(palette.badge.ground, surface), contrast(line, surface)), token).toBeGreaterThanOrEqual(1.2)
        }

        // The logo on each band and on the badge: 3:1 for an icon, 4.5:1 for a wordmark.
        const logoMinimum = hasIcon(organization) ? GRAPHIC_MINIMUM : TEXT_MINIMUM
        for (const surface of ['light', 'dark'] as const) {
          const band = palette.band[surface]
          expect(contrast(band.logo, band.ground), `${surface} band logo`).toBeGreaterThanOrEqual(logoMinimum)
          // The name beside an icon, or standing in for a logo that cannot be drawn; a red
          // flag number on the band takes this colour too.
          expect(contrast(band.name, band.ground), `${surface} band name`).toBeGreaterThanOrEqual(TEXT_MINIMUM)
        }
        if (hasIcon(organization)) expect(contrast(palette.badge.logo, palette.badge.ground), 'badge').toBeGreaterThanOrEqual(GRAPHIC_MINIMUM)
        // The button label, and the red flag number on the button, which takes its colour.
        expect(contrast(palette.button.label, palette.button.fill), 'button').toBeGreaterThanOrEqual(TEXT_MINIMUM)
        // The button must be seen as a button on the page it sits on: by its fill, or by
        // its edge where the fill is close to the page (Snapchat's yellow on white).
        const paper = SIM[palette.page].paper
        const { fill, edge } = palette.button
        expect(Math.max(contrast(fill, paper), edge ? contrast(edge, paper) : 1), 'button on its page').toBeGreaterThanOrEqual(BUTTON_VISIBLE)

        // Without a presentation of its own, the brand keeps its colour: the button fill,
        // and the logo or its ground.
        if (!Object.hasOwn(PRESENTATION, id)) {
          expect(palette.brand).toBe(hex(organization.color))
          expect(palette.button.fill).toBe(palette.brand)
          expect([palette.band.light.logo, palette.band.light.ground]).toContain(palette.brand)
        }
      })
    })
  }

  it('draws the band of a dark sign in page on the page’s black', () => {
    const { ground, logo } = brandPalette(byId('spotify')).band.dark
    expect(ground).toBe(BLACK)
    expect(logo).toBe('#1ED760')
  })

  it('falls back to a neutral colour for a value outside the contract', () => {
    const palette = brandPalette({ id: 'x', name: 'X', logo: null, color: 'orange' })
    expect(isHex(palette.brand)).toBe(true)
    expect(contrast(palette.band.light.logo, palette.band.light.ground)).toBeGreaterThanOrEqual(TEXT_MINIMUM)
  })
})
