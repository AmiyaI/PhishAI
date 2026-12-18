import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { legitimateResult, missedResult, phishingResult } from '../test/fixtures.ts'
import { claimArrival } from '../components/focusHandoff.ts'
import { ResultPanel } from './ResultPanel.tsx'
import { VerdictButtons } from './VerdictButtons.tsx'

describe('ResultPanel', () => {
  it('shows a correct answer with numbered red flags, evidence and the explanation', () => {
    render(<ResultPanel focusClaim={claimArrival()} channel="email" result={phishingResult} nextLabel="Next scenario" onNext={vi.fn()} />)
    const heading = screen.getByRole('heading', { name: 'Correct' })
    expect(heading).toHaveFocus()
    expect(screen.getByText(/This was phishing\./)).toHaveTextContent('You answered phishing. This was phishing.')
    const flags = within(screen.getByRole('list', { name: 'Red flags' })).getAllByRole('listitem')
    expect(flags).toHaveLength(2)
    expect(flags[0]).toHaveTextContent('1Lookalike domainchase-secure-signin.test')
    expect(flags[1]).toHaveTextContent('Urgency or threat')
    expect(screen.getByText(phishingResult.explanation)).toBeInTheDocument()
  })

  it('names a red flag category this build does not know generically', () => {
    const result = { ...phishingResult, redFlags: [{ category: 'quishing_code', evidence: 'Scan the code' }] }
    render(<ResultPanel focusClaim={claimArrival()} channel="email" result={result} nextLabel="Next scenario" onNext={vi.fn()} />)
    const [flag] = within(screen.getByRole('list', { name: 'Red flags' })).getAllByRole('listitem')
    expect(flag).toHaveTextContent('1Other warning signScan the code')
  })

  it('shows a missed answer as a colleague would: what it was, the warning signs marked, the explanation first, no red', () => {
    const { container } = render(<ResultPanel focusClaim={claimArrival()} channel="email" result={missedResult} nextLabel="Next scenario" onNext={vi.fn()} />)
    expect(screen.getByRole('heading', { name: 'Not quite' })).toBeInTheDocument()
    expect(screen.getByText(/This one was phishing\./)).toHaveTextContent('This one was phishing. Its warning signs are marked in the message.')
    // The explanation leads, before the red flags.
    const explanation = screen.getByText(missedResult.explanation)
    const flags = screen.getByRole('list', { name: 'Red flags' })
    expect(explanation.compareDocumentPosition(flags) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    // No error colour anywhere on a miss: it is not an error.
    expect(container.querySelector('.text-danger, .bg-danger, .border-danger')).toBeNull()
  })

  it('tells a learner who flagged a real message that checking was sensible', () => {
    render(<ResultPanel focusClaim={claimArrival()} channel="email" result={{ ...legitimateResult, verdict: 'phishing', correct: false }} nextLabel="Next scenario" onNext={vi.fn()} />)
    expect(screen.getByRole('heading', { name: 'Not quite' })).toBeInTheDocument()
    expect(screen.getByText(/This one was legitimate\./)).toHaveTextContent('This one was legitimate. Checking was sensible. Here is what made it safe.')
  })

  it('keeps the explanation after the red flags for a right answer', () => {
    render(<ResultPanel focusClaim={claimArrival()} channel="email" result={phishingResult} nextLabel="Next scenario" onNext={vi.fn()} />)
    const explanation = screen.getByText(phishingResult.explanation)
    const flags = screen.getByRole('list', { name: 'Red flags' })
    expect(flags.compareDocumentPosition(explanation) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
  })

  it('explains a legitimate message that has no red flags', () => {
    render(<ResultPanel focusClaim={claimArrival()} channel="email" result={legitimateResult} nextLabel="Next scenario" onNext={vi.fn()} />)
    expect(screen.getByText(/This one was legitimate\./)).toHaveTextContent('You answered legitimate. This one was legitimate.')
    expect(screen.queryByRole('list', { name: 'Red flags' })).toBeNull()
    expect(screen.getByText('No red flags. Nothing here asks for more than it should.')).toBeInTheDocument()
  })

  it('shows the recorded verdict when it differs from the answer just sent', () => {
    // A repeat submission returns the first result: the learner said legitimate first, phishing now.
    render(<ResultPanel focusClaim={claimArrival()} channel="email" result={missedResult} submitted="phishing" nextLabel="Next scenario" onNext={vi.fn()} />)
    expect(screen.getByText(/This one was phishing\./)).toHaveTextContent('You answered legitimate. This one was phishing.')
    expect(
      screen.getByText('You already answered this scenario. Only your first answer counts, so that is the one shown and recorded.'),
    ).toBeInTheDocument()
  })

  it('adds no note when the recorded verdict is the answer just sent', () => {
    render(<ResultPanel focusClaim={claimArrival()} channel="email" result={phishingResult} submitted="phishing" nextLabel="Next scenario" onNext={vi.fn()} />)
    expect(screen.queryByText(/You already answered this scenario/)).toBeNull()
  })

  it('moves on when the next button is pressed', async () => {
    const onNext = vi.fn()
    render(<ResultPanel focusClaim={claimArrival()} channel="email" result={phishingResult} nextLabel="See your score" onNext={onNext} />)
    await userEvent.click(screen.getByRole('button', { name: 'See your score' }))
    expect(onNext).toHaveBeenCalledOnce()
  })
})

describe('VerdictButtons', () => {
  it('sends the chosen verdict', async () => {
    const onAnswer = vi.fn()
    render(<VerdictButtons onAnswer={onAnswer} pending={null} />)
    await userEvent.click(screen.getByRole('button', { name: 'Phishing' }))
    await userEvent.click(screen.getByRole('button', { name: 'Legitimate' }))
    // Each press also takes a press claim for its feedback (focusHandoff.ts).
    expect(onAnswer.mock.calls).toEqual([
      ['phishing', expect.objectContaining({ kind: 'press', presses: expect.any(Number) as number })],
      ['legitimate', expect.objectContaining({ kind: 'press', presses: expect.any(Number) as number })],
    ])
  })

  it('locks both buttons without taking focus away, and marks the pending one busy while grading', async () => {
    const onAnswer = vi.fn()
    render(<VerdictButtons onAnswer={onAnswer} pending="legitimate" />)
    const legit = screen.getByRole('button', { name: 'Legitimate' })
    legit.focus()
    expect(legit).toHaveAttribute('aria-busy', 'true')
    expect(legit).toHaveAttribute('aria-disabled', 'true')
    expect(screen.getByRole('button', { name: 'Phishing' })).toHaveAttribute('aria-disabled', 'true')
    expect(legit).toHaveFocus()
    await userEvent.click(screen.getByRole('button', { name: 'Phishing' }))
    expect(onAnswer).not.toHaveBeenCalled()
  })

  it('reminds after every call that caller ID proves nothing, whatever the answer', () => {
    for (const result of [phishingResult, legitimateResult]) {
      const { unmount } = render(<ResultPanel focusClaim={claimArrival()} channel="voice" result={result} nextLabel="Next scenario" onNext={vi.fn()} />)
      expect(screen.getByText(/^Caller ID proves nothing\./)).toBeInTheDocument()
      unmount()
    }
    render(<ResultPanel focusClaim={claimArrival()} channel="email" result={phishingResult} nextLabel="Next scenario" onNext={vi.fn()} />)
    expect(screen.queryByText(/Caller ID/)).toBeNull()
  })
})
