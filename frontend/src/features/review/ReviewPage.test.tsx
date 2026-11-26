import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { HttpResponse, http } from 'msw/http'
import { describe, expect, it } from 'vitest'
import { deferred } from '../../test/deferred.ts'
import { createFakeAuth, TEST_USER } from '../../test/fakeAuth.ts'
import { API_URL } from '../../test/fixtures.ts'
import { queryKeys } from '../../api/queryKeys.ts'
import type { ReviewItem } from '../../api/types.ts'
import { regularLearner, reviewItems, reviewResult } from '../../test/progression.ts'
import { renderApp } from '../../test/render.tsx'
import { problem, server } from '../../test/server.ts'
import { REVIEW_ANSWER_UNCONFIRMED } from '../../progression/copy.ts'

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

  it('says what a retry does when the outcome is unknown, for a request that names no attempt', async () => {
    // The site sends no attempt number for a review, so the API grades a retry as the next
    // attempt: a recorded right answer is returned as recorded, and after a recorded wrong
    // one the retry is another try (api/openapi.yaml, answerReviewItem; the backend's
    // test_an_unnumbered_retry_keeps_a_right_review_and_counts_one_after_a_wrong_one). The
    // words must say exactly that, so they change with the request.
    const sent: unknown[] = []
    server.use(
      http.post(`${API_URL}/v1/me/reviews/:itemId/answer`, async ({ request }) => {
        sent.push(await request.json())
        return problem(500, 'internal_error')
      }),
    )
    openReview()
    await answer('Phishing')
    expect(await screen.findByRole('alert')).toHaveTextContent(REVIEW_ANSWER_UNCONFIRMED)
    expect(sent).toEqual([{ verdict: 'phishing' }])
    expect(REVIEW_ANSWER_UNCONFIRMED).toBe(
      'PhishAI could not confirm your answer. Answer again: if a right answer was recorded, it is kept, and if a wrong one was, your new answer counts as another try.',
    )
    expect(screen.getByRole('button', { name: 'Phishing' })).toBeEnabled()
  })

  it('moves on when the message is no longer in the list (404)', async () => {
    server.use(http.post(`${API_URL}/v1/me/reviews/:itemId/answer`, () => problem(404, 'not_found')))
    openReview()
    await answer('Phishing')
    expect(await screen.findByText('Missed on November 22')).toBeInTheDocument()
    expect(screen.getByText('The message before this one is no longer in your list.')).toBeInTheDocument()
  })

  describe('focus', () => {
    it('moves to the next message’s heading, which names the message', async () => {
      openReview()
      await answer('Phishing')
      const result = await screen.findByRole('region', { name: 'Correct' })
      await userEvent.click(within(result).getByRole('button', { name: 'Next message' }))
      expect(await screen.findByRole('heading', { level: 2, name: 'Missed on November 22' })).toHaveFocus()
    })

    it('moves to the closing message when the list ends', async () => {
      openReview()
      await answer('Legitimate')
      await userEvent.click(within(await screen.findByRole('region', { name: 'Not quite' })).getByRole('button', { name: 'Next message' }))
      await answer('Legitimate')
      await userEvent.click(await within(await screen.findByRole('region', { name: 'Not quite' })).findByRole('button', { name: 'Done' }))
      expect(await screen.findByRole('heading', { level: 2, name: /You went through your list/ })).toHaveFocus()
    })

    it('moves to the next message when the answered one had left the list (404)', async () => {
      server.use(http.post(`${API_URL}/v1/me/reviews/:itemId/answer`, () => problem(404, 'not_found')))
      openReview()
      await answer('Phishing')
      expect(await screen.findByRole('heading', { level: 2, name: 'Missed on November 22' })).toHaveFocus()
    })

    function moveFocusAway(): HTMLElement {
      const [link] = screen.getAllByRole('link', { name: 'Progress' })
      if (!link) throw new Error('No Progress link.')
      link.focus()
      return link
    }

    it.each([
      ['the result', () => HttpResponse.json(reviewResult('call', 'phishing'))],
      ['a refusal that moves to the next message (404)', () => problem(404, 'not_found')],
    ])('is not taken back by %s when the learner moved on while it was on its way', async (_, reply) => {
      const gate = deferred()
      server.use(
        http.post(`${API_URL}/v1/me/reviews/:itemId/answer`, async () => {
          await gate.promise
          return reply()
        }),
      )
      openReview()
      await answer('Phishing')
      const moved = moveFocusAway()
      gate.release()
      await waitFor(() => {
        expect(screen.queryByRole('button', { name: 'Phishing', busy: true })).toBeNull()
      })
      await new Promise((resolve) => setTimeout(resolve, 50))
      expect(document.activeElement).toBe(moved)
    })
  })

  it('is not taken by a refusal when the learner tabbed away and back to the button they pressed', async () => {
    const gate = deferred()
    server.use(
      http.post(`${API_URL}/v1/me/reviews/:itemId/answer`, async () => {
        await gate.promise
        return problem(404, 'not_found')
      }),
    )
    openReview()
    await answer('Phishing')
    const pressed = screen.getByRole('button', { name: 'Phishing' })
    await userEvent.tab()
    await userEvent.tab({ shift: true })
    expect(document.activeElement).toBe(pressed)
    gate.release()
    await waitFor(() => {
      expect(screen.queryByRole('button', { name: 'Phishing', busy: true })).toBeNull()
    })
    await new Promise((resolve) => setTimeout(resolve, 50))
    expect(document.activeElement).toBe(pressed)
  })

  it('says the verdict once, from the outcome’s heading, and keeps the live region for the award', async () => {
    openReview()
    await answer('Phishing')
    const result = await screen.findByRole('region', { name: 'Correct' })
    expect(within(result).getByRole('heading', { level: 2, name: 'Correct' })).toHaveFocus()
    const live = screen.getAllByRole('status').filter((element) => element.getAttribute('aria-live') === 'polite' && element.classList.contains('sr-only'))
    expect(live.filter((element) => element.textContent === '+5 XP.')).toHaveLength(1)
    // The heading took focus, so no live region says the verdict a second time.
    for (const element of live) expect(element.textContent).not.toMatch(/Correct|Not quite/)
  })

  it('refreshes XP even when the list moved on before the answer came back', async () => {
    const gate = deferred()
    let listed: ReviewItem[] = reviewItems
    let progressionReads = 0
    server.use(
      http.get(`${API_URL}/v1/me/reviews`, () => HttpResponse.json({ items: listed })),
      http.get(`${API_URL}/v1/me/progression`, () => {
        progressionReads += 1
        return HttpResponse.json(regularLearner)
      }),
      http.post(`${API_URL}/v1/me/reviews/:itemId/answer`, async () => {
        await gate.promise
        return HttpResponse.json(reviewResult('call', 'phishing'))
      }),
    )
    const { queryClient } = openReview()
    await answer('Phishing')
    await waitFor(() => {
      expect(progressionReads).toBe(1)
    })
    // The message leaves the list while its answer is on the way (answered right on another device).
    listed = reviewItems.slice(1)
    await queryClient.invalidateQueries({ queryKey: queryKeys.reviews(TEST_USER.userId) })
    expect(await screen.findByText('Missed on November 22')).toBeInTheDocument()

    gate.release()
    await waitFor(() => {
      expect(progressionReads).toBe(2)
    })
  })
})
