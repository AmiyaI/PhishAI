// A response that arrives after the session changed (a sign out, another account signing in,
// or signing out and back in as the same account) must not be written anywhere: clearing the
// caches on the change cannot stop a request that is already on its way, so every late result
// is checked against the session that sent it, not only its account.
import { act, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { HttpResponse, http } from 'msw/http'
import { describe, expect, it, vi } from 'vitest'
import { queryKeys } from '../../api/queryKeys.ts'
import type { Round } from '../../api/types.ts'
import type { AuthUser } from '../../auth/service.ts'
import { deferred } from '../../test/deferred.ts'
import { createFakeAuth, TEST_USER } from '../../test/fakeAuth.ts'
import { API_URL, analysisWithXp } from '../../test/fixtures.ts'
import { FIRST_PLANNED, gradedAnswer, preparingPractice, regularLearner, reviewItems, reviewResult, roundWith, summaryOf } from '../../test/progression.ts'
import { renderApp } from '../../test/render.tsx'
import { problem, server } from '../../test/server.ts'

const BOB: AuthUser = { userId: 'sub-bob', email: 'bob@example.com' }

/** Every API read answers for whoever asks, so the account that takes over has a screen to show. */
function anyAccount() {
  server.use(
    http.get(`${API_URL}/v1/me/progression`, () => HttpResponse.json(regularLearner)),
    http.get(`${API_URL}/v1/me/reviews`, () => HttpResponse.json({ items: [] })),
  )
}

/** Another account signs in from another tab, as that tab's storage event tells this one. */
function switchTo(auth: ReturnType<typeof createFakeAuth>, user: AuthUser | null) {
  auth.switchUser(user)
  act(() => {
    window.dispatchEvent(new StorageEvent('storage', { key: 'CognitoIdentityServiceProvider.client.LastAuthUser' }))
  })
}

function dana(queryClient: { getQueryCache: () => { findAll: (filters: { queryKey: readonly unknown[] }) => unknown[] } }) {
  return queryClient.getQueryCache().findAll({ queryKey: ['account', TEST_USER.userId] })
}

async function expectGoneAndQuiet(queryClient: Parameters<typeof dana>[0]) {
  await waitFor(() => {
    expect(dana(queryClient)).toHaveLength(0)
  })
  // Give the late response time to land, then look again.
  await new Promise((resolve) => setTimeout(resolve, 150))
  expect(dana(queryClient)).toHaveLength(0)
}

describe('a late result after the account changed', () => {
  it('start: does not recreate the previous account’s round in the cache', async () => {
    anyAccount()
    const gate = deferred()
    server.use(
      http.get(`${API_URL}/v1/rounds/current`, () => problem(404, 'not_found')),
      http.post(`${API_URL}/v1/rounds`, async ({ request }) => {
        await gate.promise
        const { roundId } = (await request.json()) as { roundId: string }
        return HttpResponse.json({ round: { ...roundWith(), id: roundId } }, { status: 201 })
      }),
    )
    const auth = createFakeAuth({ signedIn: true })
    const { queryClient } = renderApp('/app/round', { auth })
    await userEvent.click(await screen.findByRole('button', { name: 'Start a round' }))
    await screen.findByRole('status', { name: 'Starting your round' })

    switchTo(auth, BOB)
    await waitFor(() => {
      expect(dana(queryClient)).toHaveLength(0)
    })
    gate.release()
    await expectGoneAndQuiet(queryClient)
    expect(queryClient.getQueryData(queryKeys.currentRound(TEST_USER.userId))).toBeUndefined()
  })

  it('start: does not recreate it after signing out either', async () => {
    anyAccount()
    const gate = deferred()
    server.use(
      http.get(`${API_URL}/v1/rounds/current`, () => problem(404, 'not_found')),
      http.post(`${API_URL}/v1/rounds`, async ({ request }) => {
        await gate.promise
        const { roundId } = (await request.json()) as { roundId: string }
        return HttpResponse.json({ round: { ...roundWith(), id: roundId } }, { status: 201 })
      }),
    )
    const auth = createFakeAuth({ signedIn: true })
    const { queryClient } = renderApp('/app/round', { auth })
    await userEvent.click(await screen.findByRole('button', { name: 'Start a round' }))
    await screen.findByRole('status', { name: 'Starting your round' })

    switchTo(auth, null)
    await waitFor(() => {
      expect(dana(queryClient)).toHaveLength(0)
    })
    gate.release()
    await expectGoneAndQuiet(queryClient)
  })

  it('answer: does not write the graded item into the previous account’s round', async () => {
    anyAccount()
    const gate = deferred()
    server.use(
      http.get(`${API_URL}/v1/rounds/current`, ({ request }) => (request.headers.get('Authorization')?.includes('bob') ? problem(404, 'not_found') : HttpResponse.json(roundWith()))),
      http.post(`${API_URL}/v1/rounds/:roundId/items/:itemId/answer`, async () => {
        await gate.promise
        return HttpResponse.json(gradedAnswer(FIRST_PLANNED, 'phishing', regularLearner.totalXp))
      }),
    )
    const auth = createFakeAuth({ signedIn: true })
    const { queryClient } = renderApp('/app/round', { auth })
    await screen.findByRole('heading', { level: 1, name: 'Message 1 of 8' })
    const spy = vi.spyOn(queryClient, 'invalidateQueries')
    await userEvent.click(screen.getByRole('button', { name: 'Phishing' }))

    switchTo(auth, BOB)
    await waitFor(() => {
      expect(dana(queryClient)).toHaveLength(0)
    })
    gate.release()
    await expectGoneAndQuiet(queryClient)
    expect(spy.mock.calls.filter(([filters]) => JSON.stringify(filters?.queryKey).includes(TEST_USER.userId))).toEqual([])
  })

  it('complete: does not write the closed round into the previous account’s cache', async () => {
    anyAccount()
    const gate = deferred()
    server.use(
      http.get(`${API_URL}/v1/rounds/current`, ({ request }) => (request.headers.get('Authorization')?.includes('bob') ? problem(404, 'not_found') : HttpResponse.json(roundWith({ answered: 8 })))),
      http.post(`${API_URL}/v1/rounds/:roundId/completion`, async () => {
        await gate.promise
        return HttpResponse.json(summaryOf({ xpBefore: regularLearner.totalXp }))
      }),
    )
    const auth = createFakeAuth({ signedIn: true })
    const { queryClient } = renderApp('/app/round', { auth })
    await userEvent.click(await screen.findByRole('button', { name: 'See your results' }))
    const spy = vi.spyOn(queryClient, 'invalidateQueries')

    switchTo(auth, BOB)
    await waitFor(() => {
      expect(dana(queryClient)).toHaveLength(0)
    })
    gate.release()
    await expectGoneAndQuiet(queryClient)
    expect(spy.mock.calls.filter(([filters]) => JSON.stringify(filters?.queryKey).includes(TEST_USER.userId))).toEqual([])
    // The other account's screen is not the previous account's summary.
    expect(screen.queryByRole('heading', { level: 1, name: 'Round complete' })).toBeNull()
  })

  it('fill: stops when the account changed, and starts nothing for the previous account', async () => {
    anyAccount()
    const gate = deferred()
    let starts = 0
    server.use(
      http.get(`${API_URL}/v1/rounds/current`, () => problem(404, 'not_found')),
      http.post(`${API_URL}/v1/rounds`, () => {
        starts += 1
        return problem(409, 'pool_exhausted', { practice: { ...preparingPractice, itemsNeeded: 1 } })
      }),
      http.post(`${API_URL}/v1/practice-pool/items`, async () => {
        await gate.promise
        return HttpResponse.json({ itemsNeeded: 0 }, { status: 201 })
      }),
    )
    const auth = createFakeAuth({ signedIn: true })
    const { queryClient } = renderApp('/app/round', { auth, state: { start: true } })
    await screen.findByRole('heading', { level: 1, name: 'Preparing your round' })
    expect(starts).toBe(1)

    switchTo(auth, BOB)
    await waitFor(() => {
      expect(dana(queryClient)).toHaveLength(0)
    })
    gate.release()
    await expectGoneAndQuiet(queryClient)
    // The previous account's preparing page is gone: it must not go on to start its round.
    expect(starts).toBe(1)
  })

  it('review answer: records nothing for the previous account', async () => {
    anyAccount()
    const gate = deferred()
    server.use(
      http.get(`${API_URL}/v1/me/reviews`, ({ request }) => HttpResponse.json({ items: request.headers.get('Authorization')?.includes('bob') ? [] : reviewItems })),
      http.post(`${API_URL}/v1/me/reviews/:itemId/answer`, async () => {
        await gate.promise
        return HttpResponse.json(reviewResult('call', 'phishing'))
      }),
    )
    const auth = createFakeAuth({ signedIn: true })
    const { queryClient } = renderApp('/app/review', { auth })
    await userEvent.click(await screen.findByRole('button', { name: 'Phishing' }))
    const spy = vi.spyOn(queryClient, 'invalidateQueries')

    switchTo(auth, BOB)
    await waitFor(() => {
      expect(dana(queryClient)).toHaveLength(0)
    })
    gate.release()
    await expectGoneAndQuiet(queryClient)
    expect(spy.mock.calls.filter(([filters]) => JSON.stringify(filters?.queryKey).includes(TEST_USER.userId))).toEqual([])
  })

  it('analysis: refreshes nothing for the previous account', async () => {
    anyAccount()
    const gate = deferred()
    server.use(
      http.post(`${API_URL}/v1/analyses`, async () => {
        await gate.promise
        return HttpResponse.json(analysisWithXp)
      }),
    )
    const auth = createFakeAuth({ signedIn: true })
    const { queryClient } = renderApp('/app/analyze', { auth })
    await userEvent.type(await screen.findByLabelText('Message or link'), 'Pay now')
    await userEvent.click(screen.getByRole('button', { name: 'Check it' }))
    await screen.findByRole('status', { name: 'Checking the message' })
    const spy = vi.spyOn(queryClient, 'invalidateQueries')

    switchTo(auth, BOB)
    await waitFor(() => {
      expect(screen.getByLabelText('Message or link')).toHaveValue('')
    })
    gate.release()
    await new Promise((resolve) => setTimeout(resolve, 150))
    expect(spy.mock.calls.filter(([filters]) => JSON.stringify(filters?.queryKey).includes(TEST_USER.userId))).toEqual([])
    expect(screen.queryByRole('region', { name: 'Likely phishing' })).toBeNull()
  })

  it('queries: a read that finishes after the account changed does not refill the cache', async () => {
    anyAccount()
    const gate = deferred()
    server.use(
      http.get(`${API_URL}/v1/rounds/current`, async ({ request }) => {
        if (request.headers.get('Authorization')?.includes('bob')) return problem(404, 'not_found')
        await gate.promise
        return HttpResponse.json(roundWith({ answered: 2 }))
      }),
    )
    const auth = createFakeAuth({ signedIn: true })
    const { queryClient } = renderApp('/app/round', { auth })
    await screen.findByRole('status', { name: 'Loading your round' })

    switchTo(auth, BOB)
    await waitFor(() => {
      expect(dana(queryClient)).toHaveLength(0)
    })
    gate.release()
    await expectGoneAndQuiet(queryClient)
    expect(queryClient.getQueryData<Round | null>(queryKeys.currentRound(TEST_USER.userId))).toBeUndefined()
  })
})

/** Back in as Dana after the steps between: each one heard as another tab's sign in or out, then settled. */
async function andBack(
  { auth, queryClient, router }: { auth: ReturnType<typeof createFakeAuth>; queryClient: Parameters<typeof dana>[0]; router: { navigate: (to: string) => Promise<void> } },
  between: (AuthUser | null)[],
) {
  for (const user of between) {
    switchTo(auth, user)
    await waitFor(() => {
      expect(dana(queryClient)).toHaveLength(0)
    })
  }
  switchTo(auth, TEST_USER)
  await waitFor(() => {
    expect(auth.getCurrentUser).toHaveBeenCalledTimes(between.length + 2)
  })
  // A sign out went home: the learner opens the round again.
  await act(() => router.navigate('/app/round'))
}

describe.each([
  ['signing out and back in as the same account', [null]],
  ['another account, then the first one again', [BOB]],
] as const)('a late result after %s', (_, between) => {
  it('start: does not overwrite what the new session read', async () => {
    anyAccount()
    const gate = deferred()
    let sessions = 0
    server.use(
      http.get(`${API_URL}/v1/rounds/current`, () => problem(404, 'not_found')),
      http.post(`${API_URL}/v1/rounds`, async ({ request }) => {
        sessions += 1
        await gate.promise
        const { roundId } = (await request.json()) as { roundId: string }
        return HttpResponse.json({ round: { ...roundWith(), id: roundId } }, { status: 201 })
      }),
    )
    const auth = createFakeAuth({ signedIn: true })
    const { queryClient, router } = renderApp('/app/round', { auth })
    await userEvent.click(await screen.findByRole('button', { name: 'Start a round' }))
    await screen.findByRole('status', { name: 'Starting your round' })

    await andBack({ auth, queryClient, router }, [...between])
    // The new session read for itself: nothing open.
    expect(await screen.findByRole('heading', { level: 1, name: 'No round in progress' }, { timeout: 3000 })).toBeInTheDocument()
    expect(queryClient.getQueryData(queryKeys.currentRound(TEST_USER.userId))).toBeNull()

    gate.release()
    await new Promise((resolve) => setTimeout(resolve, 150))
    expect(sessions).toBe(1)
    expect(queryClient.getQueryData(queryKeys.currentRound(TEST_USER.userId))).toBeNull()
    expect(screen.getByRole('heading', { level: 1, name: 'No round in progress' })).toBeInTheDocument()
  })

  it('answer: writes nothing into the new session’s cache, and refreshes nothing for it', async () => {
    anyAccount()
    const gate = deferred()
    let answered = false
    server.use(
      http.get(`${API_URL}/v1/rounds/current`, () => HttpResponse.json(roundWith())),
      http.post(`${API_URL}/v1/rounds/:roundId/items/:itemId/answer`, async () => {
        answered = true
        await gate.promise
        // Refused: the handler that would refresh the round runs a write of its own.
        return problem(409, 'conflict')
      }),
    )
    const auth = createFakeAuth({ signedIn: true })
    const { queryClient, router } = renderApp('/app/round', { auth })
    await screen.findByRole('heading', { level: 1, name: 'Message 1 of 8' })
    await userEvent.click(screen.getByRole('button', { name: 'Phishing' }))
    await waitFor(() => {
      expect(answered).toBe(true)
    })

    await andBack({ auth, queryClient, router }, [...between])
    expect(await screen.findByRole('heading', { level: 1, name: 'Message 1 of 8' }, { timeout: 3000 })).toBeInTheDocument()
    const spy = vi.spyOn(queryClient, 'invalidateQueries')
    const setData = vi.spyOn(queryClient, 'setQueryData')

    gate.release()
    await new Promise((resolve) => setTimeout(resolve, 150))
    expect(spy).not.toHaveBeenCalled()
    expect(setData).not.toHaveBeenCalled()
  })
})

describe('a start whose read before starting is on its way when the session changes', () => {
  /** The round page read "no round"; the read a start makes first is held until `release`. Every start sent is recorded with its token. */
  async function startHeldAtItsRead(auth: ReturnType<typeof createFakeAuth>) {
    anyAccount()
    const gate = deferred()
    let hold = false
    const posts: string[] = []
    server.use(
      http.get(`${API_URL}/v1/rounds/current`, async () => {
        if (hold) await gate.promise
        return problem(404, 'not_found')
      }),
      http.post(`${API_URL}/v1/rounds`, async ({ request }) => {
        posts.push(request.headers.get('Authorization') ?? '')
        const { roundId } = (await request.json()) as { roundId: string }
        return HttpResponse.json({ round: { ...roundWith(), id: roundId } }, { status: 201 })
      }),
    )
    const view = renderApp('/app/round', { auth })
    await screen.findByRole('heading', { level: 1, name: 'No round in progress' })
    hold = true
    return { ...view, posts, release: gate.release }
  }

  it('sends no start for the account that took over, whatever the cancelled read resolved with', async () => {
    const auth = createFakeAuth({ signedIn: true })
    // The first read passes; the start's own read is held.
    const held = await startHeldAtItsRead(auth)
    await userEvent.click(screen.getByRole('button', { name: 'Start a round' }))
    await screen.findByRole('status', { name: 'Starting your round' })
    switchTo(auth, BOB)
    // The switch is applied (the caches cleared, which cancels the held read) before its answer comes.
    await waitFor(() => {
      expect(dana(held.queryClient)).toHaveLength(0)
    })
    held.release()
    await new Promise((resolve) => setTimeout(resolve, 150))
    expect(held.posts).toEqual([])
  })

  it('signing out meanwhile is an ordinary sign out: the landing page, never sign in as expired', async () => {
    const auth = createFakeAuth({ signedIn: true })
    const held = await startHeldAtItsRead(auth)
    await userEvent.click(screen.getByRole('button', { name: 'Start a round' }))
    await screen.findByRole('status', { name: 'Starting your round' })
    const [signOut] = screen.getAllByRole('button', { name: 'Sign out' })
    if (!signOut) throw new Error('No sign out button.')
    await userEvent.click(signOut)
    await waitFor(() => {
      expect(held.router.state.location.pathname).toBe('/')
    })
    held.release()
    await new Promise((resolve) => setTimeout(resolve, 150))
    expect(held.posts).toEqual([])
    expect(held.router.state.location.pathname).toBe('/')
    expect(held.router.state.location.state).not.toMatchObject({ expired: true })
  })
})

describe('preparing a round when the session changes', () => {
  it('sends no further fill and no start for the account that took over', async () => {
    anyAccount()
    const sent: string[] = []
    let fills = 0
    server.use(
      http.get(`${API_URL}/v1/rounds/current`, () => problem(404, 'not_found')),
      http.post(`${API_URL}/v1/rounds`, ({ request }) => {
        sent.push(`start ${request.headers.get('Authorization') ?? ''}`)
        return problem(409, 'pool_exhausted', { practice: { ...preparingPractice, itemsNeeded: 1 } })
      }),
      http.post(`${API_URL}/v1/practice-pool/items`, ({ request }) => {
        sent.push(`fill ${request.headers.get('Authorization') ?? ''}`)
        fills += 1
        // Busy at first: the screen waits out the Retry-After, then asks again.
        return fills === 1 ? problem(503, 'service_unavailable', {}, { 'Retry-After': '1' }) : HttpResponse.json({ itemsNeeded: 0 }, { status: 201 })
      }),
    )
    const auth = createFakeAuth({ signedIn: true })
    renderApp('/app/round', { auth })
    await userEvent.click(await screen.findByRole('button', { name: 'Start a round' }))
    await screen.findByRole('heading', { level: 1, name: 'Preparing your round' })
    await waitFor(() => {
      expect(fills).toBe(1)
    })
    switchTo(auth, BOB)
    await new Promise((resolve) => setTimeout(resolve, 1600))
    expect(sent.filter((line) => line.includes('bob'))).toEqual([])
  })
})
