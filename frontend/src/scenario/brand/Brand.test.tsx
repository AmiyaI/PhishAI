import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import organizationsFixture from '../../../../backend/tests/fixtures/organizations.json'
import type { Organization } from '../../api/types.ts'
import { BrandBadge, BrandBand, SenderAvatar } from './Brand.tsx'
import { LOGO_BOXES } from './logoBoxes.ts'
import { LOGOS } from './logos.ts'
import { appliedStyle } from '../../test/appliedStyle.ts'

const byId = (id: string): Organization => {
  const found = (organizationsFixture.organizations as Organization[]).find((organization) => organization.id === id)
  if (!found) throw new Error(`${id} is not in organizations.json`)
  return found
}

/** The style the element's classes give it (a page's per element styles are classes, styleClass.ts). */
function style(element: Element | null): CSSStyleDeclaration {
  return appliedStyle(element)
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
    expect(wordmark).toHaveClass('sim-band-logo')
  })

  it('fills the band with the brand colour when the colour would not read on white', () => {
    const { container } = render(<BrandBand organization={byId('robinhood')} />)
    const band = container.firstElementChild
    expect(style(band).getPropertyValue('--band-ground')).toBe('#CCFF00')
    expect(style(band).getPropertyValue('--band-logo')).toBe('#000000')
  })

  it('keeps a white band with the logo in the brand colour when it reads there', () => {
    const { container } = render(<BrandBand organization={byId('apple')} />)
    const band = container.firstElementChild
    expect(style(band).getPropertyValue('--band-ground')).toBe('#FFFFFF')
    expect(style(band).getPropertyValue('--band-logo')).toBe('#000000')
  })

  it('takes a company’s own band where it has one: Amazon’s navy with the white wordmark', () => {
    const { container } = render(<BrandBand organization={byId('amazon')} />)
    const band = container.firstElementChild
    expect(style(band).getPropertyValue('--band-ground')).toBe('#232F3E')
    expect(style(band).getPropertyValue('--band-logo')).toBe('#FFFFFF')
  })

  it('draws the band of a dark sign in page on the page’s black', () => {
    const { container } = render(<BrandBand organization={byId('spotify')} surface="dark" />)
    const band = container.firstElementChild
    expect(style(band).getPropertyValue('--band-ground')).toBe('#000000')
    expect(style(band).getPropertyValue('--band-logo')).toBe('#1ED760')
  })
})

describe('brand badge', () => {
  it('is hidden from assistive technology when the name is beside it', () => {
    const { container } = render(<BrandBadge organization={byId('chase')} kind="tab" />)
    expect(container.firstElementChild?.getAttribute('aria-hidden')).toBe('true')
    expect(screen.queryByRole('img')).toBeNull()
  })

  it('carries the company name as its label when it stands alone', () => {
    render(<BrandBadge organization={byId('dhl')} kind="caller" label="DHL" />)
    const badge = screen.getByRole('img', { name: 'DHL' })
    expect(badge.querySelector('svg[data-logo="dhl"] path')).not.toBeNull()
    // DHL's red on its yellow, as the company sets it.
    expect(style(badge).getPropertyValue('--badge-ground')).toBe('#FFCC00')
    expect(style(badge).getPropertyValue('--badge-logo')).toBe('#D40511')
  })

  it.each(['microsoft', 'amazon', 'linkedin'])('shows the neutral mark for %s, which has no icon, never a letter that looks like a logo', (id) => {
    render(<BrandBadge organization={byId(id)} kind="caller" label={byId(id).name} />)
    const badge = screen.getByRole('img', { name: byId(id).name })
    expect(badge).toHaveAttribute('data-neutral')
    expect(badge).toHaveTextContent(/^$/)
  })
})

describe('sender avatar', () => {
  it('is the first letter of the display name, hidden from assistive technology', () => {
    const { container } = render(<SenderAvatar name="PayPal Security" />)
    expect(container.firstElementChild).toHaveAttribute('aria-hidden', 'true')
    expect(container.firstElementChild).toHaveTextContent(/^P$/)
  })

  it('skips punctuation and shows a generic picture when the name has no letter or digit', () => {
    const quoted = render(<SenderAvatar name={'"apple" support'} />)
    expect(quoted.container.firstElementChild).toHaveTextContent(/^A$/)
    quoted.unmount()
    const { container } = render(<SenderAvatar name="***" />)
    expect(container.querySelector('svg')).not.toBeNull()
    expect(container.firstElementChild).toHaveTextContent(/^$/)
  })
})
