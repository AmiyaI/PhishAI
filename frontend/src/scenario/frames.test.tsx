import { render, screen, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import type { WebScenario } from '../api/types.ts'
import { callScenario, emailScenario, SHIPPED_DEMO_AUDIO_URL, webScenario } from '../test/fixtures.ts'
import { isHttps } from './address.ts'
import { ScenarioView } from './ScenarioView.tsx'

function show(scenario: Parameters<typeof ScenarioView>[0]['scenario']) {
  return render(<ScenarioView scenario={scenario} evidence={[]} />)
}

describe('isHttps', () => {
  it('is true only for https addresses', () => {
    expect(isHttps('https://adp.com/login')).toBe(true)
    expect(isHttps(' HTTPS://adp.com/login')).toBe(true)
    expect(isHttps('http://adp.com/login')).toBe(false)
    expect(isHttps('ftp://signin.ebay.com/')).toBe(false)
    expect(isHttps('adp.com/login')).toBe(false)
  })
})

describe('scenario frames', () => {
  it('frames an email as a mail app reading pane, with decorative controls', () => {
    const { container } = show(emailScenario)
    const email = screen.getByRole('article', { name: /^Email:/ })
    const toolbar = container.querySelector('[data-frame="mail-toolbar"]')
    expect(toolbar).toHaveAttribute('aria-hidden', 'true')
    expect(within(email).getByText('to me')).toBeInTheDocument()
    expect(within(email).getByText('Today')).toBeInTheDocument()
    expect(within(email).getByRole('heading', { name: emailScenario.content.subject })).toBeInTheDocument()
    expect(container.querySelector('button, a, input, form')).toBeNull()
  })

  it('shows a padlock in the browser bar exactly when the address is https', () => {
    const { container, unmount } = show(webScenario)
    expect(container.querySelector('[data-padlock]')).not.toBeNull()
    unmount()
    const insecure: WebScenario = { ...webScenario, content: { ...webScenario.content, url: 'http://netflix-account-update.com/login' } }
    const second = show(insecure)
    expect(second.container.querySelector('[data-padlock]')).toBeNull()
    expect(within(screen.getByRole('article')).getByText('http://netflix-account-update.com/login')).toBeInTheDocument()
  })

  it('frames a website as a browser window: tab, controls and address bar', () => {
    const { container } = show(webScenario)
    expect(container.querySelector('[data-frame="browser-tabs"]')).not.toBeNull()
    expect(container.querySelector('[data-frame="browser-bar"]')).not.toBeNull()
    expect(screen.getByText('Tab:')).toBeInTheDocument()
    expect(screen.getByText('Address:')).toBeInTheDocument()
  })

  it('frames a call as a phone screen with a timer and controls hidden from assistive technology', () => {
    const { container } = show(callScenario('demo-voice-01', SHIPPED_DEMO_AUDIO_URL))
    expect(container.querySelector('[data-frame="call-controls"]')).toHaveAttribute('aria-hidden', 'true')
    expect(container.querySelector('[data-call-timer]')).toHaveTextContent('0:00')
    expect(container.querySelector('audio')).toHaveAttribute('aria-label', 'Recording of the call')
  })
})
