import { render, screen, within } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import demoPool from '../../../backend/src/phishai/data/demo_scenarios.json'
import organizationsFixture from '../../../backend/tests/fixtures/organizations.json'
import type { EmailScenario, Scenario, WebScenario } from '../api/types.ts'
import { SHIPPED_AUDIO_URL, SHIPPED_DEMO_AUDIO_URL, callScenario, emailScenario, voiceScenario, webScenario } from '../test/fixtures.ts'
import { organizationsById, served, type StoredScenario } from '../test/served.ts'
import { ScenarioView } from './ScenarioView.tsx'

const ORGANIZATIONS = organizationsById(organizationsFixture)
const shipped = (id: string): Scenario => {
  const stored = (demoPool as StoredScenario[]).find((scenario) => scenario.id === id)
  if (!stored) throw new Error(`${id} is not in the demo pool`)
  return served(stored, ORGANIZATIONS)
}

function renderScenario(scenario: Scenario, evidence: string[] = []) {
  return render(<ScenarioView scenario={scenario} evidence={evidence} />)
}

describe('ScenarioView', () => {
  it('renders an email like a mail client with the link as text only', () => {
    const { container } = renderScenario(emailScenario)
    const email = screen.getByRole('article', { name: 'Email: Unusual sign in attempt blocked' })
    expect(within(email).getByText('Northwind Bank Security')).toBeInTheDocument()
    expect(within(email).getByText('alerts@northwind-bank-secure.example')).toBeInTheDocument()
    expect(within(email).getByText(/We blocked a sign in attempt/)).toBeInTheDocument()
    expect(within(email).getByText('Confirm my account')).toBeInTheDocument()
    expect(within(email).getByText('http://northwind-bank.example.verify-session.test/login')).toBeInTheDocument()
    expect(container.querySelector('a')).toBeNull()
    expect(screen.queryByRole('link')).toBeNull()
  })

  it('renders a call with the caller and a transcript', () => {
    renderScenario(voiceScenario)
    const call = screen.getByRole('article', { name: 'Incoming call from +1 555 0100' })
    expect(within(call).getByText('Fraud team, Northwind Bank')).toBeInTheDocument()
    expect(within(call).getByText(/six digit code/)).toBeInTheDocument()
  })

  it('plays audio that ships with the scenario', () => {
    const { container } = renderScenario(callScenario('demo-voice-0009', SHIPPED_AUDIO_URL))
    expect(container.querySelector('audio')?.getAttribute('src')).toBe(SHIPPED_AUDIO_URL)
  })

  it('plays a recording served from this site, as the demo pool ships them', () => {
    const { container } = renderScenario(callScenario('demo-voice-01', SHIPPED_DEMO_AUDIO_URL))
    expect(container.querySelector('audio')?.getAttribute('src')).toBe(SHIPPED_DEMO_AUDIO_URL)
    expect(screen.queryByText('Audio is not available for this call.')).toBeNull()
  })

  it('shows a plain message in place of a recording that failed, and keeps the transcript', () => {
    const { container } = render(
      <ScenarioView scenario={callScenario('demo-voice-01', SHIPPED_DEMO_AUDIO_URL)} evidence={[]} audioFailed />,
    )
    expect(container.querySelector('audio')).toBeNull()
    expect(screen.getByText('The recording did not load. Every word of the call is in the transcript below.')).toBeInTheDocument()
    expect(screen.getByText(/six digit code/)).toBeInTheDocument()
  })

  it('plays audio fetched separately for a generated call', () => {
    const { container } = render(
      <ScenarioView scenario={callScenario('gen-voice-0003')} evidence={[]} audioUrl="https://audio.phishai.test/clip.mp3" />,
    )
    expect(container.querySelector('audio')?.getAttribute('src')).toBe('https://audio.phishai.test/clip.mp3')
  })

  it('selects the view by type, not by which fields are present', () => {
    // A call whose content also carries a subject field is still a call.
    const odd = { ...voiceScenario, content: { ...voiceScenario.content, subject: 'not an email' } } as unknown as Scenario
    renderScenario(odd)
    expect(screen.getByRole('article', { name: 'Incoming call from +1 555 0100' })).toBeInTheDocument()
  })

  it('refuses to guess a view for an unknown type', () => {
    const unknown = { ...emailScenario, type: 'sms' } as unknown as Scenario
    vi.spyOn(console, 'error').mockImplementation(() => undefined)
    expect(() => renderScenario(unknown)).toThrow('Unknown scenario type: sms')
  })

  it('leaves the audio player out when there is no audio', () => {
    const { container } = renderScenario(callScenario('gen-voice-0001'))
    expect(container.querySelector('audio')).toBeNull()
  })

  it('refuses audio from an untrusted origin', () => {
    const { container } = renderScenario(callScenario('gen-voice-0002', 'javascript:alert(1)'))
    expect(container.querySelector('audio')).toBeNull()
    expect(screen.getByText('Audio is not available for this call.')).toBeInTheDocument()
  })

  it('renders a web page in a browser frame whose form cannot be used', () => {
    const { container } = renderScenario(webScenario)
    const page = screen.getByRole('article', { name: 'Website: Contoso Payroll sign in' })
    expect(within(page).getByText('https://login.contoso-payroll.example.help/session')).toBeInTheDocument()
    expect(within(page).getByText('Work email')).toBeInTheDocument()
    expect(within(page).getByText('Password')).toBeInTheDocument()
    expect(within(page).getByText('Sign in')).toBeInTheDocument()
    expect(within(page).getByText(/Your session expired/)).toBeInTheDocument()
    expect(container.querySelector('form, input, button, a, textarea, select')).toBeNull()
  })

  it('highlights evidence inside the scenario text', () => {
    const { container } = renderScenario(emailScenario, [
      'northwind-bank-secure.example',
      'within 24 hours or your account will be suspended',
    ])
    const marks = [...container.querySelectorAll('mark')]
    expect(marks.map((mark) => mark.textContent)).toEqual([
      'northwind-bank-secure.example',
      'within 24 hours or your account will be suspended',
    ])
    expect(marks.map((mark) => mark.dataset['flag'])).toEqual(['1', '2'])
  })

  it('renders model text as text, never as markup', () => {
    const { container } = renderScenario({ ...emailScenario, content: { ...emailScenario.content, body: '<img src=x onerror="alert(1)"> Hello' } })
    expect(container.querySelector('img')).toBeNull()
    expect(screen.getByText(/<img src=x onerror="alert\(1\)"> Hello/)).toBeInTheDocument()
  })

  it('opens the email with the company band and shows its link as a button picture', () => {
    const paypal = shipped('demo-email-01')
    const { container } = renderScenario(paypal)
    const email = screen.getByRole('article', { name: 'Email: Account Security Alert' })
    const message = email.querySelector('[data-sim="email"]')
    if (!(message instanceof HTMLElement)) throw new Error('The email has no simulated message.')
    // The logo, drawn from its path, beside the company name; the sender picture is hidden.
    expect(message.querySelector('svg[data-logo="paypal"] path')).not.toBeNull()
    expect(within(message).getByText('PayPal')).toBeInTheDocument()
    expect(email.querySelector('header [aria-hidden="true"] svg[data-logo="paypal"]')).not.toBeNull()
    // The link text is a picture of the company's button, in its colour, and goes nowhere.
    const button = within(message).getByText('Verify my account')
    expect(button).toHaveClass('sim-button')
    expect(message.style.getPropertyValue('--brand')).toBe('#002991')
    expect(message.style.getPropertyValue('--on-brand')).toBe('#FFFFFF')
    expect(container.querySelector('a, button, input, form')).toBeNull()
    // PhishAI's own line still says where the link goes.
    expect(within(email).getByText('Link goes to')).toBeInTheDocument()
  })

  it('shows a company with no icon as a wordmark, and never draws a stand in logo', () => {
    renderScenario(emailScenario)
    const email = screen.getByRole('article', { name: /^Email:/ })
    expect(email.querySelector('svg[data-logo]')).toBeNull()
    expect(within(email).getByText('Northwind Bank', { selector: '.sim-wordmark' })).toBeInTheDocument()
  })

  it('shows the caller as a phone does, with the company picture named for assistive technology', () => {
    renderScenario(shipped('demo-voice-02'))
    const call = screen.getByRole('article', { name: /^Incoming call from/ })
    const picture = within(call).getByRole('img', { name: 'Apple' })
    expect(picture.querySelector('svg[data-logo="apple"] path')).not.toBeNull()
    expect(within(call).getByText('Incoming call')).toBeInTheDocument()
  })

  it('names the page in a browser tab with the site icon, above the address bar', () => {
    renderScenario(shipped('demo-web-01'))
    const page = screen.getByRole('article', { name: 'Website: Sign in to Netflix' })
    expect(within(page).getByText('Tab:')).toHaveClass('sr-only')
    expect(within(page).getByText('Netflix', { selector: 'span:not(.sr-only):not(.sim-name)' })).toBeInTheDocument()
    expect(page.querySelectorAll('svg[data-logo="netflix"] path')).toHaveLength(2)
    expect(within(page).getByText('Sign In')).toHaveClass('sim-button')
  })

  it('marks red flags inside the branded parts: the button, the tab and the sign in card', () => {
    const paypal = shipped('demo-email-01') as EmailScenario
    const { container, unmount } = renderScenario(paypal, ['Verify my account'])
    expect(container.querySelector('.sim-button mark[data-flag="1"]')).toHaveTextContent('Verify my account')
    unmount()
    const netflix = shipped('demo-web-01') as WebScenario
    const page = renderScenario(netflix, ['Netflix', 'Sign In', 'within 15 minutes'])
    const marks = [...page.container.querySelectorAll('mark')].map((mark) => [mark.textContent, mark.dataset['flag']])
    expect(marks).toContainEqual(['Netflix', '1'])
    expect(marks).toContainEqual(['Sign In', '2'])
    expect(marks).toContainEqual(['within 15 minutes', '3'])
  })

  it('draws a phishing and a legitimate email about one company the same way, apart from their words', () => {
    const phishing = shipped('demo-email-01') as EmailScenario
    const legitimate: EmailScenario = {
      ...phishing,
      id: 'demo-email-legit',
      content: {
        fromName: 'PayPal',
        fromAddress: 'service@paypal.com',
        subject: 'Your receipt',
        body: 'You sent $24.10 to a friend.',
        linkText: 'View activity',
        linkUrl: 'https://www.paypal.com/activity',
      },
    }
    const look = (scenario: Scenario) => {
      const { container, unmount } = renderScenario(scenario)
      const message = container.querySelector('[data-sim]')
      const shape = {
        message: message?.getAttribute('style'),
        messageClass: message?.className,
        band: container.querySelector('.sim-ground')?.outerHTML,
        badge: container.querySelector('.sim-badge')?.outerHTML,
        button: [container.querySelector('.sim-button')?.className, container.querySelector('.sim-button')?.getAttribute('style')],
      }
      unmount()
      return shape
    }
    expect(look(legitimate)).toEqual(look(phishing))
  })
})

