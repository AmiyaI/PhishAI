import { render, screen, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import type { Scenario } from '../api/types.ts'
import { callScenario, emailScenario, voiceScenario, webScenario } from '../test/fixtures.ts'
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

  it('renders a call with the caller, a transcript and an audio player', () => {
    const { container } = renderScenario(voiceScenario)
    const call = screen.getByRole('article', { name: 'Incoming call from +1 555 0100' })
    expect(within(call).getByText('Fraud team, Northwind Bank')).toBeInTheDocument()
    expect(within(call).getByText(/six digit code/)).toBeInTheDocument()
    const audio = container.querySelector('audio')
    expect(audio).not.toBeNull()
    expect(audio?.getAttribute('src')).toBe('/voiceovers/voice-1.mp3')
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
    const content = emailScenario.content
    if (!('subject' in content)) throw new Error('fixture is not an email')
    const { container } = renderScenario({ ...emailScenario, content: { ...content, body: '<img src=x onerror="alert(1)"> Hello' } })
    expect(container.querySelector('img')).toBeNull()
    expect(screen.getByText(/<img src=x onerror="alert\(1\)"> Hello/)).toBeInTheDocument()
  })
})
