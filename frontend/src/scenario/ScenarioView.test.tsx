import { render, screen, within } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import type { Scenario } from '../api/types.ts'
import { SHIPPED_AUDIO_URL, SHIPPED_DEMO_AUDIO_URL, callScenario, emailScenario, voiceScenario, webScenario } from '../test/fixtures.ts'
import { ScenarioView } from './ScenarioView.tsx'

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
})
