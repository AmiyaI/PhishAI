import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { HttpResponse, http } from 'msw/http'
import { describe, expect, it } from 'vitest'
import { createFakeAuth } from '../../test/fakeAuth.ts'
import { API_URL } from '../../test/fixtures.ts'
import { regularLearner, reviewItems, reviewResult } from '../../test/progression.ts'
import { renderApp } from '../../test/render.tsx'
import { problem, server } from '../../test/server.ts'

function openReview() {
  return renderApp('/app/review', { auth: createFakeAuth({ signedIn: true }) })
}

async function answer(name: 'Phishing' | 'Legitimate') {
  await userEvent.click(await screen.findByRole('button', { name }))
}

describe('review page', () => {
  it('shows the count, the XP rule and the newest missed message first', async () => {
    openReview()
    expect(await screen.findByText(/to review\./)).toHaveTextContent('2 to review. Each right answer earns 5 XP, for 3 more today.')
    expect(screen.getByText('Missed on November 23')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Phishing' })).toBeInTheDocument()
  })

  it('says today’s review XP is earned when none is left', async () => {
    server.use(
      http.get(`${API_URL}/v1/me/progression`, () =>
        HttpResponse.json({ ...regularLearner, today: { reviewXpLeft: 0, analysisXpLeft: 2 } }),
      ),
    )
    openReview()
    expect(await screen.findByText(/You have earned today’s review XP/)).toBeInTheDocument()
  })

  it('refreshes the list after a right answer, so it leaves the list', async () => {
    let answered = false
    let reads = 0
    server.use(
      http.get(`${API_URL}/v1/me/reviews`, () => {
        reads++
        return HttpResponse.json({ items: answered ? reviewItems.slice(1) : reviewItems })
      }),
      http.post(`${API_URL}/v1/me/reviews/:itemId/answer`, () => {
        answered = true
        return HttpResponse.json(reviewResult('call', 'phishing'))
      }),
    )
    openReview()
    await answer('Phishing')
    expect(await screen.findByRole('region', { name: 'Correct' })).toBeInTheDocument()
    await waitFor(() => {
      expect(reads).toBe(2)
    })
    await waitFor(() => {
      expect(screen.getByText(/to review\./)).toHaveTextContent(/^1 to review\./)
    })
  })

  it('shows the result with the award, then the next message', async () => {
    openReview()
    await answer('Phishing')
    const result = await screen.findByRole('region', { name: 'Correct' })
    expect(within(result).getByText('+5 XP')).toBeInTheDocument()
    await userEvent.click(within(result).getByRole('button', { name: 'Next message' }))
    expect(await screen.findByText('Missed on November 22')).toBeInTheDocument()
  })

  it('keeps a wrong answer from coming back this visit and ends calmly', async () => {
    openReview()
    await answer('Legitimate')
    const wrong = await screen.findByRole('region', { name: 'Not quite' })
    expect(within(wrong).queryByText(/XP/)).not.toBeInTheDocument()
    await userEvent.click(within(wrong).getByRole('button', { name: 'Next message' }))
    await answer('Legitimate')
    await userEvent.click(await within(await screen.findByRole('region', { name: 'Not quite' })).findByRole('button', { name: 'Done' }))
    expect(await screen.findByText('You went through your list. The ones you missed stay here for next time.')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Start a round' })).toHaveAttribute('href', '/app/round')
    expect(screen.getByRole('link', { name: 'Back to Home' })).toHaveAttribute('href', '/app')
  })

  it('names a level reached', async () => {
    server.use(
      http.post(`${API_URL}/v1/me/reviews/:itemId/answer`, () =>
        HttpResponse.json({ ...reviewResult('call', 'phishing'), levelsGained: [4] }),
      ),
    )
    openReview()
    await answer('Phishing')
    expect(await screen.findByText('Level 4 reached.', { selector: 'p.title-4' })).toBeInTheDocument()
  })

  it('shows a composed empty state', async () => {
    server.use(http.get(`${API_URL}/v1/me/reviews`, () => HttpResponse.json({ items: [] })))
    openReview()
    expect(await screen.findByText(/Nothing to review/)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Back to Home' })).toBeInTheDocument()
  })

  it('offers to try again when the list does not load', async () => {
    server.use(http.get(`${API_URL}/v1/me/reviews`, () => problem(500, 'internal_error')))
    openReview()
    expect(await screen.findByRole('alert')).toHaveTextContent('Your review list did not load')
    server.resetHandlers()
    await userEvent.click(screen.getByRole('button', { name: 'Try again' }))
    expect(await screen.findByRole('button', { name: 'Phishing' })).toBeInTheDocument()
  })

  it('shows the retry wait when the service is busy, and lets you answer again', async () => {
    server.use(
      http.post(`${API_URL}/v1/me/reviews/:itemId/answer`, () => problem(503, 'service_unavailable', {}, { 'Retry-After': '2' })),
    )
    openReview()
    await answer('Phishing')
    expect(await screen.findByRole('alert')).toHaveTextContent('PhishAI is busy right now and nothing was saved. Try again in 2 seconds.')
    expect(screen.getByRole('button', { name: 'Phishing' })).toBeEnabled()
  })

  it('moves on when the message is no longer in the list (404)', async () => {
    server.use(http.post(`${API_URL}/v1/me/reviews/:itemId/answer`, () => problem(404, 'not_found')))
    openReview()
    await answer('Phishing')
    expect(await screen.findByText('Missed on November 22')).toBeInTheDocument()
    expect(screen.getByText('The message before this one is no longer in your list.')).toBeInTheDocument()
  })
})
