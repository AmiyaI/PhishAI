import { act, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { HttpResponse, http } from 'msw/http'
import { describe, expect, it } from 'vitest'
import { accessTokenFor, createFakeAuth, TEST_USER } from '../test/fakeAuth.ts'
import { API_URL, analysis } from '../test/fixtures.ts'
import { newLearner, regularLearner } from '../test/progression.ts'
import { renderApp } from '../test/render.tsx'
import { server } from '../test/server.ts'
import type { AuthUser } from './service.ts'

const BOB: AuthUser = { userId: 'sub-bob', email: 'bob@example.com' }
const DANA_LEVEL = 'Level 3 · Observer'
const BOB_LEVEL = 'Level 1 · Trainee'

/** Each account sees its own progress: Dana is at level 3, Bob has never played. */
function dataPerAccount() {
  server.use(
    http.get(`${API_URL}/v1/me/progression`, ({ request }) =>
      request.headers.get('Authorization') === `Bearer ${accessTokenFor(BOB)}`
        ? HttpResponse.json(newLearner)
        : HttpResponse.json(regularLearner),
    ),
    http.get(`${API_URL}/v1/me/reviews`, () => HttpResponse.json({ items: [] })),
    http.post(`${API_URL}/v1/analyses`, () => HttpResponse.json(analysis)),
  )
}

/** What another tab signing in or out looks like to this one: a storage event for Amplify's keys. */
function otherTabChangedStorage() {
  act(() => {
    window.dispatchEvent(new StorageEvent('storage', { key: 'CognitoIdentityServiceProvider.client.LastAuthUser' }))
  })
}

describe('a session changed in another tab', () => {
  it('drops the first account’s cache and page state when another account signs in', async () => {
    dataPerAccount()
    const auth = createFakeAuth({ signedIn: true })
    const { router, queryClient } = renderApp('/app/analyze', { auth })
    await userEvent.type(await screen.findByLabelText('Message or link'), 'Dear Dana, your parcel is held')
    await userEvent.click(screen.getByRole('button', { name: 'Check it' }))
    expect(await screen.findByRole('region', { name: 'Likely phishing' })).toBeInTheDocument()
    await router.navigate('/app')
    expect(await screen.findByRole('heading', { level: 1, name: DANA_LEVEL })).toBeInTheDocument()
    await router.navigate('/app/analyze')
    await userEvent.type(await screen.findByLabelText('Message or link'), 'Dana draft')

    auth.switchUser(BOB)
    otherTabChangedStorage()

    await waitFor(() => {
      expect(queryClient.getQueryCache().findAll({ queryKey: ['account', TEST_USER.userId] })).toHaveLength(0)
    })
    // The analyzer was remounted: nothing the first account typed or received is left.
    await waitFor(() => {
      expect(screen.getByLabelText('Message or link')).toHaveValue('')
    })
    expect(screen.queryByRole('region', { name: 'Likely phishing' })).toBeNull()

    await router.navigate('/app')
    expect(await screen.findByRole('heading', { level: 1, name: BOB_LEVEL })).toBeInTheDocument()
    expect(queryClient.getQueryCache().findAll({ queryKey: ['account', TEST_USER.userId] })).toHaveLength(0)
  })

  it('sends the visitor home when the account signs out in another tab', async () => {
    const auth = createFakeAuth({ signedIn: true })
    const { router, queryClient } = renderApp('/app', { auth })
    expect(await screen.findByRole('heading', { level: 1, name: DANA_LEVEL })).toBeInTheDocument()

    auth.switchUser(null)
    otherTabChangedStorage()

    await waitFor(() => {
      expect(router.state.location.pathname).toBe('/')
    })
    expect(queryClient.getQueryCache().findAll({ queryKey: ['account'] })).toHaveLength(0)
  })

  it('re-checks the session when the tab becomes visible again', async () => {
    dataPerAccount()
    const auth = createFakeAuth({ signedIn: true })
    const { queryClient } = renderApp('/app', { auth })
    expect(await screen.findByRole('heading', { level: 1, name: DANA_LEVEL })).toBeInTheDocument()

    auth.switchUser(BOB)
    act(() => {
      document.dispatchEvent(new Event('visibilitychange'))
    })

    expect(await screen.findByRole('heading', { level: 1, name: BOB_LEVEL })).toBeInTheDocument()
    expect(queryClient.getQueryCache().findAll({ queryKey: ['account', TEST_USER.userId] })).toHaveLength(0)
  })

  it('keeps the page as it is when storage changes for the same account or for something else', async () => {
    const auth = createFakeAuth({ signedIn: true })
    renderApp('/app/analyze', { auth })
    await userEvent.type(await screen.findByLabelText('Message or link'), 'Keep this')
    const reads = auth.getCurrentUser.mock.calls.length

    otherTabChangedStorage() // same account: a token refresh in the other tab
    act(() => {
      window.dispatchEvent(new StorageEvent('storage', { key: 'phishai-theme' }))
    })

    await waitFor(() => {
      expect(auth.getCurrentUser.mock.calls.length).toBe(reads + 1)
    })
    expect(screen.getByLabelText('Message or link')).toHaveValue('Keep this')
  })
})

describe('what this tab remembers for a learner', () => {
  const DANA_KEY = `phishai-last-round:${TEST_USER.userId}`
  const BOB_KEY = `phishai-last-round:${BOB.userId}`
  const remembered = () => Object.keys(window.sessionStorage).filter((key) => key.startsWith('phishai-last-round:')).sort()

  function leftByEarlierSessions() {
    window.sessionStorage.setItem(DANA_KEY, 'round-dana')
    window.sessionStorage.setItem(BOB_KEY, 'round-bob')
    window.sessionStorage.setItem('phishai-other', 'kept')
  }

  it('keeps only the signed in account’s entry on the first read after a reload', async () => {
    leftByEarlierSessions()
    const auth = createFakeAuth({ signedIn: true })
    renderApp('/app', { auth })
    expect(await screen.findByRole('heading', { level: 1, name: DANA_LEVEL })).toBeInTheDocument()
    expect(remembered()).toEqual([DANA_KEY])
    expect(window.sessionStorage.getItem('phishai-other')).toBe('kept')
  })

  it('keeps none of them when the reload finds nobody signed in', async () => {
    leftByEarlierSessions()
    renderApp('/', { auth: createFakeAuth({ signedIn: false }) })
    await waitFor(() => {
      expect(remembered()).toEqual([])
    })
  })

  it('drops them when the account signs out in another tab', async () => {
    window.sessionStorage.setItem(DANA_KEY, 'round-dana')
    const auth = createFakeAuth({ signedIn: true })
    renderApp('/app', { auth })
    expect(await screen.findByRole('heading', { level: 1, name: DANA_LEVEL })).toBeInTheDocument()
    expect(remembered()).toEqual([DANA_KEY])

    auth.switchUser(null)
    otherTabChangedStorage()
    await waitFor(() => {
      expect(remembered()).toEqual([])
    })
  })

  it('drops the first account’s when another one signs in in another tab', async () => {
    dataPerAccount()
    window.sessionStorage.setItem(DANA_KEY, 'round-dana')
    const auth = createFakeAuth({ signedIn: true })
    renderApp('/app', { auth })
    expect(await screen.findByRole('heading', { level: 1, name: DANA_LEVEL })).toBeInTheDocument()

    auth.switchUser(BOB)
    otherTabChangedStorage()
    expect(await screen.findByRole('heading', { level: 1, name: BOB_LEVEL })).toBeInTheDocument()
    expect(remembered()).toEqual([])
  })
})
