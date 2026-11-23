// The logos the site ships and the backend's list of companies cannot drift apart. The
// backend is the one owner of company facts (organizations.py); its tests keep
// backend/tests/fixtures/organizations.json equal to it, with the simple-icons version its
// slugs were checked against. This reads that file and the installed package.
import { readFileSync, writeFileSync } from 'node:fs'
import * as simpleIcons from 'simple-icons'
import type { SimpleIcon } from 'simple-icons'
import { describe, expect, it } from 'vitest'
import type { Organization } from '../src/api/types.ts'
import { LOGO_ASPECT, WIDE_LOGO } from '../src/scenario/brand/logoShapes.ts'
import { LOGOS } from '../src/scenario/brand/logos.ts'
import { pathBounds } from '../src/scenario/brand/pathBounds.ts'
import type { OrganizationsFixture } from '../src/test/served.ts'

const FRONTEND = new URL('../', import.meta.url).pathname
const SHAPES_FILE = `${FRONTEND}src/scenario/brand/logoShapes.ts`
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

  it('records every logo shape the layouts size them by', () => {
    const measured = Object.fromEntries(
      Object.keys(LOGOS)
        .sort()
        .map((slug) => {
          const box = pathBounds(LOGOS[slug]?.path ?? '')
          return [slug, Math.round((box.width / box.height) * 100) / 100]
        }),
    )
    if (process.env.UPDATE_LOGO_SHAPES) writeShapes(measured)
    expect(LOGO_ASPECT).toEqual(measured)
    // Wordmarks such as FedEx, DHL and Uber are found as wide; symbols such as Apple's are not.
    expect(['fedex', 'dhl', 'uber', 'ticketmaster'].every((slug) => (measured[slug] ?? 0) >= WIDE_LOGO)).toBe(true)
    expect(['apple', 'paypal', 'chase', 'netflix'].every((slug) => (measured[slug] ?? 0) < WIDE_LOGO)).toBe(true)
  })
})

function writeShapes(measured: Record<string, number>) {
  const current = readFileSync(SHAPES_FILE, 'utf8')
  const head = current.slice(0, current.indexOf('export const LOGO_ASPECT'))
  const tail = current.slice(current.indexOf('}\n', current.indexOf('export const LOGO_ASPECT')) + 2)
  const rows = Object.entries(measured).map(([slug, ratio]) => `  ${slug}: ${String(ratio)},`)
  writeFileSync(SHAPES_FILE, `${head}export const LOGO_ASPECT: Readonly<Record<string, number>> = {\n${rows.join('\n')}\n}\n${tail}`)
}
