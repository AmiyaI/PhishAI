import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { legitimateResult, missedResult, phishingResult } from '../test/fixtures.ts'
import { ResultPanel } from './ResultPanel.tsx'
import { VerdictButtons } from './VerdictButtons.tsx'

describe('ResultPanel', () => {
  it('shows a correct answer with numbered red flags, evidence and the explanation', () => {
    render(<ResultPanel result={phishingResult} nextLabel="Next scenario" onNext={vi.fn()} />)
    const heading = screen.getByRole('heading', { name: 'Correct' })
    expect(heading).toHaveFocus()
    expect(screen.getByText(/This was phishing\./)).toHaveTextContent('You answered phishing. This was phishing.')
    const flags = within(screen.getByRole('list', { name: 'Red flags' })).getAllByRole('listitem')
    expect(flags).toHaveLength(2)
    expect(flags[0]).toHaveTextContent('1Lookalike domainnorthwind-bank-secure.example')
    expect(flags[1]).toHaveTextContent('Urgency or threat')
    expect(screen.getByText(phishingResult.explanation)).toBeInTheDocument()
  })

  it('shows a missed answer', () => {
    render(<ResultPanel result={missedResult} nextLabel="Next scenario" onNext={vi.fn()} />)
    expect(screen.getByRole('heading', { name: 'Not quite' })).toBeInTheDocument()
    expect(screen.getByText(/This was phishing\./)).toHaveTextContent('You answered legitimate. This was phishing.')
  })

  it('explains a legitimate message that has no red flags', () => {
    render(<ResultPanel result={legitimateResult} nextLabel="Next scenario" onNext={vi.fn()} />)
    expect(screen.getByText(/This one was legitimate\./)).toHaveTextContent('You answered legitimate. This one was legitimate.')
    expect(screen.queryByRole('list', { name: 'Red flags' })).toBeNull()
    expect(screen.getByText('No red flags. Nothing here asks for more than it should.')).toBeInTheDocument()
  })

  it('shows the recorded verdict when it differs from the answer just sent', () => {
    // A repeat submission returns the first result: the learner said legitimate first, phishing now.
    render(<ResultPanel result={missedResult} submitted="phishing" nextLabel="Next scenario" onNext={vi.fn()} />)
    expect(screen.getByText(/This was phishing\./)).toHaveTextContent('You answered legitimate.')
    expect(
      screen.getByText('You already answered this scenario. Only your first answer counts, so that is the one shown and recorded.'),
    ).toBeInTheDocument()
  })

  it('adds no note when the recorded verdict is the answer just sent', () => {
    render(<ResultPanel result={phishingResult} submitted="phishing" nextLabel="Next scenario" onNext={vi.fn()} />)
    expect(screen.queryByText(/You already answered this scenario/)).toBeNull()
  })

  it('moves on when the next button is pressed', async () => {
    const onNext = vi.fn()
    render(<ResultPanel result={phishingResult} nextLabel="See your score" onNext={onNext} />)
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
    expect(onAnswer.mock.calls).toEqual([['phishing'], ['legitimate']])
  })

  it('disables both buttons and marks the pending one busy while grading', () => {
    render(<VerdictButtons onAnswer={vi.fn()} pending="legitimate" />)
    const legit = screen.getByRole('button', { name: 'Legitimate' })
    expect(legit).toHaveAttribute('aria-busy', 'true')
    expect(legit).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Phishing' })).toBeDisabled()
  })
})
