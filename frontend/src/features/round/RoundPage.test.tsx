import { act, fireEvent, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { onlineManager } from '@tanstack/react-query'
import { HttpResponse, http } from 'msw/http'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { queryKeys } from '../../api/queryKeys.ts'
import { AuthError } from '../../auth/errors.ts'
import type { Round, RoundSummary, Scenario, Verdict } from '../../api/types.ts'
import { deferred } from '../../test/deferred.ts'
import { accessTokenFor, createFakeAuth, TEST_USER } from '../../test/fakeAuth.ts'
import { API_URL } from '../../test/fixtures.ts'
import { FIRST_PLANNED, PLANNED, ROUND_ID, asItemResult, gradedAnswer, outOfPractice, plannedDifficulty, preparingPractice, regularLearner, roundWith, summaryOf, withLevelUp } from '../../test/progression.ts'
import { renderApp } from '../../test/render.tsx'
import { formatAward, formatXp } from '../../progression/levels.ts'
import { answersXp } from './roundState.ts'
import { soundKeys } from '../../reward/sound/soundStore.ts'
import { gatewayError, problem, quotaExceeded, server } from '../../test/server.ts'

/** The synthesiser, as the round plays it: which step, how far up (sound/engine.ts). */
const soundEngine = vi.hoisted(() => ({ play: vi.fn(), stop: vi.fn() }))
vi.mock('../../reward/sound/engine.ts', async (original) => ({ ...(await original<typeof import('../../reward/sound/engine.ts')>()), createEngine: () => soundEngine }))

type Calls = { starts: { roundId: string; timeZone: string }[]; answers: { itemId: string; verdict: Verdict }[]; completions: number; fills: number; audio: string[] }

/**
 * A round on the server for one test: getCurrentRound, startRound, answerRoundItem and
 * completeRound share it, so answers persist and a reload resumes where it stood.
 */
/** A fake API serving `open`; it grades each item as `planned` holds it (its answer, and its difficulty, which its answer tells). */
function roundServer({ open = null, summary = summaryOf({ xpBefore: regularLearner.totalXp }), planned: plan = PLANNED }: { open?: Round | null; summary?: RoundSummary; planned?: typeof PLANNED } = {}) {
  let round = open
  const calls: Calls = { starts: [], answers: [], completions: 0, fills: 0, audio: [] }
  server.use(
    http.get(`${API_URL}/v1/rounds/current`, () => (round ? HttpResponse.json(round) : problem(404, 'not_found'))),
    http.post(`${API_URL}/v1/rounds`, async ({ request }) => {
      const body = (await request.json()) as { roundId: string; timeZone: string }
      calls.starts.push(body)
      round = { ...roundWith(), id: body.roundId }
      return HttpResponse.json({ round }, { status: 201 })
    }),
    http.post(`${API_URL}/v1/rounds/:roundId/items/:itemId/answer`, async ({ params, request }) => {
      const { verdict } = (await request.json()) as { verdict: Verdict }
      const itemId = String(params['itemId'])
      calls.answers.push({ itemId, verdict })
      const index = round?.items.findIndex((item) => item.scenario.id === itemId) ?? -1
      const planned = plan[index]
      if (!round || !planned) return problem(404, 'not_found')
      const result = gradedAnswer(planned, verdict, regularLearner.totalXp)
      round = { ...round, items: round.items.map((item, at) => (at === index ? { ...item, result: asItemResult(result) } : item)) }
      return HttpResponse.json(result)
    }),
    http.post(`${API_URL}/v1/rounds/:roundId/completion`, ({ params }) => {
      calls.completions += 1
      round = null
      return HttpResponse.json({ ...summary, roundId: String(params['roundId']) })
    }),
    http.post(`${API_URL}/v1/practice-pool/items/:itemId/audio`, ({ params }) => {
      calls.audio.push(String(params['itemId']))
      return HttpResponse.json({ url: 'https://audio.phishai.test/pool.mp3', expiresInSeconds: 300 })
    }),
  )
  return calls
}

function renderRound(state?: unknown) {
  return renderApp('/app/round', { auth: createFakeAuth({ signedIn: true }), state })
}

const heading = (name: string | RegExp, options?: { timeout: number }) => screen.findByRole('heading', { level: 1, name }, options)

/**
 * On a round open at its last message: answers it on this page, then asks for the results from
 * its feedback. The round finished here, with this page's own answer, so its summary celebrates.
 */
async function finishHere() {
  await userEvent.click(await screen.findByRole('button', { name: 'Phishing' }))
  await userEvent.click(await screen.findByRole('button', { name: 'See your results' }))
}

describe('a round', () => {
  it('starts when Home asked for one, sending a fresh round id and the time zone, and forgets the request after', async () => {
    const calls = roundServer()
    const { router } = renderRound({ start: true })
    expect(await heading('Message 1 of 8')).toBeInTheDocument()
    expect(calls.starts).toHaveLength(1)
    expect(calls.starts[0]?.roundId).toMatch(/^[a-z0-9-]{8,64}$/)
    expect(calls.starts[0]?.timeZone).toMatch(/^[A-Za-z0-9_+-]+(\/[A-Za-z0-9_+-]+)*$/)
    // A reload must resume, never start another round.
    expect(router.state.location.state).toBeNull()
  })

  it('resumes the open round at its first unanswered item, without starting another', async () => {
    const calls = roundServer({ open: roundWith({ answered: 3 }) })
    renderRound({ start: true })
    expect(await heading('Message 4 of 8')).toBeInTheDocument()
    expect(calls.starts).toEqual([])
  })

  it('grades on the server: a decisive pending state, then the result with the red flags and the XP', async () => {
    const calls = roundServer({ open: roundWith() })
    const hold = deferred()
    server.use(
      http.post(`${API_URL}/v1/rounds/:roundId/items/:itemId/answer`, async ({ request }) => {
        const { verdict } = (await request.json()) as { verdict: Verdict }
        calls.answers.push({ itemId: PLANNED[0]?.scenario.id ?? '', verdict })
        await hold.promise
        return HttpResponse.json(gradedAnswer(FIRST_PLANNED, verdict, regularLearner.totalXp))
      }),
    )
    renderRound()
    await heading('Message 1 of 8')
    const answers = screen.getByRole('group', { name: 'Your answer' })
    const phishing = within(answers).getByRole('button', { name: 'Phishing' })
    await userEvent.click(phishing)
    // Until the server answers: both buttons locked, the chosen one busy, and no result guessed.
    expect(phishing).toHaveAttribute('aria-busy', 'true')
    expect(within(answers).getByRole('button', { name: 'Legitimate' })).toHaveAttribute('aria-disabled', 'true')
    // The pressed button keeps focus while the server grades, so keyboard users are not thrown to the page.
    expect(phishing).toHaveFocus()
    await userEvent.keyboard('{Enter}')
    expect(calls.answers).toHaveLength(1)
    expect(screen.queryByRole('heading', { name: 'Correct' })).toBeNull()
    hold.release()
    const result = await screen.findByRole('heading', { name: 'Correct' })
    expect(result).toHaveFocus()
    expect(screen.getByText('+10 XP')).toBeInTheDocument()
    expect(screen.getByRole('list', { name: 'Red flags' }).querySelectorAll('li')).toHaveLength(2)
    expect(document.querySelectorAll('article mark').length).toBeGreaterThan(0)
    expect(await screen.findByText('+10 XP. 1 of 8 answered.')).toBeInTheDocument()
    expect(calls.answers).toEqual([{ itemId: PLANNED[0]?.scenario.id, verdict: 'phishing' }])
    // The round's counter counts up to it.
    expect(await screen.findByText('10 XP')).toBeInTheDocument()
  })

  it('labels a spaced revisit only once it is graded', async () => {
    roundServer({ open: roundWith() })
    server.use(
      http.post(`${API_URL}/v1/rounds/:roundId/items/:itemId/answer`, async ({ request }) => {
        const { verdict } = (await request.json()) as { verdict: Verdict }
        const planned = PLANNED[0]
        if (!planned) return problem(404, 'not_found')
        return HttpResponse.json({ ...gradedAnswer(planned, verdict, regularLearner.totalXp), revisit: { lastSeenOn: new Date(Date.now() - 23 * 86_400_000).toISOString().slice(0, 10), daysSinceSeen: 23 } })
      }),
    )
    renderRound()
    await heading('Message 1 of 8')
    expect(screen.queryByText(/You met this story/)).toBeNull()
    await userEvent.click(screen.getByRole('button', { name: 'Phishing' }))
    await screen.findByRole('heading', { name: 'Correct' })
    expect(screen.getByText('You met this story about three weeks ago, about another company.')).toBeInTheDocument()
  })

  it('sends one answer however many times the button is pressed', async () => {
    const calls = roundServer({ open: roundWith() })
    renderRound()
    await heading('Message 1 of 8')
    const phishing = screen.getByRole('button', { name: 'Phishing' })
    await userEvent.dblClick(phishing)
    await screen.findByRole('heading', { name: 'Correct' })
    expect(calls.answers).toHaveLength(1)
  })

  it('earns nothing for a miss and says so without shaming', async () => {
    roundServer({ open: roundWith() })
    renderRound()
    await heading('Message 1 of 8')
    await userEvent.click(screen.getByRole('button', { name: 'Legitimate' }))
    expect(await screen.findByRole('heading', { name: 'Not quite' })).toBeInTheDocument()
    expect(screen.queryByText('+10 XP')).toBeNull()
    expect(await screen.findByText('No XP for this one. 1 of 8 answered.')).toBeInTheDocument()
  })

  it('moves on with the keyboard and puts focus on the next message', async () => {
    roundServer({ open: roundWith() })
    renderRound()
    await heading('Message 1 of 8')
    screen.getByRole('button', { name: 'Phishing' }).focus()
    await userEvent.keyboard('{Enter}')
    await screen.findByRole('heading', { name: 'Correct' })
    screen.getByRole('button', { name: 'Next message' }).focus()
    await userEvent.keyboard('{Enter}')
    expect(await heading('Message 2 of 8')).toHaveFocus()
  })

  it('finishes with the summary: score, XP with its bonuses, the level reached, the streak and achievements', async () => {
    const summary = summaryOf({ xpBefore: 170, streak: { change: 'extended', days: 3, longest: 3, milestone: 3 }, earned: ['first_catch', 'steady'] })
    const calls = roundServer({ open: roundWith({ answered: 7 }), summary })
    renderRound()
    await heading('Message 8 of 8')
    await userEvent.click(screen.getByRole('button', { name: 'Legitimate' }))
    await userEvent.click(await screen.findByRole('button', { name: 'See your results' }))
    expect(await heading('Round complete')).toHaveFocus()
    expect(calls.completions).toBe(1)
    const stage = screen.getByRole('region', { name: 'Round complete' })
    expect(stage).toHaveTextContent('8 of 8right')
    expect(stage).toHaveTextContent(`+${String(summary.xp.total)} XP`)
    const xp = within(stage).getByRole('region', { name: 'XP' })
    expect(xp).toHaveTextContent('Round finished+10 XP')
    expect(xp).toHaveTextContent('First round today+10 XP')
    // 170 XP before; level 3 brings the title Observer. The bar names the level, marked as new, and the reveal names the title.
    expect(within(stage).getByText(`Level ${String(summary.level.level)}`)).toBeInTheDocument()
    expect(within(stage).getByText(', New level')).toBeInTheDocument()
    expect(within(stage).getByRole('note', { name: 'New title' })).toHaveTextContent(`New title: ${summary.level.title}.`)
    expect(await screen.findByText(new RegExp(`Level ${String(summary.level.level)} reached\\. New title: ${summary.level.title}\\.`))).toBeInTheDocument()
    expect(within(stage).getByRole('region', { name: 'Streak' })).toHaveTextContent('Day 3 of your streak.Milestone: a 3 day streak.')
    // What else was earned is listed below, each once.
    const also = within(stage).getByRole('region', { name: 'Also earned' })
    expect(also).toHaveTextContent('First catch')
    expect(also).toHaveTextContent('Steady')
    expect(within(stage).getAllByText(/First catch/)).toHaveLength(1)
    expect(within(stage).getByRole('region', { name: 'How you called it' })).toHaveTextContent('Phishing caught: 4 of 4')
    expect(screen.getByRole('button', { name: 'Next round' })).toBeEnabled()
  })

  it.each([
    ['only phishing', { hits: 4, misses: 4, falseAlarms: 0, correctRejections: 0, hitRate: 0.5 }, ['Phishing caught: 4 of 8'], /This round had only phishing messages, so it says nothing about how you treat real ones\./, /Real messages cleared/],
    ['only real messages', { hits: 0, misses: 0, falseAlarms: 3, correctRejections: 5, falseAlarmRate: 0.375 }, ['Real messages cleared: 5 of 8'], /This round had only real messages, so it says nothing about how you treat phishing\./, /Phishing caught/],
  ] as const)('reads a round with %s without a mix it did not have', async (_, calibration, shown, sentence, absent) => {
    roundServer({ open: roundWith({ answered: 8 }), summary: summaryOf({ right: 5, calibration }) })
    renderRound()
    await userEvent.click(await screen.findByRole('button', { name: 'See your results' }))
    const stage = await screen.findByRole('region', { name: 'Round complete' })
    const called = within(stage).getByRole('region', { name: 'How you called it' })
    for (const line of shown) expect(called).toHaveTextContent(line)
    expect(called).toHaveTextContent(sentence)
    expect(called).not.toHaveTextContent(absent)
    expect(called).not.toHaveTextContent(/Answer both/)
    expect(within(called).getAllByRole('listitem')).toHaveLength(1)
  })

  it('shows no calls block for a round with no answers to read', async () => {
    roundServer({ open: roundWith({ answered: 8 }), summary: summaryOf({ right: 0, status: 'abandoned', calibration: { hits: 0, misses: 0, falseAlarms: 0, correctRejections: 0 } }) })
    renderRound()
    await userEvent.click(await screen.findByRole('button', { name: 'See your results' }))
    const stage = await screen.findByRole('region', { name: 'Round complete' })
    expect(within(stage).queryByRole('region', { name: 'How you called it' })).toBeNull()
  })

  it('explains a round that did not count', async () => {
    roundServer({ open: roundWith({ answered: 8 }), summary: summaryOf({ status: 'too_few_fresh', right: 6 }) })
    renderRound()
    await userEvent.click(await screen.findByRole('button', { name: 'See your results' }))
    expect(await screen.findByText(/earned XP for its answers but no round bonus or streak day/)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Review what you missed' })).toHaveAttribute('href', '/app/review')
  })

  it('handles an expired round gracefully and starts a new one on request', async () => {
    const calls = roundServer({ open: roundWith({ answered: 2, status: 'expired' }) })
    renderRound()
    expect(await heading('This round timed out')).toBeInTheDocument()
    expect(screen.getByText(/You answered 2 of 8, and those answers kept their XP\./)).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Start a new round' }))
    expect(await heading('Message 1 of 8')).toBeInTheDocument()
    expect(calls.starts).toHaveLength(1)
  })

  it('switches to the expired state when an answer is refused because the round closed', async () => {
    let expired = false
    roundServer({ open: roundWith() })
    server.use(
      http.get(`${API_URL}/v1/rounds/current`, () => HttpResponse.json(roundWith({ status: expired ? 'expired' : 'open' }))),
      http.post(`${API_URL}/v1/rounds/:roundId/items/:itemId/answer`, () => {
        expired = true
        return problem(409, 'conflict')
      }),
    )
    renderRound()
    await heading('Message 1 of 8')
    await userEvent.click(screen.getByRole('button', { name: 'Phishing' }))
    expect(await heading('This round timed out')).toBeInTheDocument()
  })

  it('keeps the learner on the item with a retry when the service is busy', async () => {
    roundServer({ open: roundWith() })
    server.use(http.post(`${API_URL}/v1/rounds/:roundId/items/:itemId/answer`, () => problem(503, 'service_unavailable', {}, { 'Retry-After': '2' })))
    renderRound()
    await heading('Message 1 of 8')
    await userEvent.click(screen.getByRole('button', { name: 'Phishing' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('PhishAI is busy right now and nothing was saved. Try again in 2 seconds.')
    expect(screen.getByRole('button', { name: 'Phishing' })).toBeEnabled()
  })

  it('sends the learner to sign in when the session ends mid round, to come back to it', async () => {
    roundServer({ open: roundWith({ answered: 1 }) })
    server.use(http.post(`${API_URL}/v1/rounds/:roundId/items/:itemId/answer`, () => gatewayError(401, 'Unauthorized')))
    const { router } = renderRound()
    await heading('Message 2 of 8')
    await userEvent.click(screen.getByRole('button', { name: 'Phishing' }))
    await waitFor(() => {
      expect(router.state.location.pathname).toBe('/sign-in')
    })
    expect(router.state.location.state).toMatchObject({ from: '/app/round', expired: true })
  })

  it('loads a call’s recording only when asked, for the pooled item', async () => {
    const calls = roundServer({ open: roundWith({ answered: 1 }) })
    renderRound()
    await heading('Message 2 of 8')
    expect(calls.audio).toEqual([])
    await userEvent.click(screen.getByRole('button', { name: 'Play the call' }))
    expect(await screen.findByLabelText('Recording of the call')).toHaveAttribute('src', 'https://audio.phishai.test/pool.mp3')
    expect(calls.audio).toEqual([PLANNED[1]?.scenario.id])
  })

  it('an older action does not take focus from a newer one: the recording that arrives after the answer’s feedback leaves focus on the feedback', async () => {
    roundServer({ open: roundWith({ answered: 1 }) })
    const audio = deferred()
    server.use(
      http.post(`${API_URL}/v1/practice-pool/items/:itemId/audio`, async () => {
        await audio.promise
        return HttpResponse.json({ url: 'https://audio.phishai.test/pool.mp3', expiresInSeconds: 300 })
      }),
    )
    renderRound()
    await heading('Message 2 of 8')
    // Both pressed without moving focus, as a switch or a screen reader activates a button.
    screen.getByRole('button', { name: 'Play the call' }).click()
    await screen.findByRole('button', { name: 'Loading the call' })
    screen.getByRole('button', { name: 'Phishing' }).click()
    const feedback = await screen.findByRole('heading', { level: 2, name: /^(Correct|Not quite)$/ })
    await waitFor(() => {
      expect(feedback).toHaveFocus()
    })
    audio.release()
    await screen.findByLabelText('Recording of the call')
    await new Promise((resolve) => setTimeout(resolve, 50))
    expect(feedback).toHaveFocus()
    // Nothing is lost for assistive technology: the recording is announced instead.
    expect(screen.getByText('The recording of the call is ready to play, above the transcript.')).toBeInTheDocument()
  })

  it('the other way round: an answer’s feedback that arrives after a newer request for the recording does not take focus, and is announced', async () => {
    roundServer({ open: roundWith({ answered: 1 }) })
    const graded = deferred()
    const audio = deferred()
    server.use(
      http.post(`${API_URL}/v1/rounds/:roundId/items/:itemId/answer`, async () => {
        await graded.promise
        return HttpResponse.json(gradedAnswer(PLANNED[1] ?? FIRST_PLANNED, 'phishing', regularLearner.totalXp))
      }),
      http.post(`${API_URL}/v1/practice-pool/items/:itemId/audio`, async () => {
        await audio.promise
        return HttpResponse.json({ url: 'https://audio.phishai.test/pool.mp3', expiresInSeconds: 300 })
      }),
    )
    renderRound()
    await heading('Message 2 of 8')
    screen.getByRole('button', { name: 'Phishing' }).click()
    screen.getByRole('button', { name: 'Play the call' }).click()
    await screen.findByRole('button', { name: 'Loading the call' })
    graded.release()
    const feedback = await screen.findByRole('heading', { level: 2, name: /^(Correct|Not quite)$/ })
    await new Promise((resolve) => setTimeout(resolve, 50))
    expect(feedback).not.toHaveFocus()
    expect(screen.getAllByRole('status').some((element) => /^(Correct|Not quite)\. /.test(element.textContent))).toBe(true)
    // The newest action still hands focus on when it answers.
    audio.release()
    await screen.findByLabelText('Recording of the call')
    await waitFor(() => {
      expect(screen.getByRole('group', { name: 'Call recording' })).toHaveFocus()
    })
  })

  it('keeps the loaded recording through a read that failed mid round, so the retry needs no new link', async () => {
    const calls = roundServer({ open: roundWith({ answered: 1 }) })
    const { queryClient } = renderRound()
    await heading('Message 2 of 8')
    await userEvent.click(screen.getByRole('button', { name: 'Play the call' }))
    const recording = await screen.findByLabelText('Recording of the call')
    // A later read fails: the error and a retry, the round held out of sight.
    server.use(http.get(`${API_URL}/v1/rounds/current`, () => problem(503, 'service_unavailable')))
    await act(() => queryClient.refetchQueries({ queryKey: queryKeys.currentRound(TEST_USER.userId) }))
    const failed = await heading('Your round did not load', { timeout: 3000 })
    expect(failed).toHaveFocus()
    expect(screen.queryByRole('heading', { level: 1, name: 'Message 2 of 8' })).toBeNull()
    // The retry finds the round: the same player, with its recording, and focus on its message.
    const gate = deferred()
    server.use(
      http.get(`${API_URL}/v1/rounds/current`, async () => {
        await gate.promise
        return HttpResponse.json(roundWith({ answered: 1 }))
      }),
    )
    await userEvent.click(screen.getByRole('button', { name: 'Try again' }))
    expect(await screen.findByRole('status', { name: 'Loading your round' })).toBeInTheDocument()
    gate.release()
    expect(await heading('Message 2 of 8')).toHaveFocus()
    expect(screen.getByLabelText('Recording of the call')).toBe(recording)
    expect(calls.audio).toHaveLength(1)
  })

  it('offers to start when no round is open and nothing asked for one', async () => {
    const calls = roundServer()
    renderRound()
    expect(await heading('No round in progress')).toBeInTheDocument()
    expect(calls.starts).toEqual([])
    await userEvent.click(screen.getByRole('button', { name: 'Start a round' }))
    expect(await heading('Message 1 of 8')).toBeInTheDocument()
  })

  it('shows out of practice as its own state, with what still earns XP', async () => {
    roundServer()
    server.use(http.post(`${API_URL}/v1/rounds`, () => problem(409, 'out_of_practice', { practice: outOfPractice })))
    renderRound({ start: true })
    expect(await heading('There is no new round to start right now')).toBeInTheDocument()
    expect(await screen.findByRole('link', { name: 'Review past misses' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Check a real message' })).toBeInTheDocument()
    expect(screen.getByText(/Rounds open up again when new messages are added/)).toBeInTheDocument()
  })

  it('says when stories met before come back, from the refusal itself', async () => {
    roundServer()
    const at = '2026-12-24T00:00:00Z'
    server.use(http.post(`${API_URL}/v1/rounds`, () => problem(409, 'out_of_practice', { practice: { ...outOfPractice, nextRevisitAt: at } })))
    renderRound({ start: true })
    expect(await heading('There is no new round to start right now')).toBeInTheDocument()
    expect(screen.getByText(/Stories you have met come back three weeks after you last saw them/)).toBeInTheDocument()
    expect(screen.queryByText(/when new messages are added/)).toBeNull()
  })
})

describe('preparing a round', () => {
  it('writes the missing scenarios one at a time with honest progress, then starts the round with the same id', async () => {
    const calls = roundServer()
    let needed = 3
    const starts: string[] = []
    server.use(
      // What is still needed is read after each fill (the page's progression read), so the server's own count is served.
      http.get(`${API_URL}/v1/me/progression`, () => HttpResponse.json({ ...regularLearner, practice: { ...preparingPractice, status: needed > 0 ? 'preparing' : 'ready', itemsNeeded: needed } })),
      http.post(`${API_URL}/v1/rounds`, async ({ request }) => {
        const { roundId } = (await request.json()) as { roundId: string }
        starts.push(roundId)
        if (needed > 0) return problem(409, 'pool_exhausted', { practice: { ...preparingPractice, itemsNeeded: needed } })
        return HttpResponse.json({ round: { ...roundWith(), id: roundId } }, { status: 201 })
      }),
      http.post(`${API_URL}/v1/practice-pool/items`, () => {
        calls.fills += 1
        needed -= 1
        return HttpResponse.json({ itemsNeeded: needed }, { status: 201 })
      }),
    )
    renderRound({ start: true })
    expect(await heading('Preparing your round')).toBeInTheDocument()
    expect(await heading('Message 1 of 8')).toBeInTheDocument()
    expect(calls.fills).toBe(3)
    expect(starts).toHaveLength(2)
    expect(starts[0]).toBe(starts[1])
  })

  it('takes what is still needed from the progression read after each fill, never from the fill’s own count (which can lag after a fully wrong round)', async () => {
    const calls = roundServer()
    // What the server really holds: the fill answers a count that lags (0 at once), the read after it is right.
    let needed = 2
    const starts: string[] = []
    server.use(
      http.get(`${API_URL}/v1/me/progression`, () => HttpResponse.json({ ...regularLearner, practice: needed > 0 ? { ...preparingPractice, itemsNeeded: needed } : { ...preparingPractice, status: 'ready', itemsNeeded: 0 } })),
      http.post(`${API_URL}/v1/rounds`, async ({ request }) => {
        const { roundId } = (await request.json()) as { roundId: string }
        starts.push(roundId)
        if (needed > 0) return problem(409, 'pool_exhausted', { practice: { ...preparingPractice, itemsNeeded: needed } })
        return HttpResponse.json({ round: { ...roundWith(), id: roundId } }, { status: 201 })
      }),
      http.post(`${API_URL}/v1/practice-pool/items`, () => {
        calls.fills += 1
        needed -= 1
        // The lag: whatever is still needed, the fill says nothing is.
        return HttpResponse.json({ itemsNeeded: 0 }, { status: 201 })
      }),
    )
    renderRound({ start: true })
    expect(await heading('Message 1 of 8')).toBeInTheDocument()
    // Trusting the fill's 0 would have started after one fill, and the start would have been refused.
    expect(calls.fills).toBe(2)
    expect(starts).toHaveLength(2)
  })

  it('shows and retries from the progression read’s count, not the fill’s', async () => {
    roundServer()
    let fills = 0
    server.use(
      http.get(`${API_URL}/v1/me/progression`, () => HttpResponse.json({ ...regularLearner, practice: { ...preparingPractice, itemsNeeded: 3, fillsAvailable: 1 } })),
      http.post(`${API_URL}/v1/rounds`, () => problem(409, 'pool_exhausted', { practice: { ...preparingPractice, itemsNeeded: 3, fillsAvailable: 1 } })),
      http.post(`${API_URL}/v1/practice-pool/items`, () => {
        fills += 1
        // The fill claims one more is needed; the read says three, and one fill is left today.
        return HttpResponse.json({ itemsNeeded: 1 }, { status: 201 })
      }),
    )
    renderRound({ start: true })
    expect(await screen.findByText('Today’s limit for writing new messages is used up.', { exact: false })).toBeInTheDocument()
    expect(screen.getByText('1 of 4 ready.')).toBeInTheDocument()
    expect(fills).toBe(1)
  })

  it('stops, nothing lost, when the progression cannot be read after a fill, rather than going on from a count it cannot check', async () => {
    roundServer()
    let fills = 0
    server.use(
      http.get(`${API_URL}/v1/me/progression`, () => HttpResponse.json({ ...regularLearner, practice: preparingPractice }, { status: 200 })),
      http.post(`${API_URL}/v1/rounds`, () => problem(409, 'pool_exhausted', { practice: preparingPractice })),
      http.post(`${API_URL}/v1/practice-pool/items`, () => {
        fills += 1
        if (fills === 1) server.use(http.get(`${API_URL}/v1/me/progression`, () => problem(500, 'internal_error')))
        return HttpResponse.json({ itemsNeeded: 0 }, { status: 201 })
      }),
    )
    renderRound({ start: true })
    expect(await screen.findByRole('alert')).toHaveTextContent(/Nothing was lost/)
    expect(screen.getByRole('button', { name: 'Try again' })).toBeInTheDocument()
    expect(fills).toBe(1)
  })

  it('reads the progression with a request sent after the fill, never joined to one already in flight from before it (a second paid fill otherwise)', async () => {
    roundServer()
    let needed = 1
    let fills = 0
    const fillGate = deferred()
    const oldGate = deferred()
    let held = 0
    server.use(
      http.get(`${API_URL}/v1/me/progression`, async () => {
        // The count as of the moment the request was received; the first one is held after reading it.
        const snapshot = needed
        held += 1
        if (held === 1) await oldGate.promise
        return HttpResponse.json({ ...regularLearner, practice: snapshot > 0 ? { ...preparingPractice, itemsNeeded: snapshot } : { ...preparingPractice, status: 'ready', itemsNeeded: 0 } })
      }),
      http.post(`${API_URL}/v1/rounds`, async ({ request }) => {
        const { roundId } = (await request.json()) as { roundId: string }
        if (needed > 0) return problem(409, 'pool_exhausted', { practice: { ...preparingPractice, itemsNeeded: needed } })
        return HttpResponse.json({ round: { ...roundWith(), id: roundId } }, { status: 201 })
      }),
      http.post(`${API_URL}/v1/practice-pool/items`, async () => {
        fills += 1
        await fillGate.promise
        needed = 0
        return HttpResponse.json({ itemsNeeded: 0 }, { status: 201 })
      }),
    )
    const { queryClient } = renderRound({ start: true })
    await heading('Preparing your round')
    // A progression request already on its way, with the count from before the fill (one still needed).
    const stale = queryClient.query({
      queryKey: queryKeys.progression(TEST_USER.userId),
      queryFn: () => fetch(`${API_URL}/v1/me/progression`, { headers: { Authorization: `Bearer ${accessTokenFor(TEST_USER)}` } }).then((response) => response.json() as Promise<typeof regularLearner>),
      staleTime: 0,
    })
    stale.catch(() => undefined)
    await waitFor(() => {
      expect(held).toBe(1)
    })
    fillGate.release()
    // The post-fill read made its own request and the round starts, while the old one is still held.
    expect(await heading('Message 1 of 8')).toBeInTheDocument()
    expect(held).toBeGreaterThanOrEqual(2)
    oldGate.release()
    await act(() => new Promise((resolve) => setTimeout(resolve, 100)))
    expect(fills).toBe(1)
  })

  it('reads again once for a double press of Try again after a failed read, the button disabled and busy while it runs', async () => {
    roundServer()
    let reads = 0
    const gate = deferred()
    let failing = false
    server.use(
      http.get(`${API_URL}/v1/me/progression`, async () => {
        if (!failing) return HttpResponse.json({ ...regularLearner, practice: preparingPractice })
        reads += 1
        await gate.promise
        return HttpResponse.json({ ...regularLearner, practice: { ...preparingPractice, status: 'ready', itemsNeeded: 0 } })
      }),
      http.post(`${API_URL}/v1/rounds`, () => problem(409, 'pool_exhausted', { practice: preparingPractice })),
      http.post(`${API_URL}/v1/practice-pool/items`, () => {
        // The read after this fill fails once.
        server.use(http.get(`${API_URL}/v1/me/progression`, async () => {
          if (!failing) {
            failing = true
            return problem(500, 'internal_error')
          }
          reads += 1
          await gate.promise
          return HttpResponse.json({ ...regularLearner, practice: { ...preparingPractice, status: 'ready', itemsNeeded: 0 } })
        }))
        return HttpResponse.json({ itemsNeeded: 0 }, { status: 201 })
      }),
    )
    renderRound({ start: true })
    const retry = await screen.findByRole('button', { name: 'Try again' })
    await userEvent.dblClick(retry)
    expect(retry).toBeDisabled()
    expect(retry).toHaveAttribute('aria-busy', 'true')
    expect(reads).toBe(1)
    gate.release()
    await waitFor(() => {
      expect(screen.queryByRole('button', { name: 'Try again' })).toBeNull()
    })
    expect(reads).toBe(1)
  })

  it('stops on the daily limit with when it resets, and never keeps asking', async () => {
    roundServer()
    let fills = 0
    server.use(
      http.get(`${API_URL}/v1/me/reviews`, () => HttpResponse.json({ items: [] })),
      http.post(`${API_URL}/v1/rounds`, () => problem(409, 'pool_exhausted', { practice: preparingPractice })),
      http.post(`${API_URL}/v1/practice-pool/items`, () => {
        fills += 1
        return quotaExceeded('req-pool', { kind: 'pool', scope: 'user' })
      }),
    )
    renderRound({ start: true })
    expect(await screen.findByRole('alert')).toHaveTextContent(/Today’s limit for writing new messages is reached\. It resets in 3 hours and 12 minutes/)
    // No misses to review: only what can be done is offered.
    expect(await screen.findByRole('link', { name: 'Check a real message' })).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'Review past misses' })).toBeNull()
    await act(() => new Promise((resolve) => setTimeout(resolve, 200)))
    expect(fills).toBe(1)
  })

  it('waits out a busy answer for its Retry-After, then carries on', async () => {
    roundServer()
    let fills = 0
    let ready = false
    server.use(
      http.post(`${API_URL}/v1/rounds`, async ({ request }) => {
        const { roundId } = (await request.json()) as { roundId: string }
        return ready ? HttpResponse.json({ round: { ...roundWith(), id: roundId } }, { status: 201 }) : problem(409, 'pool_exhausted', { practice: { ...preparingPractice, itemsNeeded: 1 } })
      }),
      http.post(`${API_URL}/v1/practice-pool/items`, () => {
        fills += 1
        if (fills === 1) return problem(503, 'service_unavailable', {}, { 'Retry-After': '1' })
        ready = true
        return HttpResponse.json({ itemsNeeded: 0 }, { status: 201 })
      }),
    )
    renderRound({ start: true })
    expect(await screen.findByText('0 of 1 ready. PhishAI is busy, so it tries again in a moment.')).toBeInTheDocument()
    expect(await heading('Message 1 of 8', { timeout: 4000 })).toBeInTheDocument()
    expect(fills).toBe(2)
  })

  it('starts at once when the pool turns out to be ready', async () => {
    roundServer()
    let first = true
    server.use(
      http.post(`${API_URL}/v1/rounds`, async ({ request }) => {
        const { roundId } = (await request.json()) as { roundId: string }
        if (first) {
          first = false
          return problem(409, 'pool_exhausted', { practice: preparingPractice })
        }
        return HttpResponse.json({ round: { ...roundWith(), id: roundId } }, { status: 201 })
      }),
      http.post(`${API_URL}/v1/practice-pool/items`, () => problem(409, 'conflict')),
    )
    renderRound({ start: true })
    expect(await heading('Message 1 of 8')).toBeInTheDocument()
  })

  it('says no new round is left when a fill answers out of practice', async () => {
    roundServer()
    server.use(
      http.post(`${API_URL}/v1/rounds`, () => problem(409, 'pool_exhausted', { practice: preparingPractice })),
      http.post(`${API_URL}/v1/practice-pool/items`, () => problem(409, 'out_of_practice')),
    )
    renderRound({ start: true })
    expect(await heading('There is no new round to start right now')).toBeInTheDocument()
  })

  it('says when stories come back when a fill answers out of practice with that date', async () => {
    roundServer()
    server.use(
      http.post(`${API_URL}/v1/rounds`, () => problem(409, 'pool_exhausted', { practice: preparingPractice })),
      http.post(`${API_URL}/v1/practice-pool/items`, () => problem(409, 'out_of_practice', { practice: { ...outOfPractice, nextRevisitAt: '2026-12-24T00:00:00Z' } })),
    )
    renderRound({ start: true })
    expect(await heading('There is no new round to start right now')).toBeInTheDocument()
    expect(screen.getByText(/Your next round can start from/)).toBeInTheDocument()
  })
})

// Keeps the helper's level up fixture honest: a level reached mid round is said quietly in the feedback.
describe('what preparing changes', () => {
  it('marks Home’s view of the next round stale after each scenario written, even once the page was left', async () => {
    roundServer()
    const gate = deferred()
    let reads = 0
    server.use(
      http.get(`${API_URL}/v1/me/progression`, () => {
        reads += 1
        return HttpResponse.json({ ...regularLearner, practice: preparingPractice })
      }),
      http.post(`${API_URL}/v1/rounds`, () => problem(409, 'pool_exhausted', { practice: { ...preparingPractice, itemsNeeded: 2 } })),
      http.post(`${API_URL}/v1/practice-pool/items`, async () => {
        await gate.promise
        return HttpResponse.json({ itemsNeeded: 1 }, { status: 201 })
      }),
    )
    const { router } = renderRound({ start: true })
    await heading('Preparing your round')
    await act(() => router.navigate('/app'))
    await screen.findByRole('region', { name: 'Your next round needs a moment' })
    const before = reads
    gate.release()
    await waitFor(() => {
      expect(reads).toBeGreaterThan(before)
    })
  })
})

describe('a level reached by an answer', () => {
  it('is mentioned in the feedback and kept for the summary', async () => {
    roundServer({ open: roundWith() })
    server.use(http.post(`${API_URL}/v1/rounds/:roundId/items/:itemId/answer`, () => HttpResponse.json(withLevelUp)))
    renderRound()
    await heading('Message 1 of 8')
    await userEvent.click(screen.getByRole('button', { name: 'Phishing' }))
    expect(await screen.findByText('Level 4 reached. The round summary has the details.')).toBeInTheDocument()
  })
})

/** A scenario as a round's item not answered yet comes from contract 1.9.0 on: without its difficulty. */
function withoutDifficulty(scenario: Scenario): Scenario {
  const copy = { ...scenario }
  delete copy.difficulty
  return copy
}

describe('reward moments', () => {
  /** The test round with these items at the hardest difficulty. */
  const hardItems = (...indexes: number[]) => PLANNED.map((planned, index) => (indexes.includes(index) ? { ...planned, scenario: { ...planned.scenario, difficulty: 5 } } : planned))
  const bar = () => document.querySelector<HTMLElement>('.moment-bar')

  it('tags a hard item only once it is answered, and only a hard one', async () => {
    roundServer({ open: roundWith({ items: hardItems(1), answered: 1 }), planned: hardItems(1) })
    renderRound()
    // Nothing before the answer says how hard it is, though this API still sends the difficulty.
    expect(await heading('Message 2 of 8')).toBeInTheDocument()
    expect(screen.queryByText('Hard')).toBeNull()
    await userEvent.click(screen.getByRole('button', { name: 'Legitimate' }))
    await screen.findByRole('button', { name: 'Next message' })
    // Said as words in the message's heading once answered.
    expect(screen.getByRole('heading', { level: 1, name: 'Message 2 of 8, Hard' })).toBeInTheDocument()
    expect(screen.getByText('Hard')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Next message' }))
    await heading('Message 3 of 8')
    expect(screen.queryByText('Hard')).toBeNull()
  })

  it('tags and celebrates a hard catch from the answer alone, when the item no longer carries its difficulty', async () => {
    // An API from 1.9.0 on (PR B): a round's item comes without its difficulty until answered.
    const unrated = hardItems(0).map((planned) => ({ ...planned, scenario: withoutDifficulty(planned.scenario), difficulty: plannedDifficulty(planned) }))
    roundServer({ open: roundWith({ items: unrated }), planned: unrated })
    renderRound()
    await heading('Message 1 of 8')
    expect(screen.queryByText('Hard')).toBeNull()
    await userEvent.click(screen.getByRole('button', { name: 'Phishing' }))
    await screen.findByRole('heading', { level: 2, name: 'Correct' })
    expect(screen.getByText('Hard one. You caught it.')).toBeInTheDocument()
    expect(screen.getByRole('heading', { level: 1, name: 'Message 1 of 8, Hard' })).toBeInTheDocument()
  })

  it('tells a miss on a hard item kindly: the heading says "a hard one", a plain sentence follows the outcome, and nothing reads "Not quite. Hard."', async () => {
    roundServer({ open: roundWith({ items: hardItems(0) }), planned: hardItems(0) })
    renderRound()
    await heading('Message 1 of 8')
    await userEvent.click(screen.getByRole('button', { name: 'Legitimate' }))
    const outcome = await screen.findByRole('heading', { level: 2, name: 'Not quite' })
    // The accessible name of the message's heading: a fact about the message, not the bare word.
    const message = screen.getByRole('heading', { level: 1, name: 'Message 1 of 8, a hard one' })
    expect(message).toBeInTheDocument()
    expect(screen.queryByRole('heading', { level: 1, name: /, Hard$/ })).toBeNull()
    // Said once on screen: no pill beside the outcome, the sentence under it is the one place.
    expect(screen.queryByText('Hard', { exact: true })).toBeNull()
    // The sentence beside the outcome is whole, and is no celebration: no light, no hard catch line.
    expect(screen.getByText('This was one of the harder ones.')).toBeInTheDocument()
    expect(screen.queryByText(/Hard one\./)).toBeNull()
    expect(document.querySelector('.moment-answer')).toHaveAttribute('data-step', 'steady')
    // Said once, through the round's announcer, as a sentence after the outcome and the XP.
    expect(await screen.findByText('No XP for this one. This was one of the harder ones. 1 of 8 answered.')).toBeInTheDocument()
    expect(outcome.closest('section')).not.toHaveTextContent(/Not quite\.?\s*Hard\b/)
  })

  it('keeps the round flat while the learner decides: no answer light, the bar without light', async () => {
    roundServer({ open: roundWith({ answered: 2 }) })
    renderRound()
    await heading('Message 3 of 8')
    expect(document.querySelector('.moment-answer')).toBeNull()
    expect(bar()).toHaveAttribute('data-phase', 'deciding')
    await userEvent.click(screen.getByRole('button', { name: 'Phishing' }))
    await screen.findByRole('heading', { level: 2, name: 'Correct' })
    expect(bar()).toHaveAttribute('data-phase', 'result')
    expect(document.querySelector('.moment-answer')).not.toBeNull()
  })

  it('leads a hard catch with its line, and plays a glint', async () => {
    roundServer({ open: roundWith({ items: hardItems(0) }), planned: hardItems(0) })
    renderRound()
    await heading('Message 1 of 8')
    await userEvent.click(screen.getByRole('button', { name: 'Phishing' }))
    await screen.findByRole('heading', { level: 2, name: 'Correct' })
    expect(screen.getByText('Hard one. You caught it.')).toBeInTheDocument()
    expect(document.querySelector('.moment-answer')).toHaveAttribute('data-step', 'glint')
    // A tier 3 item pays 20 for a right answer.
    expect(await screen.findByText('+20 XP. Hard one. You caught it. 1 of 8 answered.')).toBeInTheDocument()
  })

  it('labels 3 right in a row beside the counter, from this round’s answers', async () => {
    roundServer({ open: roundWith({ answered: 2 }) })
    renderRound()
    await heading('Message 3 of 8')
    await userEvent.click(screen.getByRole('button', { name: 'Phishing' }))
    await screen.findByRole('heading', { level: 2, name: 'Correct' })
    expect(within(bar() ?? document.body).getByText('3 in a row')).toBeInTheDocument()
    expect(document.querySelectorAll('.moment-bar [data-run]')).toHaveLength(3)
    expect(await screen.findByText('+15 XP. 3 in a row. 3 of 8 answered.')).toBeInTheDocument()
  })

  it('meets a miss without light, without red and without a word about the run it ended', async () => {
    roundServer({ open: roundWith({ answered: 2 }) })
    renderRound()
    await heading('Message 3 of 8')
    await userEvent.click(screen.getByRole('button', { name: 'Legitimate' }))
    await screen.findByRole('heading', { level: 2, name: 'Not quite' })
    expect(document.querySelector('.moment-answer')).toHaveAttribute('data-step', 'steady')
    expect(document.querySelector('.moment-answer-light')).toBeNull()
    expect(document.querySelector('main .text-danger')).toBeNull()
    expect(screen.queryByText(/in a row/)).toBeNull()
    // A hollow segment says it was missed, not a colour.
    expect(document.querySelectorAll('.moment-bar [data-state="missed"]')).toHaveLength(1)
    expect(await screen.findByText('No XP for this one. 3 of 8 answered.')).toBeInTheDocument()
  })

  it('speaks through one live region on the round page, whatever screen it shows', async () => {
    roundServer({ open: roundWith({ answered: 7 }) })
    renderRound()
    await heading('Message 8 of 8')
    const polite = () => document.querySelectorAll('main [aria-live="polite"]')
    expect(polite()).toHaveLength(1)
    await userEvent.click(screen.getByRole('button', { name: 'Legitimate' }))
    await screen.findByRole('heading', { level: 2, name: 'Correct' })
    expect(polite()).toHaveLength(1)
    await userEvent.click(screen.getByRole('button', { name: 'See your results' }))
    await heading('Round complete')
    expect(polite()).toHaveLength(1)
  })
})

describe('the summary as the peak of the round', () => {
  async function finish(summary: RoundSummary) {
    roundServer({ open: roundWith({ answered: 7 }), summary })
    renderRound()
    await finishHere()
    return heading('Round complete')
  }

  it('lets the level bar say a plain level, says a clean round once, and says each earned thing once', async () => {
    const summary = summaryOf({ xpBefore: regularLearner.totalXp, earned: ['clean_round'] })
    await finish(summary)
    const stage = screen.getByRole('region', { name: 'Round complete' })
    expect(stage).toHaveAttribute('data-step', 'glow')
    expect(stage).toHaveAttribute('data-light', '')
    // No card for a plain level: the bar hands over to it.
    expect(within(stage).queryByRole('note')).toBeNull()
    expect(within(stage).getByText('Level 4 · Observer')).toBeInTheDocument()
    expect(within(stage).getByText(', New level')).toBeInTheDocument()
    expect(within(stage).getAllByText(/Level 4/)).toHaveLength(1)
    // The clean round is its pill alone, never also its achievement.
    expect(within(stage).getByText('Clean round')).toBeInTheDocument()
    expect(within(stage).getAllByText(/Clean round/)).toHaveLength(1)
    expect(within(stage).queryByRole('region', { name: 'Also earned' })).toBeNull()
    // The heading took focus and says "Round complete"; the announcer says the rest, each thing once.
    const said = `8 of 8 right, +${String(summary.xp.total)} XP earned this round. Clean round. Level 4 reached.`
    expect(await screen.findByText(said)).toBeInTheDocument()
  })

  it('refracts for a new title: its card names the title and looks ahead, and the bar names the level', async () => {
    await finish(summaryOf({ xpBefore: 430, earned: [] }))
    const stage = screen.getByRole('region', { name: 'Round complete' })
    expect(stage).toHaveAttribute('data-step', 'refraction')
    expect(within(stage).getByRole('note', { name: 'New title' })).toHaveTextContent('New title: Analyst.Next title: Investigator, at level 8.')
    expect(within(stage).getByText('Level 5')).toBeInTheDocument()
    expect(within(stage).getAllByText(/Analyst/)).toHaveLength(1)
  })

  it('keeps its light for a round that earned it: a round under 6 of 8 is Steady, calm, with what comes next', async () => {
    const summary = summaryOf({ xpBefore: 100, right: 5, earned: [] })
    await finish(summary)
    const stage = screen.getByRole('region', { name: 'Round complete' })
    expect(stage).toHaveAttribute('data-step', 'steady')
    expect(stage).not.toHaveAttribute('data-light')
    expect(stage.querySelector('.moment-light, .moment-sweep, .moment-edge')).toBeNull()
    expect(stage).toHaveTextContent('5 of 8right')
    expect(within(stage).getByText('The ones you missed are in Review, with their warning signs marked.')).toBeInTheDocument()
    expect(await screen.findByText(`5 of 8 right, +${String(summary.xp.total)} XP earned this round. The ones you missed are in Review, with their warning signs marked.`)).toBeInTheDocument()
  })

  it('never waits: Next round works from the first frame, the moment starts once the page has settled, and any key shows everything at once', async () => {
    await finish(summaryOf({ xpBefore: regularLearner.totalXp }))
    const stage = screen.getByRole('region', { name: 'Round complete' })
    expect(screen.getByRole('button', { name: 'Next round' })).not.toHaveAttribute('aria-disabled', 'true')
    await waitFor(() => {
      expect(stage).toHaveAttribute('data-motion', 'running')
    })
    await userEvent.keyboard('{Shift}')
    expect(stage).toHaveAttribute('data-motion', 'still')
  })
})

describe('a reward plays once per earned event', () => {
  const counter = () => document.querySelector<HTMLElement>('.moment-counter-value')

  it('a refreshed round with XP earned elsewhere moves the counter to the new total, never replaying the answer’s award', async () => {
    // Item 3 is hard, so its award is the biggest.
    const items = PLANNED.map((planned, index) => (index === 2 ? { ...planned, scenario: { ...planned.scenario, difficulty: 5 } } : planned))
    roundServer({ open: roundWith({ items, answered: 2 }), planned: items })
    const { queryClient } = renderRound()
    const key = queryKeys.currentRound(TEST_USER.userId)
    await heading('Message 3 of 8')
    await userEvent.click(screen.getByRole('button', { name: 'Phishing' }))
    await screen.findByRole('heading', { level: 2, name: 'Correct' })
    const now = queryClient.getQueryData<Round | null>(key)
    if (!now) throw new Error('No round.')
    const settled = answersXp(now)
    await waitFor(() => {
      expect(counter()).toHaveTextContent(formatXp(settled))
    })
    const shown: string[] = []
    const element = counter()
    if (!element) throw new Error('No counter.')
    const watch = new MutationObserver(() => {
      shown.push(element.textContent)
    })
    watch.observe(element, { childList: true, characterData: true, subtree: true })
    // Another device answers the next item while this feedback is on screen, and the round is read again.
    const next = PLANNED[3]
    if (!next) throw new Error('No next item.')
    const elsewhere = gradedAnswer(next, next.answer, 0, { withLevel: false })
    server.use(http.get(`${API_URL}/v1/rounds/current`, () => HttpResponse.json({ ...now, items: now.items.map((item, at) => (at === 3 ? { ...item, result: asItemResult(elsewhere) } : item)) })))
    await act(() => queryClient.refetchQueries({ queryKey: key }))
    const total = formatXp(settled + elsewhere.xpAwarded)
    await waitFor(() => {
      expect(counter()).toHaveTextContent(total)
    })
    await new Promise((resolve) => setTimeout(resolve, 600))
    watch.disconnect()
    expect(shown.filter((text) => text !== total)).toEqual([])
    // Nothing celebrates again: no award rises a second time.
    expect(document.querySelectorAll('.moment-chip')).toHaveLength(1)
  })

  it('a summary drawn again after a reload shows its final state calmly, not as if newly earned', async () => {
    roundServer({ open: roundWith({ answered: 7 }) })
    const view = renderRound()
    await finishHere()
    const first = screen.getByRole('region', { name: 'Round complete' })
    await waitFor(() => {
      expect(first).toHaveAttribute('data-motion', 'running')
    })
    view.unmount()
    server.use(
      http.get(`${API_URL}/v1/rounds/current`, () => problem(404, 'not_found')),
      http.post(`${API_URL}/v1/rounds/:roundId/completion`, ({ params }) => HttpResponse.json({ ...summaryOf({ xpBefore: regularLearner.totalXp }), roundId: String(params['roundId']) })),
    )
    renderRound()
    await heading('Round complete')
    const again = screen.getByRole('region', { name: 'Round complete' })
    expect(again).toHaveAttribute('data-motion', 'still')
    await new Promise((resolve) => setTimeout(resolve, 100))
    expect(again).toHaveAttribute('data-motion', 'still')
  })
})

describe('a start decided on what the server says now', () => {
  it('waits for this visit’s read before starting, so a round another device opened is resumed, not abandoned', async () => {
    const calls = roundServer()
    const gate = deferred()
    const { router } = renderRound()
    expect(await screen.findByRole('heading', { level: 1, name: 'No round in progress' })).toBeInTheDocument()

    // Home asks for a round while the cache still says none is open; meanwhile another device opened one.
    server.use(
      http.get(`${API_URL}/v1/rounds/current`, async () => {
        await gate.promise
        return HttpResponse.json(roundWith({ answered: 3 }))
      }),
    )
    await act(() => router.navigate('/app'))
    await act(() => router.navigate('/app/round', { state: { start: true } }))
    await new Promise((resolve) => setTimeout(resolve, 150))
    expect(calls.starts).toEqual([])
    // The cached "none" is not offered as a decision either.
    expect(screen.queryByRole('button', { name: 'Start a round' })).toBeNull()

    gate.release()
    expect(await heading('Message 4 of 8')).toBeInTheDocument()
    expect(calls.starts).toEqual([])
  })

  it('still starts after a fresh read finds nothing open', async () => {
    const calls = roundServer()
    const { router } = renderRound()
    await screen.findByRole('heading', { level: 1, name: 'No round in progress' })
    await act(() => router.navigate('/app'))
    await act(() => router.navigate('/app/round', { state: { start: true } }))
    expect(await heading('Message 1 of 8')).toBeInTheDocument()
    expect(calls.starts).toHaveLength(1)
  })

  it('does not let an older read replace an answer recorded while it was on its way', async () => {
    roundServer({ open: roundWith() })
    const { queryClient } = renderRound()
    await heading('Message 1 of 8')

    const gate = deferred()
    server.use(
      http.get(`${API_URL}/v1/rounds/current`, async () => {
        const stale = roundWith()
        await gate.promise
        return HttpResponse.json(stale)
      }),
    )
    const key = queryKeys.currentRound(TEST_USER.userId)
    const refetch = queryClient.refetchQueries({ queryKey: key })
    await userEvent.click(screen.getByRole('button', { name: 'Phishing' }))
    expect(await screen.findByRole('heading', { name: 'Correct' })).toBeInTheDocument()

    gate.release()
    await refetch
    expect(queryClient.getQueryData<Round | null>(key)?.items[0]?.result).toBeDefined()
    expect(screen.getByRole('heading', { name: 'Correct' })).toBeInTheDocument()
  })

  it('does not let an older read replace the round that was just started', async () => {
    const calls = roundServer()
    const { queryClient } = renderRound()
    await userEvent.click(await screen.findByRole('button', { name: 'Start a round' }))
    await heading('Message 1 of 8')
    const key = queryKeys.currentRound(TEST_USER.userId)
    const started = queryClient.getQueryData<Round | null>(key)
    expect(started?.id).toBe(calls.starts[0]?.roundId)

    // A read that began before the start answered "none", and answers last.
    const gate = deferred()
    server.use(
      http.get(`${API_URL}/v1/rounds/current`, async () => {
        await gate.promise
        return problem(404, 'not_found')
      }),
    )
    const refetch = queryClient.refetchQueries({ queryKey: key })
    queryClient.setQueryData(key, { ...started, id: 'round-written-meanwhile' })
    gate.release()
    await refetch
    expect(queryClient.getQueryData<Round | null>(key)?.id).toBe('round-written-meanwhile')
  })
})

describe('the next round after a start that may have gone through', () => {
  async function toSummary() {
    const calls = roundServer({ open: roundWith({ answered: 8 }) })
    renderRound()
    await userEvent.click(await screen.findByRole('button', { name: 'See your results' }))
    await screen.findByRole('heading', { level: 1, name: 'Round complete' })
    return calls
  }

  it.each([
    ['the network drops', () => HttpResponse.error(), 'Could not reach PhishAI.'],
    ['the service answers 503', () => problem(503, 'service_unavailable'), 'PhishAI is busy right now'],
    ['the gateway answers 504', () => gatewayError(504, 'Gateway Timeout'), 'PhishAI could not confirm that your round started'],
  ])('retries with the same round id when %s, and shows the error on the summary', async (_, fail, message) => {
    const calls = await toSummary()
    const ids: string[] = []
    let started = false
    server.use(
      http.post(`${API_URL}/v1/rounds`, async ({ request }) => {
        const { roundId } = (await request.json()) as { roundId: string }
        ids.push(roundId)
        // The server started the round, then the answer was lost.
        if (!started) {
          started = true
          return fail()
        }
        return HttpResponse.json({ round: { ...roundWith(), id: roundId } }, { status: 200 })
      }),
    )
    await userEvent.click(screen.getByRole('button', { name: 'Next round' }))
    expect(await screen.findByRole('alert')).toHaveTextContent(message)
    expect(screen.getByRole('heading', { level: 1, name: 'Round complete' })).toBeInTheDocument()

    await userEvent.click(screen.getByRole('button', { name: 'Next round' }))
    expect(await heading('Message 1 of 8')).toBeInTheDocument()
    expect(ids).toHaveLength(2)
    expect(ids[1]).toBe(ids[0])
    expect(calls.starts).toEqual([])
  })

  it.each([
    ['a refusal that says nothing about an earlier try (400)', () => problem(400, 'validation_error')],
    ['a throttle (429)', () => gatewayError(429, 'Too Many Requests')],
    ['a success whose body breaks the contract', () => HttpResponse.json({ round: { id: 'not a round' } }, { status: 201 })],
    ['a success that is not JSON', () => new HttpResponse('ok', { status: 201, headers: { 'Content-Type': 'text/plain' } })],
  ])('keeps the id after %s: the round may have started', async (_, fail) => {
    await toSummary()
    const ids: string[] = []
    server.use(
      http.post(`${API_URL}/v1/rounds`, async ({ request }) => {
        const { roundId } = (await request.json()) as { roundId: string }
        ids.push(roundId)
        return ids.length === 1 ? fail() : HttpResponse.json({ round: { ...roundWith(), id: roundId } }, { status: 200 })
      }),
    )
    await userEvent.click(screen.getByRole('button', { name: 'Next round' }))
    expect(await screen.findByRole('alert')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Next round' }))
    expect(await heading('Message 1 of 8')).toBeInTheDocument()
    expect(ids).toHaveLength(2)
    expect(ids[1]).toBe(ids[0])
  })

  it('chooses a new id for the round after one that started', async () => {
    const calls = roundServer({ open: roundWith({ answered: 8 }) })
    renderRound({ start: true })
    await userEvent.click(await screen.findByRole('button', { name: 'See your results' }))
    await userEvent.click(await screen.findByRole('button', { name: 'Next round' }))
    await heading('Message 1 of 8')
    expect(calls.starts).toHaveLength(1)
    const first = calls.starts[0]?.roundId
    // Play it through and start another: a new id, or the API would return the round just finished.
    for (let index = 0; index < 8; index++) {
      await userEvent.click(await screen.findByRole('button', { name: 'Phishing' }))
      await userEvent.click(await screen.findByRole('button', { name: index === 7 ? 'See your results' : 'Next message' }))
    }
    await userEvent.click(await screen.findByRole('button', { name: 'Next round' }))
    await heading('Message 1 of 8')
    expect(calls.starts).toHaveLength(2)
    expect(calls.starts[1]?.roundId).not.toBe(first)
  })
})

describe('focus never falls to the page', () => {
  /** The learner moves on while something is on its way: to a link in the header. */
  function moveFocusAway(): HTMLElement {
    const [link] = screen.getAllByRole('link', { name: 'Progress' })
    if (!link) throw new Error('No Progress link.')
    link.focus()
    return link
  }

  describe.each([
    ['left the window', false],
    ['left the window and came back', true],
  ])('when the learner %s while waiting', (_, cameBack) => {
    function leaveWindow() {
      window.dispatchEvent(new FocusEvent('blur'))
      if (cameBack) {
        window.dispatchEvent(new FocusEvent('focus'))
        document.body.dispatchEvent(new FocusEvent('focusin', { bubbles: true }))
      }
    }

    it('a start does not move focus to the round', async () => {
      roundServer()
      const gate = deferred()
      server.use(
        http.post(`${API_URL}/v1/rounds`, async ({ request }) => {
          await gate.promise
          const { roundId } = (await request.json()) as { roundId: string }
          return HttpResponse.json({ round: { ...roundWith(), id: roundId } }, { status: 201 })
        }),
      )
      renderRound()
      await userEvent.click(await screen.findByRole('button', { name: 'Start a round' }))
      await screen.findByRole('status', { name: 'Starting your round' })
      leaveWindow()
      gate.release()
      const first = await heading('Message 1 of 8')
      await new Promise((resolve) => setTimeout(resolve, 50))
      expect(first).not.toHaveFocus()
    })

    it('the completion does not move focus to the summary', async () => {
      roundServer({ open: roundWith({ answered: 8 }) })
      const gate = deferred()
      server.use(
        http.post(`${API_URL}/v1/rounds/:roundId/completion`, async ({ params }) => {
          await gate.promise
          return HttpResponse.json({ ...summaryOf({ xpBefore: regularLearner.totalXp }), roundId: String(params['roundId']) })
        }),
      )
      renderRound()
      await userEvent.click(await screen.findByRole('button', { name: 'See your results' }))
      leaveWindow()
      gate.release()
      const summary = await heading('Round complete')
      await new Promise((resolve) => setTimeout(resolve, 50))
      expect(summary).not.toHaveFocus()
    })
  })

  /** A press that moves no DOM focus (a switch, or a screen reader activating a control): the theme toggle in the header. */
  function pressWithoutMovingFocus() {
    const [toggle] = screen.getAllByRole('button', { name: /^Switch to .* theme$/ })
    if (!toggle) throw new Error('No theme toggle.')
    act(() => {
      toggle.click()
    })
  }
  /** Whether a polite status says what a declined handoff would have shown. */
  const announced = (text: string | RegExp) =>
    screen.getAllByRole('status').some((element) => (typeof text === 'string' ? element.textContent === text : text.test(element.textContent)))

  describe('a newer press that moves no focus while waiting (a switch, a screen reader activating another control)', () => {
    it('keeps the round a start opens from taking focus, and announces it instead', async () => {
      roundServer()
      const gate = deferred()
      server.use(
        http.post(`${API_URL}/v1/rounds`, async ({ request }) => {
          await gate.promise
          const { roundId } = (await request.json()) as { roundId: string }
          return HttpResponse.json({ round: { ...roundWith(), id: roundId } }, { status: 201 })
        }),
      )
      renderRound()
      await userEvent.click(await screen.findByRole('button', { name: 'Start a round' }))
      await screen.findByRole('status', { name: 'Starting your round' })
      pressWithoutMovingFocus()
      gate.release()
      const first = await heading('Message 1 of 8')
      await new Promise((resolve) => setTimeout(resolve, 50))
      expect(first).not.toHaveFocus()
      await waitFor(() => {
        expect(announced('Message 1 of 8.')).toBe(true)
      })
    })

    it('keeps the summary a completion opens from taking focus, and announces it instead', async () => {
      roundServer({ open: roundWith({ answered: 8 }) })
      const gate = deferred()
      server.use(
        http.post(`${API_URL}/v1/rounds/:roundId/completion`, async ({ params }) => {
          await gate.promise
          return HttpResponse.json({ ...summaryOf({ xpBefore: regularLearner.totalXp }), roundId: String(params['roundId']) })
        }),
      )
      renderRound()
      await userEvent.click(await screen.findByRole('button', { name: 'See your results' }))
      pressWithoutMovingFocus()
      gate.release()
      const summary = await heading('Round complete')
      await new Promise((resolve) => setTimeout(resolve, 50))
      expect(summary).not.toHaveFocus()
      await waitFor(() => {
        expect(announced(/^Round complete\. \d+ of \d+ right/)).toBe(true)
      })
    })
  })

  describe('a screen starts at the top of the page only when it takes focus', () => {
    /** The page scrolled down to the last message's feedback; scrollTo watched. */
    function scrolledDown() {
      Object.defineProperty(window, 'scrollY', { value: 640, configurable: true })
      return vi.spyOn(window, 'scrollTo').mockImplementation(() => undefined)
    }
    function completionHeld() {
      roundServer({ open: roundWith({ answered: 8 }) })
      const gate = deferred()
      server.use(
        http.post(`${API_URL}/v1/rounds/:roundId/completion`, async ({ params }) => {
          await gate.promise
          return HttpResponse.json({ ...summaryOf({ xpBefore: regularLearner.totalXp }), roundId: String(params['roundId']) })
        }),
      )
      return gate
    }
    const toTop: unknown = expect.objectContaining({ top: 0 })

    it('the summary whose heading takes focus starts at the top', async () => {
      const gate = completionHeld()
      renderRound()
      ;(await screen.findByRole('button', { name: 'See your results' })).focus()
      await userEvent.keyboard('{Enter}')
      const scrollTo = scrolledDown()
      try {
        gate.release()
        expect(await heading('Round complete')).toHaveFocus()
        expect(scrollTo).toHaveBeenCalledWith(toTop)
      } finally {
        Object.defineProperty(window, 'scrollY', { value: 0, configurable: true })
      }
    })

    it('the summary leaves the page where the learner is when they moved focus while it was on its way', async () => {
      const gate = completionHeld()
      renderRound()
      await userEvent.click(await screen.findByRole('button', { name: 'See your results' }))
      // The learner moved on to a control in the footer while the results were added up.
      const footerLink = document.querySelector<HTMLElement>('footer a[href]')
      if (!footerLink) throw new Error('No footer link.')
      act(() => {
        footerLink.focus()
      })
      const scrollTo = scrolledDown()
      try {
        gate.release()
        await heading('Round complete')
        await new Promise((resolve) => setTimeout(resolve, 50))
        expect(footerLink).toHaveFocus()
        expect(scrollTo).not.toHaveBeenCalledWith(toTop)
      } finally {
        Object.defineProperty(window, 'scrollY', { value: 0, configurable: true })
      }
    })
  })

  describe('the ordinary keyboard path, with the response held', () => {
    it('Start pressed with the keyboard lands on the round, with nothing announced over it', async () => {
      roundServer()
      const gate = deferred()
      server.use(
        http.post(`${API_URL}/v1/rounds`, async ({ request }) => {
          await gate.promise
          const { roundId } = (await request.json()) as { roundId: string }
          return HttpResponse.json({ round: { ...roundWith(), id: roundId } }, { status: 201 })
        }),
      )
      renderRound()
      ;(await screen.findByRole('button', { name: 'Start a round' })).focus()
      await userEvent.keyboard('{Enter}')
      await screen.findByRole('status', { name: 'Starting your round' })
      gate.release()
      expect(await heading('Message 1 of 8')).toHaveFocus()
      expect(announced('Message 1 of 8.')).toBe(false)
    })

    it('See your results pressed with the keyboard lands on the summary, with nothing announced over it', async () => {
      roundServer({ open: roundWith({ answered: 8 }) })
      const gate = deferred()
      server.use(
        http.post(`${API_URL}/v1/rounds/:roundId/completion`, async ({ params }) => {
          await gate.promise
          return HttpResponse.json({ ...summaryOf({ xpBefore: regularLearner.totalXp }), roundId: String(params['roundId']) })
        }),
      )
      renderRound()
      ;(await screen.findByRole('button', { name: 'See your results' })).focus()
      await userEvent.keyboard('{Enter}')
      gate.release()
      expect(await heading('Round complete')).toHaveFocus()
      expect(announced(/^Round complete\./)).toBe(false)
    })

    it('on a first load, lands on the round once its read arrives', async () => {
      roundServer({ open: roundWith({ answered: 1 }) })
      const gate = deferred()
      server.use(
        http.get(`${API_URL}/v1/rounds/current`, async () => {
          await gate.promise
          return HttpResponse.json(roundWith({ answered: 1 }))
        }),
      )
      renderRound()
      await screen.findByRole('status', { name: 'Loading your round' })
      gate.release()
      expect(await heading('Message 2 of 8')).toHaveFocus()
    })
  })

  it('is not taken back when the learner moved on while the next round started', async () => {
    roundServer({ open: roundWith({ answered: 8 }) })
    renderRound()
    await userEvent.click(await screen.findByRole('button', { name: 'See your results' }))
    await heading('Round complete')
    const gate = deferred()
    server.use(
      http.post(`${API_URL}/v1/rounds`, async ({ request }) => {
        await gate.promise
        const { roundId } = (await request.json()) as { roundId: string }
        return HttpResponse.json({ round: { ...roundWith(), id: roundId } }, { status: 201 })
      }),
    )
    await userEvent.click(screen.getByRole('button', { name: 'Next round' }))
    await screen.findByRole('status', { name: 'Starting your round' })
    const moved = moveFocusAway()
    gate.release()
    await heading('Message 1 of 8')
    await new Promise((resolve) => setTimeout(resolve, 50))
    expect(document.activeElement).toBe(moved)
  })

  it('is not taken back when the learner went to the main region (Skip to content) while the round started', async () => {
    roundServer()
    const gate = deferred()
    server.use(
      http.post(`${API_URL}/v1/rounds`, async ({ request }) => {
        await gate.promise
        const { roundId } = (await request.json()) as { roundId: string }
        return HttpResponse.json({ round: { ...roundWith(), id: roundId } }, { status: 201 })
      }),
    )
    renderRound()
    await userEvent.click(await screen.findByRole('button', { name: 'Start a round' }))
    await screen.findByRole('status', { name: 'Starting your round' })
    // The skip link, then where it leads (the browser focuses the target of #main).
    screen.getByRole('link', { name: 'Skip to content' }).focus()
    const main = screen.getByRole('main')
    main.focus()
    gate.release()
    await heading('Message 1 of 8')
    await new Promise((resolve) => setTimeout(resolve, 50))
    expect(document.activeElement).toBe(main)
  })

  it('is not taken back when the learner focused the main region directly while the round started', async () => {
    roundServer()
    const gate = deferred()
    server.use(
      http.post(`${API_URL}/v1/rounds`, async ({ request }) => {
        await gate.promise
        const { roundId } = (await request.json()) as { roundId: string }
        return HttpResponse.json({ round: { ...roundWith(), id: roundId } }, { status: 201 })
      }),
    )
    renderRound()
    await userEvent.click(await screen.findByRole('button', { name: 'Start a round' }))
    await screen.findByRole('status', { name: 'Starting your round' })
    const main = screen.getByRole('main')
    main.focus()
    gate.release()
    await heading('Message 1 of 8')
    await new Promise((resolve) => setTimeout(resolve, 50))
    expect(document.activeElement).toBe(main)
  })

  it('is not taken back when the learner moved on while an answer was graded, and is handed over when they did not', async () => {
    roundServer({ open: roundWith() })
    const gate = deferred()
    server.use(
      http.post(`${API_URL}/v1/rounds/:roundId/items/:itemId/answer`, async () => {
        await gate.promise
        return HttpResponse.json(gradedAnswer(FIRST_PLANNED, 'phishing', regularLearner.totalXp))
      }),
    )
    renderRound()
    await heading('Message 1 of 8')
    await userEvent.click(screen.getByRole('button', { name: 'Phishing' }))
    const moved = moveFocusAway()
    gate.release()
    await screen.findByRole('heading', { level: 2, name: 'Correct' })
    await new Promise((resolve) => setTimeout(resolve, 50))
    expect(document.activeElement).toBe(moved)
    // The outcome the heading would have said is announced instead, with the rest of the answer's moment, once.
    expect(screen.getAllByRole('status').some((element) => element.textContent === 'Correct. This was phishing. +10 XP. 1 of 8 answered.')).toBe(true)

    // Next message, pressed and not moved from: focus goes to the next message's heading.
    await userEvent.click(screen.getByRole('button', { name: 'Next message' }))
    expect(await heading('Message 2 of 8')).toBe(document.activeElement)
  })

  it('is not taken back when the learner moved on while the start found preparing was needed', async () => {
    roundServer()
    const start = deferred()
    const fill = deferred()
    server.use(
      http.post(`${API_URL}/v1/rounds`, async () => {
        await start.promise
        return problem(409, 'pool_exhausted', { practice: preparingPractice })
      }),
      http.post(`${API_URL}/v1/practice-pool/items`, async () => {
        await fill.promise
        return HttpResponse.json({ itemsNeeded: 2 }, { status: 201 })
      }),
    )
    renderRound()
    await userEvent.click(await screen.findByRole('button', { name: 'Start a round' }))
    await screen.findByRole('status', { name: 'Starting your round' })
    const moved = moveFocusAway()
    start.release()
    await heading('Preparing your round')
    await new Promise((resolve) => setTimeout(resolve, 50))
    expect(document.activeElement).toBe(moved)
    fill.release()
  })

  it('lands on the heading of the message a round opens at, including a resumed one', async () => {
    roundServer({ open: roundWith({ answered: 3 }) })
    renderRound()
    expect(await heading('Message 4 of 8')).toHaveFocus()
  })

  it('stays on the page while the next round starts, then lands on its first message', async () => {
    roundServer({ open: roundWith({ answered: 8 }) })
    renderRound()
    await userEvent.click(await screen.findByRole('button', { name: 'See your results' }))
    expect(await heading('Round complete')).toHaveFocus()

    const gate = deferred()
    server.use(
      http.post(`${API_URL}/v1/rounds`, async ({ request }) => {
        await gate.promise
        const { roundId } = (await request.json()) as { roundId: string }
        return HttpResponse.json({ round: { ...roundWith(), id: roundId } }, { status: 201 })
      }),
    )
    await userEvent.click(screen.getByRole('button', { name: 'Next round' }))
    await screen.findByRole('status', { name: 'Starting your round' })
    expect(document.activeElement).not.toBe(document.body)
    gate.release()
    expect(await heading('Message 1 of 8')).toHaveFocus()
  })

  it('moves to the heading of a screen that replaces the button that was pressed', async () => {
    roundServer({ open: roundWith({ answered: 2, status: 'expired' }) })
    const gate = deferred()
    server.use(
      http.post(`${API_URL}/v1/rounds`, async () => {
        await gate.promise
        return problem(400, 'validation_error')
      }),
    )
    renderRound()
    expect(await heading('This round timed out')).toHaveFocus()
    await userEvent.click(screen.getByRole('button', { name: 'Start a new round' }))
    // The start replaces the panel while it is on its way, so the button that was pressed is gone.
    await screen.findByRole('status', { name: 'Starting your round' })
    gate.release()
    expect(await screen.findByRole('alert')).toBeInTheDocument()
    expect(screen.getByRole('heading', { level: 1, name: 'This round timed out' })).toHaveFocus()
  })

  it('moves to the heading when preparing begins', async () => {
    roundServer()
    // The first scenario takes its time, so this page stays the one on screen.
    const gate = deferred()
    server.use(
      http.post(`${API_URL}/v1/rounds`, () => problem(409, 'pool_exhausted', { practice: preparingPractice })),
      http.post(`${API_URL}/v1/practice-pool/items`, async () => {
        await gate.promise
        return HttpResponse.json({ itemsNeeded: 2 }, { status: 201 })
      }),
    )
    renderRound({ start: true })
    expect(await heading('Preparing your round')).toHaveFocus()
    gate.release()
  })
})

describe('a round that was finished', () => {
  it('is completed and its rewards shown, not called timed out and replaced, when Home asks for another', async () => {
    const calls = roundServer({ open: roundWith({ answered: 8, status: 'expired' }) })
    renderRound({ start: true })
    expect(await heading('All 8 answered')).toBeInTheDocument()
    expect(calls.starts).toEqual([])
    await userEvent.click(screen.getByRole('button', { name: 'See your results' }))
    expect(await heading('Round complete')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Next round' })).toBeEnabled()
    expect(calls.starts).toEqual([])
  })

  it('goes to the round a start opened when it closed a finished one, after showing that one’s rewards', async () => {
    const calls = roundServer({ open: roundWith({ answered: 2, status: 'expired' }) })
    server.use(
      http.post(`${API_URL}/v1/rounds`, async ({ request }) => {
        const { roundId } = (await request.json()) as { roundId: string }
        calls.starts.push({ roundId, timeZone: '' })
        // Another device answered the rest in the meantime: the start closed a round that counted.
        return HttpResponse.json({ round: { ...roundWith(), id: roundId }, closedRound: summaryOf({ xpBefore: regularLearner.totalXp }) }, { status: 201 })
      }),
    )
    renderRound()
    await userEvent.click(await screen.findByRole('button', { name: 'Start a new round' }))
    expect(await heading('Round complete')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Next round' }))
    expect(await heading('Message 1 of 8')).toBeInTheDocument()
    expect(calls.starts).toHaveLength(1)
  })
})

describe('the summary after a reload', () => {
  async function finishRound() {
    const calls = roundServer({ open: roundWith({ answered: 8 }) })
    const view = renderRound()
    await userEvent.click(await screen.findByRole('button', { name: 'See your results' }))
    await heading('Round complete')
    return { calls, view }
  }

  it('is drawn again from the recorded completion', async () => {
    const { view } = await finishRound()
    view.unmount()
    let completions = 0
    server.use(
      http.get(`${API_URL}/v1/rounds/current`, () => problem(404, 'not_found')),
      http.post(`${API_URL}/v1/rounds/:roundId/completion`, ({ params }) => {
        completions += 1
        return HttpResponse.json({ ...summaryOf({ xpBefore: regularLearner.totalXp }), roundId: String(params['roundId']) })
      }),
    )
    renderRound()
    expect(await heading('Round complete')).toBeInTheDocument()
    expect(completions).toBe(1)
    expect(screen.getByRole('button', { name: 'Next round' })).toBeEnabled()
  })

  it('is not drawn again once the learner left it for Home', async () => {
    const { view } = await finishRound()
    const homes = screen.getAllByRole('link', { name: 'Home' })
    await userEvent.click(homes[homes.length - 1] ?? homes[0] ?? document.body)
    view.unmount()
    server.use(http.get(`${API_URL}/v1/rounds/current`, () => problem(404, 'not_found')))
    renderRound()
    expect(await heading('No round in progress')).toBeInTheDocument()
  })

  it('is dropped when the account changes, and never offered to the next one', async () => {
    roundServer()
    const auth = createFakeAuth({ signedIn: true })
    renderApp('/app/round', { auth })
    await screen.findByRole('heading', { level: 1, name: 'No round in progress' })
    window.sessionStorage.setItem(`phishai-last-round:${TEST_USER.userId}`, ROUND_ID)
    auth.switchUser({ userId: 'sub-bob', email: 'bob@example.com' })
    act(() => {
      window.dispatchEvent(new StorageEvent('storage', { key: 'CognitoIdentityServiceProvider.client.LastAuthUser' }))
    })
    await waitFor(() => {
      expect(window.sessionStorage.getItem(`phishai-last-round:${TEST_USER.userId}`)).toBeNull()
    })
  })
})

describe('a read of the round that failed', () => {
  /** A first visit read "no round"; the next visit's read fails until `recover` says what the server has now. */
  async function cachedNoneThenFailing() {
    const calls = roundServer()
    const view = renderRound()
    await heading('No round in progress')
    let answer: () => Response = () => problem(503, 'service_unavailable')
    let reads = 0
    server.use(
      http.get(`${API_URL}/v1/rounds/current`, () => {
        reads += 1
        return answer()
      }),
    )
    return {
      calls,
      view,
      reads: () => reads,
      recover: (next: () => Response) => {
        answer = next
      },
    }
  }

  it('shows the error with a retry and offers no start, though the cache still says none is open', async () => {
    const { calls, view } = await cachedNoneThenFailing()
    await act(() => view.router.navigate('/app'))
    await act(() => view.router.navigate('/app/round'))
    expect(await heading('Your round did not load', { timeout: 3000 })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Start/ })).toBeNull()
    expect(screen.queryByRole('heading', { level: 1, name: 'No round in progress' })).toBeNull()
    expect(calls.starts).toEqual([])
  })

  it('does not start what Home asked for on a failed read, and starts once a retry finds nothing open', async () => {
    const { calls, view, recover } = await cachedNoneThenFailing()
    await act(() => view.router.navigate('/app'))
    await act(() => view.router.navigate('/app/round', { state: { start: true } }))
    expect(await heading('Your round did not load', { timeout: 3000 })).toBeInTheDocument()
    await new Promise((resolve) => setTimeout(resolve, 100))
    expect(calls.starts).toEqual([])

    recover(() => problem(404, 'not_found'))
    await userEvent.click(screen.getByRole('button', { name: 'Try again' }))
    expect(await heading('Message 1 of 8')).toBeInTheDocument()
    expect(calls.starts).toHaveLength(1)
  })

  it('resumes, never abandons, a round another device opened when the retry finds it', async () => {
    const { calls, view, recover } = await cachedNoneThenFailing()
    await act(() => view.router.navigate('/app'))
    await act(() => view.router.navigate('/app/round', { state: { start: true } }))
    expect(await heading('Your round did not load', { timeout: 3000 })).toBeInTheDocument()

    const gate = deferred()
    recover(() => HttpResponse.json(roundWith({ answered: 5 })))
    server.use(
      http.get(`${API_URL}/v1/rounds/current`, async () => {
        await gate.promise
        return HttpResponse.json(roundWith({ answered: 5 }))
      }),
    )
    await userEvent.click(screen.getByRole('button', { name: 'Try again' }))
    // While the retry is on its way: loading, and still nothing to start.
    expect(await screen.findByRole('status', { name: 'Loading your round' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Start/ })).toBeNull()
    gate.release()
    expect(await heading('Message 6 of 8')).toBeInTheDocument()
    expect(calls.starts).toEqual([])
  })
})

describe('a later read of the round that fails after one that succeeded', () => {
  /** This visit read "no round"; every read after that fails. */
  async function noneThenFailing() {
    const calls = roundServer()
    const view = renderRound()
    await heading('No round in progress')
    server.use(http.get(`${API_URL}/v1/rounds/current`, () => problem(503, 'service_unavailable')))
    return { calls, view }
  }

  function expectFailedWithoutStart(calls: Calls) {
    expect(screen.queryByRole('heading', { level: 1, name: 'No round in progress' })).toBeNull()
    expect(screen.queryByRole('button', { name: /Start/ })).toBeNull()
    expect(screen.getByRole('button', { name: 'Try again' })).toBeInTheDocument()
    expect(calls.starts).toEqual([])
  }

  it('shows the error with a retry, and no start, when the read on reconnecting fails', async () => {
    const { calls } = await noneThenFailing()
    act(() => {
      onlineManager.setOnline(false)
    })
    act(() => {
      onlineManager.setOnline(true)
    })
    expect(await heading('Your round did not load', { timeout: 3000 })).toBeInTheDocument()
    expectFailedWithoutStart(calls)
  })

  it('shows the error with a retry, and no start, when a refetch fails', async () => {
    const { calls, view } = await noneThenFailing()
    await act(() => view.queryClient.refetchQueries({ queryKey: queryKeys.currentRound(TEST_USER.userId) }))
    expect(await heading('Your round did not load', { timeout: 3000 })).toBeInTheDocument()
    expectFailedWithoutStart(calls)
  })

  it('reads the round again before starting: a start pressed during a refetch that then fails sends nothing', async () => {
    const calls = roundServer()
    const { queryClient } = renderRound()
    await heading('No round in progress')
    const gate = deferred()
    server.use(
      http.get(`${API_URL}/v1/rounds/current`, async () => {
        await gate.promise
        return problem(503, 'service_unavailable')
      }),
    )
    void queryClient.refetchQueries({ queryKey: queryKeys.currentRound(TEST_USER.userId) })
    // The last good read is still shown while the refetch is on its way.
    await userEvent.click(screen.getByRole('button', { name: 'Start a round' }))
    gate.release()
    expect(await heading('Your round did not load', { timeout: 3000 })).toBeInTheDocument()
    expectFailedWithoutStart(calls)
  })

  it('reads the round again before starting: a round another device opened since this screen read is resumed, not abandoned', async () => {
    const calls = roundServer()
    renderRound()
    await heading('No round in progress')
    server.use(http.get(`${API_URL}/v1/rounds/current`, () => HttpResponse.json(roundWith({ answered: 3 }))))
    await userEvent.click(screen.getByRole('button', { name: 'Start a round' }))
    expect(await heading('Message 4 of 8')).toBeInTheDocument()
    expect(calls.starts).toEqual([])
  })
})

describe('known gap, closed by the server-side start precondition (tracked follow-up, contract 1.7.0)', () => {
  // The read before a start narrows the window to one request, but cannot close it: the API
  // closes an open round when a start with another id arrives. When the site sends the
  // precondition, this test must change to expect the round kept and resumed.
  it('TODAY: a round another device opens between the start’s read and its POST is replaced by the new start', async () => {
    roundServer()
    renderRound()
    await heading('No round in progress')
    // The server's round, as the API keeps it: a start with another id closes it.
    let open: Round | null = null
    const replaced: string[] = []
    const snapshot = deferred()
    const held = deferred()
    server.use(
      http.get(`${API_URL}/v1/rounds/current`, async () => {
        // The read has seen "none"; its answer is held while another device opens a round.
        snapshot.release()
        await held.promise
        return problem(404, 'not_found')
      }),
      http.post(`${API_URL}/v1/rounds`, async ({ request }) => {
        const { roundId } = (await request.json()) as { roundId: string }
        if (open && open.id !== roundId) replaced.push(open.id)
        open = { ...roundWith(), id: roundId }
        return HttpResponse.json({ round: open }, { status: 201 })
      }),
    )
    await userEvent.click(screen.getByRole('button', { name: 'Start a round' }))
    await snapshot.promise
    const otherDevice = { ...roundWith({ answered: 3 }), id: 'round-other-device' }
    open = otherDevice
    held.release()
    expect(await heading('Message 1 of 8')).toBeInTheDocument()
    expect(replaced).toEqual([otherDevice.id])
  })
})

describe('the summary after a reload, when reading it back fails', () => {
  const KEY = `phishai-last-round:${TEST_USER.userId}`

  function remembered(completion: () => Response) {
    window.sessionStorage.setItem(KEY, ROUND_ID)
    let completions = 0
    let answer = completion
    server.use(
      http.get(`${API_URL}/v1/rounds/current`, () => problem(404, 'not_found')),
      http.post(`${API_URL}/v1/rounds/:roundId/completion`, () => {
        completions += 1
        return answer()
      }),
    )
    return {
      completions: () => completions,
      recover: (next: () => Response) => {
        answer = next
      },
    }
  }

  it.each([
    ['the service is busy', () => problem(503, 'service_unavailable')],
    ['the network fails', () => HttpResponse.error()],
    ['it is throttled', () => gatewayError(429, 'Too Many Requests')],
    ['the server fails', () => problem(500, 'internal_error')],
  ])('keeps the round and offers a retry when %s, never a start', async (_, failure) => {
    const { recover } = remembered(failure)
    renderRound()
    expect(await heading('Your results did not load', { timeout: 3000 })).toBeInTheDocument()
    expect(window.sessionStorage.getItem(KEY)).toBe(ROUND_ID)
    expect(screen.queryByRole('button', { name: /Start/ })).toBeNull()

    recover(() => HttpResponse.json({ ...summaryOf({ xpBefore: regularLearner.totalXp }), roundId: ROUND_ID }))
    await userEvent.click(screen.getByRole('button', { name: 'Try again' }))
    expect(await heading('Round complete')).toBeInTheDocument()
    expect(window.sessionStorage.getItem(KEY)).toBe(ROUND_ID)
  })

  it('shows that it is loading, not a start, while the completion is read back', async () => {
    const gate = deferred()
    window.sessionStorage.setItem(KEY, ROUND_ID)
    server.use(
      http.get(`${API_URL}/v1/rounds/current`, () => problem(404, 'not_found')),
      http.post(`${API_URL}/v1/rounds/:roundId/completion`, async () => {
        await gate.promise
        return HttpResponse.json({ ...summaryOf({ xpBefore: regularLearner.totalXp }), roundId: ROUND_ID })
      }),
    )
    renderRound()
    expect(await screen.findByRole('status', { name: 'Loading your results' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Start/ })).toBeNull()
    gate.release()
    expect(await heading('Round complete')).toBeInTheDocument()
  })

  it('forgets the round only when the API says no such completion exists', async () => {
    const { completions } = remembered(() => problem(404, 'not_found'))
    renderRound()
    expect(await heading('No round in progress')).toBeInTheDocument()
    expect(window.sessionStorage.getItem(KEY)).toBeNull()
    expect(completions()).toBe(1)
  })
})

describe('who celebrates a completed round', () => {
  const stage = () => screen.getByRole('region', { name: 'Round complete' })
  /** The XP the summary shows, as drawn (the count up's figure). */
  const xpShown = () => stage().querySelector('.heading-3 > span[aria-hidden]')?.textContent ?? ''
  const reloadWithRoundClosed = () => {
    server.use(
      http.get(`${API_URL}/v1/rounds/current`, () => problem(404, 'not_found')),
      http.post(`${API_URL}/v1/rounds/:roundId/completion`, ({ params }) => HttpResponse.json({ ...summaryOf({ xpBefore: regularLearner.totalXp }), roundId: String(params['roundId']) })),
    )
    return renderRound()
  }
  /** Calm, and complete at once: the final XP from the first frame, nothing held back for a celebration. */
  async function expectStill() {
    await heading('Round complete')
    expect(stage()).toHaveAttribute('data-motion', 'still')
    expect(xpShown()).toBe(formatAward(summaryOf({ xpBefore: regularLearner.totalXp }).xp.total))
    await new Promise((resolve) => setTimeout(resolve, 200))
    expect(stage()).toHaveAttribute('data-motion', 'still')
  }

  it('celebrates in the page that answered the round’s last message and whose own completion request returned', async () => {
    roundServer({ open: roundWith({ answered: 7 }) })
    renderRound()
    await finishHere()
    await heading('Round complete')
    await waitFor(() => {
      expect(stage()).toHaveAttribute('data-motion', 'running')
    })
  })

  it('shows still a round this page did not finish with its own answers: See your results on a round found already answered', async () => {
    // Answered to the end elsewhere (another tab or device), or here before a reload: this page only asks for the results.
    roundServer({ open: roundWith({ answered: 8 }) })
    renderRound()
    await userEvent.click(await screen.findByRole('button', { name: 'See your results' }))
    await expectStill()
  })

  it('shows still a summary reached by navigating back to a completed round, and never celebrates it twice in one page', async () => {
    roundServer({ open: roundWith({ answered: 7 }) })
    const view = renderRound()
    await finishHere()
    await waitFor(() => {
      expect(stage()).toHaveAttribute('data-motion', 'running')
    })
    view.unmount()
    reloadWithRoundClosed()
    await expectStill()
  })

  it('keeps the summary through a reload while the completion was on its way, and shows it still there', async () => {
    let closed = false
    const never = deferred()
    roundServer({ open: roundWith({ answered: 7 }) })
    server.use(
      http.post(`${API_URL}/v1/rounds/:roundId/completion`, async () => {
        // The server closes the round, then its answer never arrives: the learner reloads first.
        closed = true
        await never.promise
        return HttpResponse.json(summaryOf({ xpBefore: regularLearner.totalXp }))
      }),
    )
    const before = renderRound()
    await finishHere()
    await waitFor(() => {
      expect(closed).toBe(true)
    })
    before.unmount()
    reloadWithRoundClosed()
    // This page cannot know its own request closed the round: the summary is all there, calm.
    await expectStill()
    never.release()
  })

  it('keeps the summary through a network failure after the server closed the round, and shows it still after a reload (Codex’s review of #32)', async () => {
    let closed = false
    roundServer({ open: roundWith({ answered: 7 }) })
    server.use(
      http.post(`${API_URL}/v1/rounds/:roundId/completion`, () => {
        // The server closes the round, then the connection drops before its answer.
        closed = true
        return HttpResponse.error()
      }),
    )
    const before = renderRound()
    await finishHere()
    await waitFor(() => {
      expect(closed).toBe(true)
    })
    before.unmount()
    reloadWithRoundClosed()
    await expectStill()
  })

  it('shows still a round whose last message another page answered, even when this page’s own earlier answer returns after a refetch brought every answer (Codex’s third pass on #32)', async () => {
    let round: Round | null = roundWith()
    const held = deferred()
    const first = PLANNED[0]?.scenario.id ?? ''
    server.use(
      http.get(`${API_URL}/v1/rounds/current`, () => (round ? HttpResponse.json(round) : problem(404, 'not_found'))),
      http.post(`${API_URL}/v1/rounds/:roundId/items/:itemId/answer`, async ({ params, request }) => {
        const { verdict } = (await request.json()) as { verdict: Verdict }
        const index = round?.items.findIndex((item) => item.scenario.id === params['itemId']) ?? -1
        const planned = PLANNED[index]
        if (!round || !planned) return problem(404, 'not_found')
        const result = gradedAnswer(planned, verdict, regularLearner.totalXp)
        // Recorded at once; this page's answer to message 1 is held on its way back.
        round = { ...round, items: round.items.map((item, at) => (at === index ? { ...item, result: asItemResult(result) } : item)) }
        if (params['itemId'] === first) await held.promise
        return HttpResponse.json(result)
      }),
      http.post(`${API_URL}/v1/rounds/:roundId/completion`, ({ params }) => {
        round = null
        return HttpResponse.json({ ...summaryOf({ xpBefore: regularLearner.totalXp }), roundId: String(params['roundId']) })
      }),
    )
    const { queryClient } = renderRound()
    await heading('Message 1 of 8')
    await userEvent.click(screen.getByRole('button', { name: 'Phishing' }))
    // Another page answers messages 2 to 8, and this page reads the round again: every answer is in its cache.
    await waitFor(() => {
      expect(round?.items[0]?.result).toBeDefined()
    })
    const now = round as Round | null
    if (!now) throw new Error('No round.')
    round = { ...now, items: now.items.map((item, at) => (at === 0 ? item : { ...item, result: asItemResult(gradedAnswer(PLANNED[at] ?? FIRST_PLANNED, PLANNED[at]?.answer ?? 'phishing', 0, { withLevel: false })) })) }
    await act(() => queryClient.refetchQueries({ queryKey: queryKeys.currentRound(TEST_USER.userId) }))
    held.release()
    await userEvent.click(await screen.findByRole('button', { name: 'See your results' }))
    await expectStill()
  })

  it('shows still a round whose last message this page answered after another page already had: the server kept the other verdict', async () => {
    roundServer({ open: roundWith({ answered: 7 }) })
    const last = PLANNED[7]
    if (!last) throw new Error('No last item.')
    server.use(
      // The server keeps the first answer and returns it: legitimate, though this page sent phishing.
      http.post(`${API_URL}/v1/rounds/:roundId/items/:itemId/answer`, () => HttpResponse.json(gradedAnswer(last, 'legitimate', regularLearner.totalXp))),
    )
    renderRound()
    await finishHere()
    await expectStill()
  })

  it('celebrates when the response to this page’s last answer was lost and a retry with the other verdict returns the one this page sent first (Codex’s fourth pass on #32)', async () => {
    roundServer({ open: roundWith({ answered: 7 }) })
    const last = PLANNED[7]
    if (!last) throw new Error('No last item.')
    let recorded: Verdict | null = null
    server.use(
      http.post(`${API_URL}/v1/rounds/:roundId/items/:itemId/answer`, async ({ request }) => {
        const { verdict } = (await request.json()) as { verdict: Verdict }
        // The server keeps the first answer; the response to it is lost on the way back.
        if (recorded === null) {
          recorded = verdict
          return HttpResponse.error()
        }
        return HttpResponse.json(gradedAnswer(last, recorded, regularLearner.totalXp))
      }),
    )
    renderRound()
    await userEvent.click(await screen.findByRole('button', { name: 'Phishing' }))
    // The learner tries again, with the other verdict this time: the server answers with the one it kept, this page's own first answer.
    await userEvent.click(await screen.findByRole('button', { name: 'Legitimate' }))
    await userEvent.click(await screen.findByRole('button', { name: 'See your results' }))
    expect(recorded).toBe('phishing')
    await heading('Round complete')
    await waitFor(() => {
      expect(stage()).toHaveAttribute('data-motion', 'running')
    })
  })

  /**
   * The last message's answer, sent twice from this page: the first try gets `first`, and the
   * server records `recorded` meanwhile (this page's own first verdict when the first try may have
   * been recorded, another page's when it was refused); the retry, with the other verdict, gets
   * the one the server kept.
   */
  function answerTwice(first: () => Response | Promise<Response>, { recordedBy }: { recordedBy: 'first try' | 'another page' | 'retry' }) {
    roundServer({ open: roundWith({ answered: 7 }) })
    const last = PLANNED[7]
    if (!last) throw new Error('No last item.')
    const sent: Verdict[] = []
    let recorded: Verdict | null = null
    server.use(
      http.post(`${API_URL}/v1/rounds/:roundId/items/:itemId/answer`, async ({ request }) => {
        const { verdict } = (await request.json()) as { verdict: Verdict }
        sent.push(verdict)
        if (sent.length === 1) {
          // Another page records the same verdict while this one is refused (Codex's review of #38).
          if (recordedBy !== 'retry') recorded = 'phishing'
          return first()
        }
        recorded ??= verdict
        return HttpResponse.json(gradedAnswer(last, recorded, regularLearner.totalXp))
      }),
    )
    return { sent, recorded: () => recorded }
  }
  async function retryWithTheOtherVerdict() {
    await userEvent.click(await screen.findByRole('button', { name: 'Phishing' }))
    await userEvent.click(await screen.findByRole('button', { name: 'Legitimate' }))
    await userEvent.click(await screen.findByRole('button', { name: 'See your results' }))
  }

  // A definite refusal of this page's try: nothing of it was recorded (the contract says so, or the
  // application never saw it), so a verdict the server returns later is not this page's own.
  const REFUSALS: [string, () => Response][] = [
    ['a daily quota (429 quota_exceeded)', () => quotaExceeded()],
    ['API Gateway’s throttle (429)', () => gatewayError(429, 'Too Many Requests')],
    ['invalid input (400 validation_error)', () => problem(400, 'validation_error')],
    ['storage busy through the server’s retries (503 service_unavailable: nothing was saved)', () => problem(503, 'service_unavailable', {}, { 'Retry-After': '1' })],
  ]
  it.each(REFUSALS)('shows still when this page’s try was refused by %s and another page recorded the verdict its retry gets back (Codex’s review of #38)', async (_, refusal) => {
    const calls = answerTwice(refusal, { recordedBy: 'another page' })
    renderRound()
    await retryWithTheOtherVerdict()
    expect(calls.sent).toEqual(['phishing', 'legitimate'])
    expect(calls.recorded()).toBe('phishing')
    await expectStill()
  })

  it('shows still when this page’s try was never sent (no token) and another page recorded the verdict its retry gets back', async () => {
    const calls = answerTwice(() => HttpResponse.error(), { recordedBy: 'another page' })
    const auth = createFakeAuth({ signedIn: true })
    renderApp('/app/round', { auth })
    const phishing = await screen.findByRole('button', { name: 'Phishing' })
    // The token cannot be had for this one try, a transient sign in failure: nothing leaves the page.
    auth.getAccessToken.mockRejectedValueOnce(new AuthError('unknown', 'Something went wrong with sign in. Try again in a moment.'))
    await userEvent.click(phishing)
    // Another page records phishing meanwhile; the next request this page sends is its retry.
    server.use(
      http.post(`${API_URL}/v1/rounds/:roundId/items/:itemId/answer`, () => HttpResponse.json(gradedAnswer(PLANNED[7] ?? FIRST_PLANNED, 'phishing', regularLearner.totalXp))),
    )
    await userEvent.click(await screen.findByRole('button', { name: 'Legitimate' }))
    await userEvent.click(await screen.findByRole('button', { name: 'See your results' }))
    expect(calls.sent).toEqual([])
    await expectStill()
  })

  // An outcome that may have been recorded: the server may have kept this try before its answer was lost or unreadable.
  const UNKNOWN: [string, () => Response | Promise<Response>][] = [
    ['the connection dropping', () => HttpResponse.error()],
    ['API Gateway’s own 503 (the application did not answer)', () => gatewayError(503, 'Service Unavailable')],
    ['an internal error (500)', () => problem(500, 'internal_error')],
    ['a success whose body is not JSON', () => new HttpResponse('<html></html>', { status: 200, headers: { 'Content-Type': 'text/html' } })],
  ]
  it.each(UNKNOWN)('celebrates when this page’s try ended in %s and the retry with the other verdict returns the one it sent first', async (_, outcome) => {
    const calls = answerTwice(outcome, { recordedBy: 'first try' })
    renderRound()
    await retryWithTheOtherVerdict()
    expect(calls.sent).toEqual(['phishing', 'legitimate'])
    expect(calls.recorded()).toBe('phishing')
    await heading('Round complete')
    await waitFor(() => {
      expect(stage()).toHaveAttribute('data-motion', 'running')
    })
  })

  it('celebrates a retry that is recorded after this page’s first try was refused', async () => {
    const calls = answerTwice(() => quotaExceeded(), { recordedBy: 'retry' })
    renderRound()
    await retryWithTheOtherVerdict()
    expect(calls.recorded()).toBe('legitimate')
    await heading('Round complete')
    await waitFor(() => {
      expect(stage()).toHaveAttribute('data-motion', 'running')
    })
  })

  it('keeps nothing about celebrations on the device: no storage beyond the remembered round', async () => {
    roundServer({ open: roundWith({ answered: 7 }) })
    renderRound()
    await finishHere()
    await waitFor(() => {
      expect(stage()).toHaveAttribute('data-motion', 'running')
    })
    expect(Object.keys(window.localStorage).filter((key) => !key.startsWith('phishai-sound:'))).toEqual([])
    expect(Object.keys(window.sessionStorage)).toEqual([`phishai-last-round:${TEST_USER.userId}`])
  })
})

describe('known limitation, closed by a completion that says whether this request closed the round (tracked follow-up, a contract change)', () => {
  const stage = () => screen.getByRole('region', { name: 'Round complete' })

  it('TODAY: a second page that also saw the last message as the only one left, answered it with the same verdict and sent its completion celebrates too (the amounts are the same)', async () => {
    // The first page answers the last message and completes the round: it celebrates.
    roundServer({ open: roundWith({ answered: 7 }) })
    const first = renderRound()
    await finishHere()
    await waitFor(() => {
      expect(stage()).toHaveAttribute('data-motion', 'running')
    })
    first.unmount()
    // A second page (another tab or device) that read the round at its last message: the API
    // keeps the first answer and answers this one the same way, and the completion is an
    // idempotent replay, answered like the first. Nothing in the response says this request did
    // not close the round, so this page cannot tell, and celebrates as well.
    window.sessionStorage.clear()
    roundServer({ open: roundWith({ answered: 7 }) })
    renderRound()
    await finishHere()
    await heading('Round complete')
    await waitFor(() => {
      expect(stage()).toHaveAttribute('data-motion', 'running')
    })
  })
})

describe('sound in a round', () => {
  class RunningContext {
    state: AudioContextState = 'suspended'
    constructor() {
      contexts.push(this)
    }
    resume() {
      this.state = 'running'
      return Promise.resolve()
    }
    close() {
      return Promise.resolve()
    }
  }
  let contexts: RunningContext[] = []
  const soundOn = () => {
    window.localStorage.setItem(soundKeys(TEST_USER.userId).sound, 'on')
  }
  const played = () => soundEngine.play.mock.calls.map(([step, lift]) => `${String(step)}:${String(lift)}`)

  beforeEach(() => {
    contexts = []
    soundEngine.play.mockClear()
    soundEngine.stop.mockClear()
    vi.stubGlobal('AudioContext', RunningContext)
  })
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('is silent unless turned on: no audio is even started', async () => {
    roundServer({ open: roundWith() })
    renderRound()
    await heading('Message 1 of 8')
    await userEvent.click(screen.getByRole('button', { name: 'Phishing' }))
    await screen.findByRole('heading', { name: 'Correct' })
    await new Promise((resolve) => setTimeout(resolve, 300))
    expect(contexts).toHaveLength(0)
    expect(soundEngine.play).not.toHaveBeenCalled()
  })

  it('with sound on, plays a right answer once, as its moment starts, after the answer’s own press started the audio', async () => {
    soundOn()
    roundServer({ open: roundWith() })
    renderRound()
    await heading('Message 1 of 8')
    expect(contexts).toHaveLength(0)
    await userEvent.click(screen.getByRole('button', { name: 'Phishing' }))
    expect(contexts).toHaveLength(1)
    await screen.findByRole('heading', { name: 'Correct' })
    await waitFor(() => {
      expect(played()).toEqual(['tick:0'])
    })
    await new Promise((resolve) => setTimeout(resolve, 300))
    expect(played()).toEqual(['tick:0'])
  })

  it('a moment skipped before it starts is silent; one skipped as it sounds stops at once', async () => {
    soundOn()
    roundServer({ open: roundWith() })
    renderRound()
    await heading('Message 1 of 8')
    await userEvent.click(screen.getByRole('button', { name: 'Phishing' }))
    await screen.findByRole('heading', { name: 'Correct' })
    fireEvent.keyDown(window, { key: 'Shift' })
    await new Promise((resolve) => setTimeout(resolve, 300))
    expect(soundEngine.play).not.toHaveBeenCalled()
    expect(soundEngine.stop).toHaveBeenCalled()
  })

  it('climbs with a run: a tick a degree higher for the second right answer, the third’s glint landing higher still (on the run’s next note)', async () => {
    soundOn()
    roundServer({ open: roundWith() })
    renderRound()
    for (const [index, planned] of PLANNED.slice(0, 3).entries()) {
      await heading(`Message ${String(index + 1)} of 8`)
      await userEvent.click(screen.getByRole('button', { name: planned.answer === 'phishing' ? 'Phishing' : 'Legitimate' }))
      await screen.findByRole('heading', { name: 'Correct' })
      await waitFor(() => {
        expect(soundEngine.play).toHaveBeenCalledTimes(index + 1)
      })
      await userEvent.click(screen.getByRole('button', { name: 'Next message' }))
    }
    expect(played()).toEqual(['tick:0', 'tick:1', 'glint:0'])
  })

  it('plays the summary’s one step once; drawn again after a reload, it is silent', async () => {
    soundOn()
    roundServer({ open: roundWith({ answered: 7 }) })
    const view = renderRound()
    await userEvent.click(await screen.findByRole('button', { name: 'Phishing' }))
    await waitFor(() => {
      expect(soundEngine.play).toHaveBeenCalledTimes(1)
    })
    soundEngine.play.mockClear()
    await userEvent.click(await screen.findByRole('button', { name: 'See your results' }))
    const stage = await screen.findByRole('region', { name: 'Round complete' })
    await waitFor(() => {
      expect(played()).toEqual([`${String(stage.getAttribute('data-step'))}:0`])
    })
    view.unmount()
    soundEngine.play.mockClear()
    server.use(
      http.get(`${API_URL}/v1/rounds/current`, () => problem(404, 'not_found')),
      http.post(`${API_URL}/v1/rounds/:roundId/completion`, ({ params }) => HttpResponse.json({ ...summaryOf({ xpBefore: regularLearner.totalXp }), roundId: String(params['roundId']) })),
    )
    renderRound()
    await heading('Round complete')
    fireEvent.pointerDown(document.body)
    await new Promise((resolve) => setTimeout(resolve, 300))
    expect(soundEngine.play).not.toHaveBeenCalled()
  })

  it('offers sound once, after the first right answer (not a miss), below the feedback and without taking focus', async () => {
    roundServer({ open: roundWith() })
    const view = renderRound()
    const offer = () => screen.queryByRole('group', { name: 'Sound can mark right answers and milestones. It is off now.' })
    await heading('Message 1 of 8')
    // A miss first: no offer.
    await userEvent.click(screen.getByRole('button', { name: 'Legitimate' }))
    await screen.findByRole('heading', { name: 'Not quite' })
    expect(offer()).toBeNull()
    await userEvent.click(screen.getByRole('button', { name: 'Next message' }))
    await heading('Message 2 of 8')
    await userEvent.click(screen.getByRole('button', { name: 'Legitimate' }))
    const correct = await screen.findByRole('heading', { name: 'Correct' })
    expect(offer()).toBeInTheDocument()
    expect(correct).toHaveFocus()
    await userEvent.click(within(offer() ?? document.body).getByRole('button', { name: 'No thanks' }))
    const line = screen.getByText(/Sound stays off/)
    expect(line).toHaveFocus()
    expect(window.localStorage.getItem(soundKeys(TEST_USER.userId).sound)).toBeNull()
    await userEvent.click(screen.getByRole('button', { name: 'Next message' }))
    await heading('Message 3 of 8')
    await userEvent.click(screen.getByRole('button', { name: 'Phishing' }))
    await screen.findByRole('heading', { name: 'Correct' })
    expect(offer()).toBeNull()
    // Never again, after a reload either.
    view.unmount()
    renderRound()
    await heading('Message 4 of 8')
    await userEvent.click(screen.getByRole('button', { name: 'Legitimate' }))
    await screen.findByRole('heading', { name: 'Correct' })
    expect(offer()).toBeNull()
  })

  it('turns sound on from the offer in one press: the audio starts there, a tick says so, and the speaker shows it on', async () => {
    roundServer({ open: roundWith() })
    renderRound()
    await heading('Message 1 of 8')
    await userEvent.click(screen.getByRole('button', { name: 'Phishing' }))
    await screen.findByRole('heading', { name: 'Correct' })
    await userEvent.click(screen.getByRole('button', { name: 'Turn on sound' }))
    expect(contexts).toHaveLength(1)
    await waitFor(() => {
      expect(played()).toContain('tick:0')
    })
    expect(screen.getByText(/Sound is on/)).toHaveFocus()
    expect(screen.getAllByRole('switch', { name: 'Sound' })[0]).toBeChecked()
    expect(window.localStorage.getItem(soundKeys(TEST_USER.userId).sound)).toBe('on')
    // Said once: by the line that took focus, not again by the settings' region (the independent review of #32); the round keeps its one region.
    expect(document.querySelector('[data-sound-status]')?.textContent).toBe('')
    expect(document.querySelectorAll('main [aria-live="polite"]')).toHaveLength(1)
  })

  it('places the offer before Next message, in reading and focus order, so a learner meets it before moving on (the independent review of #32)', async () => {
    roundServer({ open: roundWith() })
    renderRound()
    await heading('Message 1 of 8')
    await userEvent.click(screen.getByRole('button', { name: 'Phishing' }))
    await screen.findByRole('heading', { name: 'Correct' })
    const offer = screen.getByRole('group', { name: 'Sound can mark right answers and milestones. It is off now.' })
    const next = screen.getByRole('button', { name: 'Next message' })
    expect(offer.compareDocumentPosition(next) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    // Tab order: the offer's buttons come before Next.
    const turnOn = within(offer).getByRole('button', { name: 'Turn on sound' })
    expect(turnOn.compareDocumentPosition(next) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
  })

  it('counts the offer as made only once it was seen: moved past unseen, it comes back with the next right answer (the independent review of #32)', async () => {
    // An observer the test drives: the offer is below the fold until it says otherwise.
    const observers: { callback: IntersectionObserverCallback; targets: Element[] }[] = []
    class Observer {
      targets: Element[] = []
      constructor(public callback: IntersectionObserverCallback) {
        observers.push(this)
      }
      observe(target: Element) {
        this.targets.push(target)
      }
      disconnect() {
        this.targets = []
      }
      unobserve() {
        this.targets = []
      }
      takeRecords() {
        return []
      }
    }
    vi.stubGlobal('IntersectionObserver', Observer)
    roundServer({ open: roundWith() })
    renderRound()
    const offer = () => screen.queryByRole('group', { name: 'Sound can mark right answers and milestones. It is off now.' })
    await heading('Message 1 of 8')
    await userEvent.click(screen.getByRole('button', { name: 'Phishing' }))
    await screen.findByRole('heading', { name: 'Correct' })
    expect(offer()).toBeInTheDocument()
    // Never scrolled into view: the learner taps Next.
    await userEvent.click(screen.getByRole('button', { name: 'Next message' }))
    expect(window.localStorage.getItem(soundKeys(TEST_USER.userId).offer)).toBeNull()
    await heading('Message 2 of 8')
    await userEvent.click(screen.getByRole('button', { name: 'Legitimate' }))
    await screen.findByRole('heading', { name: 'Correct' })
    expect(offer()).toBeInTheDocument()
    // Now it is seen, for long enough to be read: made, once and for all.
    const element = offer()
    act(() => {
      for (const observer of observers) {
        if (element && observer.targets.includes(element)) observer.callback([{ isIntersecting: true, intersectionRatio: 1, target: element } as unknown as IntersectionObserverEntry], observer as unknown as IntersectionObserver)
      }
    })
    await waitFor(
      () => {
        expect(window.localStorage.getItem(soundKeys(TEST_USER.userId).offer)).toBe('made')
      },
      { timeout: 3000 },
    )
    await userEvent.click(screen.getByRole('button', { name: 'Next message' }))
    await heading('Message 3 of 8')
    await userEvent.click(screen.getByRole('button', { name: 'Phishing' }))
    await screen.findByRole('heading', { name: 'Correct' })
    expect(offer()).toBeNull()
  })

  it('keeps playing with the animations paused: motion and sound are separate settings', async () => {
    soundOn()
    roundServer({ open: roundWith() })
    renderRound()
    await heading('Message 1 of 8')
    await userEvent.click(within(screen.getByRole('contentinfo')).getByRole('button', { name: 'Pause animations' }))
    await userEvent.click(screen.getByRole('button', { name: 'Phishing' }))
    await screen.findByRole('heading', { name: 'Correct' })
    await waitFor(() => {
      expect(played()).toEqual(['tick:0'])
    })
  })
})
