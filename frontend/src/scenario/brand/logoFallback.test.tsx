// Logo rendering is total: whatever is wrong with a logo entry, the layouts show the
// company's name, never throw and never leave an empty box.
import { render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeAll, describe, expect, it, vi } from 'vitest'
import organizationsFixture from '../../../../backend/tests/fixtures/organizations.json'
import type { Organization } from '../../api/types.ts'

const byId = (id: string): Organization => {
  const found = (organizationsFixture.organizations as Organization[]).find((organization) => organization.id === id)
  if (!found) throw new Error(`${id} is not in organizations.json`)
  return found
}

// Each test imports a fresh copy of the brand modules with one dependency replaced. The
// first import transforms the whole graph (the icon library included), which can take
// seconds on a busy machine; doing it once here keeps that out of every test's timeout.
beforeAll(async () => {
  await import('./Brand.tsx')
}, 60_000)

afterEach(() => {
  vi.doUnmock('./logoBoxes.ts')
  vi.doUnmock('./logos.ts')
  vi.resetModules()
})

async function brand() {
  return import('./Brand.tsx')
}

describe('a logo that cannot be drawn', () => {
  it.each([
    ['no box', {}],
    ['a box with the wrong length', { paypal: [0, 0, 24] }],
    ['a box with a zero height', { paypal: [0, 0, 24, 0] }],
    ['a box with a value that is not a number', { paypal: [0, 'x', 24, 24] }],
    ['a box that is not a list', { paypal: 'M0 0' }],
  ])('falls back to the name when the generated table has %s', async (_case, boxes) => {
    vi.resetModules()
    vi.doMock('./logoBoxes.ts', () => ({ LOGO_BOXES: boxes }))
    const { BrandBand, BrandBadge } = await brand()
    const { container } = render(
      <>
        <BrandBand organization={byId('paypal')} />
        <BrandBadge organization={byId('paypal')} kind="caller" label="PayPal" />
      </>,
    )
    expect(container.querySelector('svg[data-logo]')).toBeNull()
    expect(screen.getByText('PayPal', { selector: '[data-wordmark]' })).toBeVisible()
    expect(screen.getByRole('img', { name: 'PayPal' })).toHaveAttribute('data-neutral')
  })

  it.each([
    ['no icon for the slug', {}],
    ['an icon without path data', { paypal: { slug: 'paypal', hex: '002991' } }],
    ['an icon with empty path data', { paypal: { slug: 'paypal', hex: '002991', path: '' } }],
  ])('falls back to the name when the loaded logos have %s', async (_case, logos) => {
    vi.resetModules()
    vi.doMock('./logos.ts', () => ({ LOGOS: logos }))
    const { loadLogos } = await import('./logoStore.ts')
    await loadLogos()
    const { BrandBand } = await brand()
    const { container } = render(<BrandBand organization={byId('paypal')} />)
    expect(container.querySelector('svg[data-logo]')).toBeNull()
    expect(screen.getByText('PayPal', { selector: '[data-wordmark]' })).toBeVisible()
  })

  it('falls back to the name when the logo chunk fails to load', async () => {
    vi.resetModules()
    vi.doMock('./logos.ts', () => {
      throw new Error('chunk failed')
    })
    const { loadLogos } = await import('./logoStore.ts')
    await loadLogos()
    const { BrandBand } = await brand()
    const { container } = render(<BrandBand organization={byId('fedex')} />)
    // Showing it tries the load again; when that fails too, the name stands in.
    await waitFor(() => {
      expect(container.querySelector('svg[data-logo]')).toBeNull()
    })
    // FedEx's logo is a wordmark that stands alone, so its name was for assistive technology only.
    expect(screen.getByText('FedEx', { selector: '[data-wordmark]' })).toBeVisible()
  })
})
