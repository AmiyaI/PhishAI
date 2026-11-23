import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import organizationsFixture from '../../../../backend/tests/fixtures/organizations.json'
import type { Organization } from '../../api/types.ts'
import { BrandBadge, BrandBand } from './Brand.tsx'
import { LOGO_BOXES } from './logoBoxes.ts'
import { LOGOS } from './logos.ts'

const byId = (id: string): Organization => {
  const found = (organizationsFixture.organizations as Organization[]).find((organization) => organization.id === id)
  if (!found) throw new Error(`${id} is not in organizations.json`)
  return found
}

function style(element: Element | null): CSSStyleDeclaration {
  if (!(element instanceof HTMLElement || element instanceof SVGElement)) throw new Error('Not an element with a style.')
  return element.style
}

describe('brand band', () => {
  it('draws a compact logo from its Simple Icons path, beside the company name', () => {
    const { container } = render(<BrandBand organization={byId('paypal')} />)
    const svg = container.querySelector('svg[data-logo="paypal"]')
    expect(svg?.getAttribute('aria-hidden')).toBe('true')
    expect(svg?.querySelector('path')?.getAttribute('d')).toBe(LOGOS['paypal']?.path)
    // Cropped to the ink as measured when the table was generated, sized by its shape.
    expect(svg?.getAttribute('viewBox')).toBe(LOGO_BOXES['paypal']?.join(' '))
    expect(Number.parseFloat(style(svg).aspectRatio)).toBeCloseTo(20.358 / 24, 3)
    expect(screen.getByText('PayPal')).toBeVisible()
    expect(screen.getByText('PayPal')).not.toHaveClass('sr-only')
    // Nothing is fetched: no image, no link, no foreign markup.
    expect(container.querySelector('img, a, use, foreignObject, image')).toBeNull()
  })

  it('lets a wordmark logo stand alone and keeps the name for assistive technology', () => {
    const { container } = render(<BrandBand organization={byId('fedex')} />)
    expect(container.querySelector('svg[data-logo="fedex"] path')).not.toBeNull()
    expect(screen.getByText('FedEx')).toHaveClass('sr-only')
  })

  it.each(['microsoft', 'amazon', 'linkedin'])('shows %s, which has no icon, as a wordmark and draws no logo', (id) => {
    const organization = byId(id)
    const { container } = render(<BrandBand organization={organization} />)
    expect(container.querySelector('svg')).toBeNull()
    const wordmark = screen.getByText(organization.name)
    expect(wordmark).toHaveClass('sim-wordmark')
  })

  it('fills the band with the brand colour when the colour would not read on white', () => {
    const { container } = render(<BrandBand organization={byId('robinhood')} />)
    const band = container.firstElementChild
    expect(band?.getAttribute('data-filled')).toBe('true')
    expect(style(band).getPropertyValue('--brand-ground')).toBe('#CCFF00')
    expect(style(band).getPropertyValue('--brand-logo')).toBe('#000000')
  })

  it('keeps a white band with the logo in the brand colour when it reads there', () => {
    const { container } = render(<BrandBand organization={byId('apple')} />)
    const band = container.firstElementChild
    expect(band?.getAttribute('data-filled')).toBe('false')
    expect(style(band).getPropertyValue('--brand-ground')).toBe('#FFFFFF')
    expect(style(band).getPropertyValue('--brand-logo')).toBe('#000000')
  })
})

describe('brand badge', () => {
  it('is hidden from assistive technology when the name is beside it', () => {
    const { container } = render(<BrandBadge organization={byId('chase')} size="md" />)
    expect(container.firstElementChild?.getAttribute('aria-hidden')).toBe('true')
    expect(screen.queryByRole('img')).toBeNull()
  })

  it('carries the company name as its label when it stands alone', () => {
    render(<BrandBadge organization={byId('dhl')} size="lg" label="DHL" />)
    const badge = screen.getByRole('img', { name: 'DHL' })
    expect(badge.querySelector('svg[data-logo="dhl"] path')).not.toBeNull()
  })

  it('shows the initial for a company with no icon', () => {
    render(<BrandBadge organization={byId('microsoft')} size="lg" label="Microsoft" />)
    expect(screen.getByRole('img', { name: 'Microsoft' })).toHaveTextContent(/^M$/)
  })
})
