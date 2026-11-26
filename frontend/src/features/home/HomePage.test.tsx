import { act, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { HttpResponse, http } from 'msw/http'
import { describe, expect, it } from 'vitest'
import { queryKeys } from '../../api/queryKeys.ts'
import type { Progression } from '../../api/types.ts'
import { deferred } from '../../test/deferred.ts'
import { createFakeAuth, TEST_USER } from '../../test/fakeAuth.ts'
import { API_URL } from '../../test/fixtures.ts'
import {
  achievements,
  newLearner,
  noFillsPractice,
  openRound,
  outOfPractice,
  preparingPractice,
  regularLearner,
  reviewItems,
} from '../../test/progression.ts'
import { renderApp } from '../../test/render.tsx'
import { problem, server } from '../../test/server.ts'

function serve(progression: Progression, reviews: unknown[] | null = []) {
  server.use(
    http.get(`${API_URL}/v1/me/progression`, () => HttpResponse.json(progression)),
    http.get(`${API_URL}/v1/me/reviews`, () => (reviews === null ? problem(500, 'internal_error') : HttpResponse.json({ items: reviews }))),
  )
}

function renderHome() {
  return renderApp('/app', { auth: createFakeAuth({ signedIn: true }) })
}

async function nextStep() {
  return screen.findByRole('region', { name: /round|message|paused/i })
}

describe('Home', () => {
  it('leads with the level and the XP left to the next one', async () => {
    renderHome()
    expect(await screen.findByRole('heading', { level: 1, name: 'Level 3 · Observer' })).toBeInTheDocument()
    // 262 XP: level 3 starts at 180 and takes 120.
    expect(screen.getByText('82 of 120 XP')).toBeInTheDocument()
    expect(screen.getByText('38 XP to level 4')).toBeInTheDocument()
  })

  it('offers one primary action that starts a round when practice is ready', async () => {
    renderHome()
    const card = await screen.findByRole('region', { name: 'Your next round is ready' })
    const start = within(card).getByRole('link', { name: 'Start a round' })
    expect(start).toHaveAttribute('href', '/app/round')
  })

  it('welcomes a brand new learner at level 1 with their first round', async () => {
    serve(newLearner)
    renderHome()
    expect(await screen.findByRole('heading', { level: 1, name: 'Level 1 · Trainee' })).toBeInTheDocument()
    const card = screen.getByRole('region', { name: 'Start your first round' })
    expect(within(card).getByRole('link', { name: 'Start your first round' })).toBeInTheDocument()
    expect(screen.getByText('Finish a round to start a streak.')).toBeInTheDocument()
    // 13: the catalog less the hidden Comeback and the certificate.
    expect(screen.getByText('0 of 13 earned')).toBeInTheDocument()
    expect(screen.getByText('Next: Identify a phishing message correctly.')).toBeInTheDocument()
    expect(screen.getByText('Answer both phishing and real messages to see how your calls lean.')).toBeInTheDocument()
  })

  it('resumes an open round before anything else, saying how far it got and when it closes', async () => {
    serve({ ...regularLearner, openRound })
    renderHome()
    const card = await screen.findByRole('region', { name: 'Your round is waiting' })
    expect(card).toHaveTextContent(/3 of 8 answered\. It stays open until \d{1,2}:\d{2}\s(AM|PM)\./)
    expect(within(card).getByRole('link', { name: 'Resume round' })).toHaveAttribute('href', '/app/round')
  })

  it('offers a fresh round in place of one that timed out', async () => {
    serve({ ...regularLearner, openRound: { ...openRound, status: 'expired' } })
    renderHome()
    const card = await screen.findByRole('region', { name: 'Your last round timed out' })
    expect(card).toHaveTextContent('The answers you gave kept their XP.')
    expect(within(card).getByRole('link', { name: 'Start a new round' })).toBeInTheDocument()
  })

  it('says a round is being prepared, and how many new messages it needs', async () => {
    serve({ ...regularLearner, practice: preparingPractice })
    renderHome()
    const card = await screen.findByRole('region', { name: 'Your next round needs a moment' })
    expect(card).toHaveTextContent('3 new messages need to be written for you first.')
    expect(within(card).getByRole('link', { name: 'Prepare my round' })).toBeInTheDocument()
  })

  it('says plainly when today allows no new messages, and what still earns XP', async () => {
    serve({ ...regularLearner, practice: noFillsPractice }, [])
    renderHome()
    const card = await screen.findByRole('region', { name: 'New rounds are paused for today' })
    expect(card).toHaveTextContent(/It resets in .+, at \d{1,2}:\d{2}\s(AM|PM)/)
    // Nothing to review, so the review is not offered and the analyzer says what is true.
    expect(card).toHaveTextContent('The analyzer still earns XP today.')
    expect(card).not.toHaveTextContent('Reviews')
    expect(within(card).queryByRole('link', { name: 'Review past misses' })).toBeNull()
    expect(within(card).getByRole('link', { name: 'Check a real message' })).toHaveClass('btn-primary')
  })

  it('says a round is finished when every item was answered, even after it expired', async () => {
    serve({ ...regularLearner, openRound: { ...openRound, status: 'expired', answered: 8 } }, [])
    renderHome()
    const card = await screen.findByRole('region', { name: 'Your round is finished' })
    expect(card).toHaveTextContent('All 8 answered. See what it earned.')
    expect(within(card).getByRole('link', { name: 'See your results' })).toHaveAttribute('href', '/app/round')
    expect(screen.queryByRole('region', { name: 'Your last round timed out' })).toBeNull()
  })

  it('does not claim XP that is used up for the day', async () => {
    serve({ ...regularLearner, practice: noFillsPractice, today: { reviewXpLeft: 0, analysisXpLeft: 0 } }, [])
    renderHome()
    const card = await screen.findByRole('region', { name: 'New rounds are paused for today' })
    expect(card).not.toHaveTextContent(/earn(s)? XP/)
  })

  it('puts the review first and primary when there are misses to review and XP to earn', async () => {
    serve({ ...regularLearner, practice: noFillsPractice }, [{ scenario: reviewItems[0]?.scenario, missedAt: '2026-11-23T18:12:40.000Z' }])
    renderHome()
    const card = await screen.findByRole('region', { name: 'New rounds are paused for today' })
    expect(await within(card).findByRole('link', { name: 'Review past misses' })).toHaveClass('btn-primary')
    expect(card).toHaveTextContent('Reviews and the analyzer still earn XP today.')
  })

  it('does not ask for a round the learner cannot play, and does not push a streak at them', async () => {
    serve({ ...regularLearner, practice: noFillsPractice }, [])
    renderHome()
    const streak = await screen.findByRole('region', { name: 'Streak' })
    expect(streak).not.toHaveTextContent('Finish a round today')
    expect(streak).toHaveTextContent('A streak counts one finished round a day. No round can be started today.')
  })

  it('does not explain the weekly freeze to a learner with no streak', async () => {
    serve(newLearner, [])
    renderHome()
    const streak = await screen.findByRole('region', { name: 'Streak' })
    expect(streak).not.toHaveTextContent(/freeze/i)
  })

  it('shows out of practice as its own state with honest next steps', async () => {
    const reviews = [{ scenario: (await import('../../test/progression.ts')).reviewItems[0]?.scenario, missedAt: '2026-11-23T18:12:40.000Z' }]
    serve({ ...regularLearner, practice: outOfPractice }, reviews)
    renderHome()
    const card = await screen.findByRole('region', { name: 'You have seen every message we have for now' })
    expect(await within(card).findByRole('link', { name: 'Review past misses' })).toHaveAttribute('href', '/app/review')
    expect(within(card).getByRole('link', { name: 'Check a real message' })).toBeInTheDocument()
    expect(within(card).queryByRole('link', { name: /Start/ })).toBeNull()
  })

  it('says when only a few new rounds are left', async () => {
    serve({ ...regularLearner, practice: { ...regularLearner.practice, freshRoundsLeft: 2 } })
    renderHome()
    expect(await screen.findByText('Rounds only use messages that are new to you. At most 2 more rounds can be made for now.')).toBeInTheDocument()
  })

  it('says that rounds bring back stories once no new round is left, and what they earn', async () => {
    serve({ ...regularLearner, practice: { ...regularLearner.practice, freshRoundsLeft: 0 } })
    renderHome()
    expect(
      await screen.findByText(
        'You have met every new message we have, so your rounds now bring back stories you saw at least three weeks ago, each about another company.',
      ),
    ).toBeInTheDocument()
    expect(screen.getByText('8 messages, about 3 minutes. Each right answer earns XP.')).toBeInTheDocument()
    expect(screen.queryByText(/not seen before/)).toBeNull()
    expect(screen.queryByText(/At most 0 more rounds/)).toBeNull()
    expect(screen.queryByText(/counts? like/i)).toBeNull()
  })

  it('says when stories met before come back, when that is what out of practice waits for', async () => {
    const at = '2026-12-24T00:00:00Z'
    serve({ ...regularLearner, practice: { ...outOfPractice, nextRevisitAt: at } })
    renderHome()
    const card = await screen.findByRole('region', { name: 'You have seen every message we have for now' })
    const when = new Intl.DateTimeFormat('en-US', { month: 'long', day: 'numeric', hour: 'numeric', minute: '2-digit' }).format(new Date(at))
    expect(card).toHaveTextContent(`Stories you have met come back three weeks after you last saw them, each about another company. Your next round can start from ${when}.`)
    expect(card).not.toHaveTextContent('when new messages are added')
  })

  it('says new messages bring rounds back when no story will come back', async () => {
    serve({ ...regularLearner, practice: outOfPractice })
    renderHome()
    const card = await screen.findByRole('region', { name: 'You have seen every message we have for now' })
    expect(card).toHaveTextContent('More rounds open up when new messages are added.')
  })

  it('describes the streak and the weekly freeze plainly', async () => {
    renderHome()
    const streak = await screen.findByRole('region', { name: 'Streak' })
    expect(streak).toHaveTextContent('4days')
    expect(streak).toHaveTextContent('Finish a round today to keep your 4 day streak.')
    expect(streak).toHaveTextContent('Your freeze for this week is ready. It covers one missed day on its own.')
    expect(streak).toHaveTextContent('Longest: 6 days')
  })

  it('counts reviews and the review XP left today', async () => {
    renderHome()
    const review = await screen.findByRole('region', { name: 'Review' })
    expect(await within(review).findByText('2 messages to try again')).toBeInTheDocument()
    expect(review).toHaveTextContent('Each one you get right earns 5 XP, for 3 more today.')
    expect(within(review).getByRole('link', { name: 'Review them' })).toHaveAttribute('href', '/app/review')
  })

  it('keeps the page when only the review list fails to load', async () => {
    serve(regularLearner, null)
    renderHome()
    const review = await screen.findByRole('region', { name: 'Review' })
    expect(await within(review).findByText('Your review list did not load. It is on the Review page.')).toBeInTheDocument()
    expect(screen.getByRole('heading', { level: 1, name: 'Level 3 · Observer' })).toBeInTheDocument()
  })

  it('shows the latest achievements, never the certificate one, and a hidden one only once earned', async () => {
    serve({ ...regularLearner, achievements: achievements(['first_catch', 'steady', 'comeback']) })
    renderHome()
    const card = await screen.findByRole('region', { name: 'Achievements' })
    // 15 in the catalog with Comeback earned, less the certificate.
    expect(card).toHaveTextContent('3 of 14 earned')
    expect(within(card).getByText('Comeback')).toBeInTheDocument()
    expect(within(card).queryByText(/Certificate/)).toBeNull()
    expect(within(card).getByRole('link', { name: 'See all achievements' })).toHaveAttribute('href', '/app/progress#achievements')
  })

  it('explains how the calls lean in one sentence', async () => {
    renderHome()
    const lean = await screen.findByRole('region', { name: 'How your calls lean' })
    expect(lean).toHaveTextContent('Cautious')
    expect(lean).toHaveTextContent('You lean cautious: you are more likely to flag a real message as phishing than to let phishing through.')
    expect(lean).toHaveTextContent('Phishing caught: 15 of 17 (88%). Real messages flagged as phishing: 4 of 15 (27%).')
  })

  it('says once that progress starts fresh, and remembers the dismissal', async () => {
    window.localStorage.removeItem('phishai-rounds-note')
    const { unmount } = renderHome()
    const note = await screen.findByRole('complementary', { name: 'About this page' })
    expect(note).toHaveTextContent('If you practised here before, those scores are not carried over, so your level starts fresh.')
    await userEvent.click(within(note).getByRole('button', { name: 'Got it' }))
    expect(screen.queryByRole('complementary', { name: 'About this page' })).toBeNull()
    unmount()
    renderHome()
    await screen.findByRole('heading', { level: 1, name: 'Level 3 · Observer' })
    expect(screen.queryByRole('complementary', { name: 'About this page' })).toBeNull()
  })

  it('shows a skeleton while loading and a retry when progression fails', async () => {
    let calls = 0
    server.use(
      http.get(`${API_URL}/v1/me/progression`, () => {
        calls += 1
        return calls === 1 ? problem(500, 'internal_error', { requestId: 'req-home' }) : HttpResponse.json(regularLearner)
      }),
    )
    renderHome()
    expect(await screen.findByRole('status', { name: 'Loading your progress' })).toBeInTheDocument()
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('Your progress did not load. Try again in a moment.')
    expect(alert).toHaveTextContent('req-home')
    await userEvent.click(within(alert).getByRole('button', { name: 'Try again' }))
    expect(await screen.findByRole('heading', { level: 1, name: 'Level 3 · Observer' })).toBeInTheDocument()
  })

  it('never calls the retired progress or scenario endpoints', async () => {
    const retired: string[] = []
    server.events.on('request:start', ({ request }) => {
      const path = new URL(request.url).pathname
      if (path === '/v1/me/progress' || path.startsWith('/v1/scenarios')) retired.push(path)
    })
    renderHome()
    await nextStep()
    expect(retired).toEqual([])
    server.events.removeAllListeners()
  })
})

describe('Home’s next step on a later visit', () => {
  /** A first visit read "no round, practice ready"; then the learner comes back to Home. */
  async function backToHome(answer: () => Response | Promise<Response>) {
    const view = renderHome()
    await screen.findByRole('region', { name: 'Your next round is ready' })
    await act(() => view.router.navigate('/app/progress'))
    server.use(http.get(`${API_URL}/v1/me/progression`, answer))
    await act(() => view.router.navigate('/app'))
    return view
  }

  it('offers no start from the cached progression while this visit’s read is on its way', async () => {
    const gate = deferred()
    await backToHome(async () => {
      await gate.promise
      return HttpResponse.json({ ...regularLearner, openRound })
    })
    expect(await screen.findByRole('status', { name: 'Checking your next round' })).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'Start a round' })).toBeNull()
    // The rest of the page shows what is known meanwhile.
    expect(screen.getByRole('heading', { level: 1, name: 'Level 3 · Observer' })).toBeInTheDocument()

    gate.release()
    // Another device opened a round since: it is resumed, not replaced.
    const card = await screen.findByRole('region', { name: 'Your round is waiting' })
    expect(within(card).getByRole('link', { name: 'Resume round' })).toBeInTheDocument()
  })

  it('shows the error with a retry, and no start, when this visit’s read fails', async () => {
    let fail = true
    await backToHome(() => (fail ? problem(503, 'service_unavailable') : HttpResponse.json({ ...regularLearner, openRound })))
    const card = await screen.findByRole('region', { name: 'Your next round' })
    const alert = await within(card).findByRole('alert', {}, { timeout: 3000 })
    expect(alert).toHaveTextContent('PhishAI is busy right now')
    expect(screen.queryByRole('link', { name: /Start/ })).toBeNull()

    fail = false
    await userEvent.click(within(alert).getByRole('button', { name: 'Try again' }))
    expect(await screen.findByRole('region', { name: 'Your round is waiting' })).toBeInTheDocument()
  })
})

describe('Home’s next step after a later read fails', () => {
  it('takes the start away, with the error and a retry, when a read after one that succeeded fails', async () => {
    const view = renderHome()
    const ready = await screen.findByRole('region', { name: 'Your next round is ready' })
    expect(within(ready).getByRole('link', { name: /Start/ })).toBeInTheDocument()

    let fail = true
    server.use(http.get(`${API_URL}/v1/me/progression`, () => (fail ? problem(503, 'service_unavailable') : HttpResponse.json({ ...regularLearner, openRound }))))
    // What any award elsewhere does (useProgressionChanged), and a reconnect does to a stale read.
    await act(() => view.queryClient.invalidateQueries({ queryKey: queryKeys.progression(TEST_USER.userId) }))
    const card = await screen.findByRole('region', { name: 'Your next round' })
    const alert = await within(card).findByRole('alert', {}, { timeout: 3000 })
    expect(alert).toHaveTextContent('PhishAI is busy right now')
    expect(screen.queryByRole('link', { name: /Start/ })).toBeNull()

    fail = false
    await userEvent.click(within(alert).getByRole('button', { name: 'Try again' }))
    expect(await screen.findByRole('region', { name: 'Your round is waiting' })).toBeInTheDocument()
  })
})

