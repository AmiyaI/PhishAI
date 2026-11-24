import type { QueryClient } from '@tanstack/react-query'
import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { HttpResponse, http } from 'msw/http'
import { describe, expect, it } from 'vitest'
import { createFakeAuth } from '../../test/fakeAuth.ts'
import { API_URL, emptyProgress, progress } from '../../test/fixtures.ts'
import { renderApp } from '../../test/render.tsx'
import { deferred } from '../../test/deferred.ts'
import { TEST_ACCESS_TOKEN, gatewayError, problem, server } from '../../test/server.ts'

function openProgress() {
  return renderApp('/app/progress', { auth: createFakeAuth({ signedIn: true }) })
}

describe('progress', () => {
  it('shows totals, accuracy by channel, weakest indicators and recent attempts', async () => {
    openProgress()
    const totals = await screen.findByRole('region', { name: 'Totals' })
    expect(within(totals).getByText('23')).toBeInTheDocument()
    expect(within(totals).getByText('74%')).toBeInTheDocument()
    expect(within(totals).getByText('4')).toBeInTheDocument()

    const channels = screen.getByRole('region', { name: 'Accuracy by channel' })
    const rows = within(channels).getAllByRole('listitem')
    expect(rows[0]).toHaveTextContent('Email')
    expect(rows[0]).toHaveTextContent('9 of 11 correct')
    expect(rows[0]).toHaveTextContent('82%')
    expect(rows[0]).toHaveTextContent('Level 3 of 5')
    expect(rows[1]).toHaveTextContent('4 of 7 correct')

    const weakest = within(screen.getByRole('region', { name: 'Weakest warning signs' })).getAllByRole('listitem')
    expect(weakest[0]).toHaveTextContent('Lookalike domain')
    expect(weakest[0]).toHaveTextContent('Missed 4 of 9')

    const recent = screen.getByRole('table', { name: 'Recent attempts' })
    const recentRows = within(recent).getAllByRole('row').slice(1)
    expect(recentRows).toHaveLength(2)
    expect(recentRows[0]).toHaveTextContent('Email')
    expect(recentRows[0]).toHaveTextContent('Correct')
    expect(recentRows[1]).toHaveTextContent('Phone call')
    expect(recentRows[1]).toHaveTextContent('Missed')
  })

  it('counts warning signs this build does not know together, under a generic label', async () => {
    const weakestIndicators = [
      { category: 'future_sign_a', missed: 5, seen: 7 },
      { category: 'lookalike_domain', missed: 4, seen: 9 },
      { category: 'future_sign_b', missed: 1, seen: 3 },
    ]
    server.use(http.get(`${API_URL}/v1/me/progress`, () => HttpResponse.json({ ...progress, weakestIndicators })))
    openProgress()
    const region = await screen.findByRole('region', { name: 'Weakest warning signs' })
    const rows = within(region).getAllByRole('listitem')
    expect(rows).toHaveLength(2)
    expect(rows[0]).toHaveTextContent('Other warning sign')
    expect(rows[0]).toHaveTextContent('Missed 6 of 10')
    expect(rows[1]).toHaveTextContent('Lookalike domain')
    expect(within(region).queryByText(/future_sign/)).toBeNull()
  })

  it('treats a category of the wrong type as a broken response', async () => {
    const weakestIndicators = [{ category: 7, missed: 1, seen: 2 }]
    server.use(http.get(`${API_URL}/v1/me/progress`, () => HttpResponse.json({ ...progress, weakestIndicators })))
    openProgress()
    expect(await screen.findByRole('alert')).toHaveTextContent('PhishAI is being updated right now.')
    expect(screen.queryByRole('region', { name: 'Weakest warning signs' })).toBeNull()
  })

  it('shows a getting started view before the first attempt', async () => {
    server.use(http.get(`${API_URL}/v1/me/progress`, () => HttpResponse.json(emptyProgress)))
    openProgress()
    expect(await screen.findByRole('heading', { name: 'No attempts yet' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Start training' })).toHaveAttribute('href', '/app/train')
    expect(screen.queryByRole('table')).toBeNull()
  })

  it('shows a skeleton while loading', async () => {
    const gate = deferred()
    server.use(
      http.get(`${API_URL}/v1/me/progress`, async () => {
        await gate.promise
        return HttpResponse.json(emptyProgress)
      }),
    )
    openProgress()
    expect(await screen.findByRole('status', { name: 'Loading your progress' })).toBeInTheDocument()
    gate.release()
    expect(await screen.findByRole('heading', { name: 'No attempts yet' })).toBeInTheDocument()
  })

  it('explains a failed load and retries', async () => {
    let fail = true
    server.use(
      http.get(`${API_URL}/v1/me/progress`, () => (fail ? problem(500, 'internal_error') : HttpResponse.json(emptyProgress))),
    )
    openProgress()
    expect(await screen.findByRole('alert')).toHaveTextContent('Your progress did not load.')
    fail = false
    await userEvent.click(screen.getByRole('button', { name: 'Try again' }))
    expect(await screen.findByRole('heading', { name: 'No attempts yet' })).toBeInTheDocument()
  })
})

describe('progress across accounts in one tab', () => {
  /** The first account's token gets its progress; any other account waits on `gate` and has none. */
  function progressByAccount(gate: Promise<void>) {
    server.use(
      http.get(`${API_URL}/v1/me/progress`, async ({ request }) => {
        if (request.headers.get('Authorization') === `Bearer ${TEST_ACCESS_TOKEN}`) return HttpResponse.json(progress)
        await gate
        return HttpResponse.json(emptyProgress)
      }),
    )
  }

  /** Keys of cached queries other than the public demo, which anyone may see. */
  function signedInQueries(queryClient: QueryClient) {
    return queryClient
      .getQueryCache()
      .getAll()
      .map((query) => query.queryKey)
      .filter((key) => key[0] !== 'demo-scenarios')
  }

  async function signOut() {
    await userEvent.click(within(screen.getByRole('navigation', { name: 'App' })).getByRole('button', { name: 'Sign out' }))
  }

  it('never shows the previous account its progress after a sign out and a new sign in', async () => {
    const gate = deferred()
    progressByAccount(gate.promise)
    const { router } = openProgress()
    expect(await screen.findByRole('region', { name: 'Totals' })).toBeInTheDocument()

    await signOut()
    await waitFor(() => {
      expect(router.state.location.pathname).toBe('/')
    })
    await router.navigate('/sign-in', { state: { from: '/app/progress' } })
    expect(await screen.findByRole('heading', { level: 1, name: 'Sign in' })).toBeInTheDocument()
    await userEvent.type(screen.getByLabelText('Email'), 'bob@example.com')
    await userEvent.type(screen.getByLabelText('Password'), 'Correct horse 1!')
    await userEvent.click(screen.getByRole('button', { name: 'Sign in' }))
    await waitFor(() => {
      expect(router.state.location.pathname).toBe('/app/progress')
    })

    // The second account's progress is still on its way: nothing of the first account may show.
    expect(await screen.findByRole('status', { name: 'Loading your progress' })).toBeInTheDocument()
    expect(screen.queryByRole('region', { name: 'Totals' })).toBeNull()
    gate.release()
    expect(await screen.findByRole('heading', { name: 'No attempts yet' })).toBeInTheDocument()
  })

  it('drops private data from the cache when the visitor signs out', async () => {
    const { router, queryClient } = openProgress()
    expect(await screen.findByRole('region', { name: 'Totals' })).toBeInTheDocument()
    expect(signedInQueries(queryClient)).not.toHaveLength(0)
    await signOut()
    await waitFor(() => {
      expect(router.state.location.pathname).toBe('/')
    })
    expect(signedInQueries(queryClient)).toEqual([])
  })

  it('drops private data from the cache when the API ends the session', async () => {
    const { router, queryClient } = openProgress()
    expect(await screen.findByRole('region', { name: 'Totals' })).toBeInTheDocument()
    server.use(http.get(`${API_URL}/v1/me/progress`, () => gatewayError(401, 'Unauthorized')))
    await queryClient.refetchQueries()
    await waitFor(() => {
      expect(router.state.location.pathname).toBe('/sign-in')
    })
    expect(signedInQueries(queryClient)).toEqual([])
  })
})
