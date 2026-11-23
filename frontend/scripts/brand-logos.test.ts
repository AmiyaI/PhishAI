// The logos the site ships and the backend's list of companies cannot drift apart. The
// backend is the one owner of company facts (organizations.py); its tests keep
// backend/tests/fixtures/organizations.json equal to it, with the simple-icons version its
// slugs were checked against. This reads that file and the installed package.
import { readFileSync } from 'node:fs'
import * as simpleIcons from 'simple-icons'
import type { SimpleIcon } from 'simple-icons'
import { describe, expect, it } from 'vitest'
import type { Organization } from '../src/api/types.ts'
import { LOGO_BOXES } from '../src/scenario/brand/logoBoxes.ts'
import { WIDE_LOGO, logoShape } from '../src/scenario/brand/logoShapes.ts'
import { LOGOS } from '../src/scenario/brand/logos.ts'
import { LOGO_BOXES_PATH, renderLogoBoxes } from './logo-boxes.ts'
import type { OrganizationsFixture } from '../src/test/served.ts'

const FRONTEND = new URL('../', import.meta.url).pathname
const organizationsFixture = JSON.parse(
  readFileSync(new URL('../../backend/tests/fixtures/organizations.json', import.meta.url), 'utf8'),
) as OrganizationsFixture
const ORGANIZATIONS: Organization[] = organizationsFixture.organizations
const isIcon = (value: unknown): value is SimpleIcon =>
  typeof value === 'object' && value !== null && typeof (value as { slug?: unknown }).slug === 'string'
const INSTALLED = Object.values(simpleIcons as unknown as Record<string, unknown>).filter(isIcon)
const installedSlug = (slug: string) => INSTALLED.find((icon) => icon.slug === slug)
const withLogo = ORGANIZATIONS.filter((organization) => organization.logo !== null)
const withoutLogo = ORGANIZATIONS.filter((organization) => organization.logo === null)

function readJson(path: string): Record<string, unknown> {
  return JSON.parse(readFileSync(`${FRONTEND}${path}`, 'utf8')) as Record<string, unknown>
}

describe('company logos', () => {
  it('installs exactly the simple-icons version the backend checked its slugs against', () => {
    const declared = (readJson('package.json').dependencies as Record<string, string>)['simple-icons']
    const installed = readJson('node_modules/simple-icons/package.json').version
    expect(declared).toBe(organizationsFixture.simpleIcons)
    expect(installed).toBe(organizationsFixture.simpleIcons)
  })

  it('has an icon for exactly the companies the backend gives a logo', () => {
    expect(Object.keys(LOGOS).sort()).toEqual(withLogo.map((organization) => organization.logo).sort())
  })

  it.each(withLogo.map((organization) => [organization.id, organization] as const))('%s: its slug is an icon in the installed package, in its colour', (_id, organization) => {
    const slug = organization.logo ?? ''
    const icon = installedSlug(slug)
    expect(icon, `simple-icons ${organizationsFixture.simpleIcons} has no icon "${slug}"`).toBeDefined()
    expect(LOGOS[slug]).toBe(icon)
    // organizations.py takes a company's colour from Simple Icons where it has an icon.
    expect(organization.color).toBe(`#${icon?.hex ?? ''}`)
  })

  it.each(withoutLogo.map((organization) => [organization.id] as const))('%s has no icon in the package, so it is shown as a wordmark', (id) => {
    expect(installedSlug(id)).toBeUndefined()
  })

  it('names Microsoft, Amazon and LinkedIn as the wordmark companies', () => {
    expect(withoutLogo.map((organization) => organization.id).sort()).toEqual(['amazon', 'linkedin', 'microsoft'])
  })

  it('has a box for exactly the logos it ships, each one a usable view box in the 24 by 24 grid', () => {
    expect(Object.keys(LOGO_BOXES).sort()).toEqual(Object.keys(LOGOS).sort())
    for (const [slug, box] of Object.entries(LOGO_BOXES)) {
      const [x, y, width, height] = box
      expect(box.every((value) => Number.isFinite(value)), slug).toBe(true)
      expect(width > 0 && height > 0, slug).toBe(true)
      for (const [start, size] of [[x, width], [y, height]] as const) {
        expect(start, slug).toBeGreaterThanOrEqual(-0.01)
        expect(start + size, slug).toBeLessThanOrEqual(24.01)
      }
      expect(logoShape(slug), slug).toEqual({ viewBox: box.join(' '), aspect: width / height })
    }
    // The browser measured them (e2e/logo-boxes.spec.ts); the file is exactly what the generator writes.
    expect(readFileSync(LOGO_BOXES_PATH, 'utf8')).toBe(renderLogoBoxes(LOGO_BOXES))
  })

  it('tells wordmarks from compact symbols by their shape', () => {
    const aspect = (slug: string) => logoShape(slug)?.aspect ?? 0
    // Wordmarks such as FedEx, DHL and Uber are found as wide; symbols such as Apple's are not.
    expect(['fedex', 'dhl', 'uber', 'ticketmaster'].every((slug) => aspect(slug) >= WIDE_LOGO)).toBe(true)
    expect(['apple', 'paypal', 'chase', 'netflix'].every((slug) => aspect(slug) < WIDE_LOGO)).toBe(true)
  })
})
