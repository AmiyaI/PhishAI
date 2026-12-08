import { render, screen, within } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import demoPool from '../../../backend/src/phishai/data/demo_scenarios.json'
import organizationsFixture from '../../../backend/tests/fixtures/organizations.json'
import type { EmailScenario, Scenario, WebScenario } from '../api/types.ts'
import { SHIPPED_AUDIO_URL, SHIPPED_DEMO_AUDIO_URL, callScenario, emailScenario, voiceScenario, webScenario } from '../test/fixtures.ts'
import { organizationsById, served, type StoredScenario } from '../test/served.ts'
import { CHANNEL_NOTES } from './labels.ts'
import { ScenarioView } from './ScenarioView.tsx'
import { appliedStyle } from '../test/appliedStyle.ts'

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
    expect(within(email).getByText('Chase Security')).toBeInTheDocument()
    expect(within(email).getByText('alerts@chase-secure-signin.test')).toBeInTheDocument()
    expect(within(email).getByText(/We blocked a sign in attempt/)).toBeInTheDocument()
    expect(within(email).getByText('Confirm my account')).toBeInTheDocument()
    expect(within(email).getByText('http://chase.com.verify-session.test/login')).toBeInTheDocument()
    expect(container.querySelector('a')).toBeNull()
    expect(screen.queryByRole('link')).toBeNull()
  })

  it('renders a call with the caller and a transcript', () => {
    renderScenario(voiceScenario)
    const call = screen.getByRole('article', { name: 'Phone call from +1 555 0100' })
    expect(within(call).getByText('Fraud team, Chase')).toBeInTheDocument()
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
    expect(screen.getByRole('article', { name: 'Phone call from +1 555 0100' })).toBeInTheDocument()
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
    const page = screen.getByRole('article', { name: 'Website: ADP sign in' })
    expect(within(page).getByText('https://adp.com.payroll-session.test/login')).toBeInTheDocument()
    expect(within(page).getByText('Work email')).toBeInTheDocument()
    expect(within(page).getByText('Password')).toBeInTheDocument()
    expect(within(page).getByText('Sign in')).toBeInTheDocument()
    expect(within(page).getByText(/Your session expired/)).toBeInTheDocument()
    expect(container.querySelector('form, input, button, a, textarea, select')).toBeNull()
  })

  it('highlights evidence inside the scenario text', () => {
    const { container } = renderScenario(emailScenario, [
      'chase-secure-signin.test',
      'within 24 hours or your account will be suspended',
    ])
    const marks = [...container.querySelectorAll('mark')]
    expect(marks.map((mark) => mark.textContent)).toEqual([
      'chase-secure-signin.test',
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
    // The logo, drawn from its path, beside the company name, inside the message.
    expect(message.querySelector('svg[data-logo="paypal"] path')).not.toBeNull()
    expect(within(message).getByText('PayPal')).toBeInTheDocument()
    // The link text is a picture of the company's button, in its colour, and goes nowhere.
    const button = within(message).getByText('Verify my account')
    expect(button).toHaveClass('sim-button')
    expect(appliedStyle(message).getPropertyValue('--button-fill')).toBe('#002991')
    expect(appliedStyle(message).getPropertyValue('--button-label')).toBe('#FFFFFF')
    expect(container.querySelector('a, button, input, form')).toBeNull()
    // PhishAI's own line still says where the link goes.
    expect(within(email).getByText('Link goes to')).toBeInTheDocument()
  })

  it('gives every email the neutral sender picture of an unverified sender, never the company logo', () => {
    // A mail app shows a brand's logo only for a sender whose domain proves it (BIMI). A
    // logo beside a lookalike address would teach the wrong cue, so no email gets one there.
    const phishing = shipped('demo-email-01')
    for (const scenario of [phishing, emailScenario]) {
      const { unmount } = renderScenario(scenario)
      const header = screen.getByRole('article', { name: /^Email:/ }).querySelector('header')
      const avatar = header?.querySelector('[data-sender-avatar]')
      expect(avatar).toHaveAttribute('aria-hidden')
      expect(avatar).toHaveTextContent(scenario.type === 'email' ? (scenario.content.fromName[0] ?? '') : '')
      expect(header?.querySelector('svg[data-logo], .sim-badge')).toBeNull()
      unmount()
    }
  })

  it('shows a company with no icon as a wordmark, and never draws a stand in logo', () => {
    const microsoft = { ...emailScenario, organization: { id: 'microsoft', name: 'Microsoft', logo: null, color: '#0078D4' } }
    renderScenario(microsoft)
    const email = screen.getByRole('article', { name: /^Email:/ })
    expect(email.querySelector('svg[data-logo]')).toBeNull()
    expect(within(email).getByText('Microsoft', { selector: '.sim-band-logo[data-wordmark]' })).toBeInTheDocument()
  })

  it('shows the caller as a phone does, with the company picture named for assistive technology', () => {
    renderScenario(shipped('demo-voice-02'))
    const call = screen.getByRole('article', { name: /^Phone call from/ })
    const picture = within(call).getByRole('img', { name: 'Apple' })
    expect(picture.querySelector('svg[data-logo="apple"] path')).not.toBeNull()
    expect(within(call).getByText('Phone call')).toBeInTheDocument()
  })

  it('names the page in a browser tab with the site icon and its page title, above the address bar', () => {
    renderScenario(shipped('demo-web-01'))
    const page = screen.getByRole('article', { name: 'Website: Sign in to Netflix' })
    const tab = within(page).getByText('Tab:')
    expect(tab).toHaveClass('sr-only')
    // A real tab shows the page's title, not the company's name on its own.
    expect(tab.nextElementSibling).toHaveTextContent(/^Sign in to Netflix$/)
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

  it('draws a company with its own presentation as its sign in page looks: Netflix is dark, with its red button', () => {
    renderScenario(shipped('demo-web-01'))
    const page = screen.getByRole('article', { name: 'Website: Sign in to Netflix' })
    const message = page.querySelector('[data-sim="web"]')
    if (!(message instanceof HTMLElement)) throw new Error('The page has no simulated message.')
    expect(message.dataset['page']).toBe('dark')
    expect(appliedStyle(message).getPropertyValue('--button-fill')).toBe('#E50914')
    expect(appliedStyle(message).getPropertyValue('--button-label')).toBe('#FFFFFF')
    const band = message.querySelector('.sim-band')
    expect(band instanceof HTMLElement && appliedStyle(band).getPropertyValue('--band-ground')).toBe('#000000')
    // Its emails stay light.
    const { container } = renderScenario({ ...emailScenario, organization: shipped('demo-web-01').organization })
    expect(container.querySelector('[data-sim="email"]')?.getAttribute('data-page')).toBe('light')
  })

  it('gives a company with no icon the neutral mark a browser or phone shows, never an invented one', () => {
    const amazon = { id: 'amazon', name: 'Amazon', logo: null, color: '#FF9900' }
    const { unmount } = renderScenario({ ...webScenario, organization: amazon })
    const tab = screen.getByRole('article', { name: /^Website:/ }).querySelector('[data-neutral]')
    expect(tab).not.toBeNull()
    expect(tab).not.toHaveTextContent(/./)
    unmount()
    renderScenario({ ...voiceScenario, organization: amazon })
    const picture = screen.getByRole('img', { name: 'Amazon' })
    expect(picture).toHaveAttribute('data-neutral')
    expect(picture).not.toHaveTextContent(/./)
  })

  it('gives a caller with a wide wordmark a wide picture, so the wordmark stays legible', () => {
    renderScenario({ ...voiceScenario, organization: { id: 'dhl', name: 'DHL', logo: 'dhl', color: '#FFCC00' } })
    const picture = screen.getByRole('img', { name: 'DHL' })
    expect(picture).toHaveClass('w-40')
    expect(picture.querySelector('svg[data-logo="dhl"]')).toHaveClass('w-32')
  })

  it('says with every call result that caller ID proves nothing', () => {
    expect(CHANNEL_NOTES.voice).toMatch(/^Caller ID proves nothing\./)
    expect(CHANNEL_NOTES.email).toBeUndefined()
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
        band: container.querySelector('.sim-band')?.outerHTML,
        badge: container.querySelector('.sim-badge')?.outerHTML,
        button: [container.querySelector('.sim-button')?.className, container.querySelector('.sim-button')?.getAttribute('style')],
      }
      unmount()
      return shape
    }
    expect(look(legitimate)).toEqual(look(phishing))
  })
})

