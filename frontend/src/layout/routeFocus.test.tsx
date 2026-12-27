import { act, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { HttpResponse, http } from 'msw/http'
import { describe, expect, it, vi } from 'vitest'
import { queryKeys } from '../api/queryKeys.ts'
import { deferred } from '../test/deferred.ts'
import { createFakeAuth, TEST_USER } from '../test/fakeAuth.ts'
import { API_URL } from '../test/fixtures.ts'
import { regularLearner } from '../test/progression.ts'
import { renderApp } from '../test/render.tsx'
import { server } from '../test/server.ts'

/** The first of several matches (the header bar and its menu both list the links). */
function first(elements: HTMLElement[]): HTMLElement {
  const [element] = elements
  if (!element) throw new Error('No element.')
  return element
}

function openApp(path: string) {
  return renderApp(path, { auth: createFakeAuth({ signedIn: true }) })
}

describe('focus on a route change in the app', () => {
  it('moves to the new page’s heading when a header link is followed', async () => {
    openApp('/app/progress')
    await screen.findByRole('heading', { level: 1, name: 'Progress' })
    await userEvent.click(first(screen.getAllByRole('link', { name: 'Review' })))
    expect(await screen.findByRole('heading', { level: 1, name: 'Review' })).toHaveFocus()
  })

  it('has focus on the new heading in the same moment the heading is put in the page, so nothing can see focus left behind', async () => {
    openApp('/app/progress')
    await screen.findByRole('heading', { level: 1, name: 'Progress' })
    // Where focus is when the heading first appears, seen before any later task runs (as a slow machine's test or a screen reader may).
    let seen: Element | null | undefined
    const watch = new MutationObserver(() => {
      if (seen !== undefined) return
      const heading = document.querySelector('main h1')
      if (heading?.textContent === 'Review') seen = document.activeElement
    })
    watch.observe(document.body, { childList: true, subtree: true })
    await userEvent.click(first(screen.getAllByRole('link', { name: 'Review' })))
    const heading = await screen.findByRole('heading', { level: 1, name: 'Review' })
    watch.disconnect()
    expect(seen).toBe(heading)
  })

  it('moves to the main region while the new page is still loading, never to the page', async () => {
    const { router } = openApp('/app/review')
    await screen.findByRole('heading', { level: 1, name: 'Review' })
    first(screen.getAllByRole('link', { name: 'Home' })).focus()
    await act(() => router.navigate('/app'))
    // Main while the page loads, its heading once it has one: never the page itself.
    expect(document.activeElement).not.toBe(document.body)
    expect(document.getElementById('main')?.contains(document.activeElement)).toBe(true)
  })

  it('leaves focus alone on the first render, and where a page already put it', async () => {
    openApp('/app/round')
    // The round puts focus on its own heading; the layout does not take it away.
    const heading = await screen.findByRole('heading', { level: 1, name: 'No round in progress' })
    await waitFor(() => {
      expect(document.activeElement).toBe(heading)
    })
  })

  it('hands focus to the heading of a page that loads late, when the learner stayed put', async () => {
    const gate = deferred()
    server.use(
      http.get(`${API_URL}/v1/me/progression`, async () => {
        await gate.promise
        return HttpResponse.json(regularLearner)
      }),
    )
    const { router } = openApp('/app/review')
    await screen.findByRole('heading', { level: 1, name: 'Review' })
    await act(() => router.navigate('/app'))
    expect(document.activeElement).toBe(document.getElementById('main'))
    gate.release()
    const heading = await screen.findByRole('heading', { level: 1, name: 'Level 3 · Observer' })
    await waitFor(() => {
      expect(document.activeElement).toBe(heading)
    })
  })

  it('does not take focus back to a page that loads late once the learner moved on', async () => {
    const gate = deferred()
    server.use(
      http.get(`${API_URL}/v1/me/progression`, async () => {
        await gate.promise
        return HttpResponse.json(regularLearner)
      }),
    )
    const { router } = openApp('/app/review')
    await screen.findByRole('heading', { level: 1, name: 'Review' })
    await act(() => router.navigate('/app'))
    expect(document.activeElement).toBe(document.getElementById('main'))
    const moved = first(screen.getAllByRole('link', { name: 'Progress' }))
    moved.focus()
    gate.release()
    await screen.findByRole('heading', { level: 1, name: 'Level 3 · Observer' })
    await new Promise((resolve) => setTimeout(resolve, 50))
    expect(document.activeElement).toBe(moved)
  })

  it('hands focus to the heading of a page that loads late after a header link was pressed', async () => {
    const gate = deferred()
    server.use(
      http.get(`${API_URL}/v1/me/progression`, async () => {
        await gate.promise
        return HttpResponse.json(regularLearner)
      }),
    )
    openApp('/app/review')
    await screen.findByRole('heading', { level: 1, name: 'Review' })
    await userEvent.click(first(screen.getAllByRole('link', { name: 'Home' })))
    await waitFor(() => {
      expect(document.activeElement).toBe(document.getElementById('main'))
    })
    gate.release()
    const heading = await screen.findByRole('heading', { level: 1, name: 'Level 3 · Observer' })
    await waitFor(() => {
      expect(document.activeElement).toBe(heading)
    })
    expect(screen.getAllByRole('status').some((element) => element.textContent === 'Level 3 · Observer')).toBe(false)
  })

  it('does not take focus to a page that loads late after a newer press that moved no focus, and announces it instead', async () => {
    const gate = deferred()
    server.use(
      http.get(`${API_URL}/v1/me/progression`, async () => {
        await gate.promise
        return HttpResponse.json(regularLearner)
      }),
    )
    const { router } = openApp('/app/review')
    await screen.findByRole('heading', { level: 1, name: 'Review' })
    await act(() => router.navigate('/app'))
    const main = document.getElementById('main')
    expect(document.activeElement).toBe(main)
    // A switch or a screen reader activating the theme toggle: a press, with no DOM focus change.
    act(() => {
      first(screen.getAllByRole('button', { name: /^Switch to .* theme$/ })).click()
    })
    gate.release()
    const heading = await screen.findByRole('heading', { level: 1, name: 'Level 3 · Observer' })
    await new Promise((resolve) => setTimeout(resolve, 50))
    expect(heading).not.toHaveFocus()
    expect(document.activeElement).toBe(main)
    await waitFor(() => {
      expect(screen.getAllByRole('status').some((element) => element.textContent === 'Level 3 · Observer')).toBe(true)
    })
  })

  it('says a late heading once, for its own navigation: a later visit to the same page does not replay it', async () => {
    const gate = deferred()
    server.use(
      http.get(`${API_URL}/v1/me/progression`, async () => {
        await gate.promise
        return HttpResponse.json(regularLearner)
      }),
    )
    const { router } = openApp('/app/review')
    await screen.findByRole('heading', { level: 1, name: 'Review' })
    await act(() => router.navigate('/app'))
    act(() => {
      first(screen.getAllByRole('button', { name: /^Switch to .* theme$/ })).click()
    })
    gate.release()
    await screen.findByRole('heading', { level: 1, name: 'Level 3 · Observer' })
    const said = () => screen.getAllByRole('status').filter((element) => element.textContent === 'Level 3 · Observer')
    await waitFor(() => {
      expect(said()).toHaveLength(1)
    })
    await act(() => router.navigate('/app/review'))
    await screen.findByRole('heading', { level: 1, name: 'Review' })
    await act(() => router.navigate('/app'))
    expect(await screen.findByRole('heading', { level: 1, name: 'Level 3 · Observer' })).toHaveFocus()
    expect(said()).toHaveLength(0)
  })

  it('leaves focus on the main region when the learner went there with Skip to content while the page loaded', async () => {
    const gate = deferred()
    server.use(
      http.get(`${API_URL}/v1/me/progression`, async () => {
        await gate.promise
        return HttpResponse.json(regularLearner)
      }),
    )
    const { router } = openApp('/app/review')
    await screen.findByRole('heading', { level: 1, name: 'Review' })
    await act(() => router.navigate('/app'))
    const main = document.getElementById('main')
    expect(document.activeElement).toBe(main)
    // The skip link, then where it leads (the browser focuses the target of #main).
    screen.getByRole('link', { name: 'Skip to content' }).focus()
    main?.focus()
    gate.release()
    await screen.findByRole('heading', { level: 1, name: 'Level 3 · Observer' })
    await new Promise((resolve) => setTimeout(resolve, 50))
    expect(document.activeElement).toBe(main)
  })

  it('hands focus to the heading of a page that loaded late without scrolling when the link named a place on it', async () => {
    const gate = deferred()
    server.use(
      http.get(`${API_URL}/v1/me/progression`, async () => {
        await gate.promise
        return HttpResponse.json(regularLearner)
      }),
    )
    const { router } = openApp('/app/review')
    await screen.findByRole('heading', { level: 1, name: 'Review' })
    const focus = vi.spyOn(HTMLElement.prototype, 'focus')
    await act(() => router.navigate('/app#streak'))
    // Still loading: the main region holds focus, placed without scrolling.
    const main = document.querySelector('main')
    expect(document.activeElement).toBe(main)
    gate.release()
    const heading = await screen.findByRole('heading', { level: 1, name: 'Level 3 · Observer' })
    await waitFor(() => {
      expect(heading).toHaveFocus()
    })
    const placed = focus.mock.calls.filter((_, index) => focus.mock.contexts[index] === heading || focus.mock.contexts[index] === main).map(([options]) => options)
    expect(placed.length).toBeGreaterThanOrEqual(2)
    expect(placed.every((options) => options?.preventScroll === true)).toBe(true)
    focus.mockRestore()
  })

  it('leaves a link to a place on the page to the scroll: the heading takes focus from `#achievements` without scrolling (a newly mounted layout included)', async () => {
    const focus = vi.spyOn(HTMLElement.prototype, 'focus')
    const { router, queryClient } = renderApp('/privacy', { auth: createFakeAuth({ signedIn: true }) })
    // The progression cached, so the page is drawn with its sections in the commit that shows it.
    queryClient.setQueryData(queryKeys.progression(TEST_USER.userId), regularLearner)
    await screen.findByRole('heading', { level: 1 })
    await act(() => router.navigate('/app/progress#achievements'))
    const heading = await screen.findByRole('heading', { level: 1, name: 'Progress' })
    await screen.findByRole('region', { name: 'Achievements' })
    // Focus is in the new page, on its heading, and every focus the app placed on it left the scroll alone.
    expect(heading).toHaveFocus()
    const onHeading = focus.mock.calls.filter((_, index) => focus.mock.contexts[index] === heading).map(([options]) => options)
    expect(onHeading.length).toBeGreaterThan(0)
    expect(onHeading.every((options) => options?.preventScroll === true)).toBe(true)
    focus.mockRestore()
    // Without a hash the heading still takes focus.
    await act(() => router.navigate('/app/review'))
    expect(await screen.findByRole('heading', { level: 1, name: 'Review' })).toHaveFocus()
  })
})

describe('focus on a route change on the public pages', () => {
  it('moves to the new page’s heading when a footer link is followed', async () => {
    renderApp('/guides/fake-payment-emails')
    await screen.findByRole('heading', { level: 1, name: 'Is this PayPal email real? How to check it' })
    const footer = within(screen.getByRole('contentinfo'))
    await userEvent.click(footer.getByRole('link', { name: 'Brand watch' }))
    await waitFor(() => {
      expect(document.title).toContain('Brand watch')
    })
    expect(screen.getByRole('heading', { level: 1 })).toHaveFocus()
  })

  it('leaves focus to the browser when the page is loaded', async () => {
    renderApp('/guides')
    await screen.findByRole('heading', { level: 1 })
    expect(document.body).toHaveFocus()
  })

  it('goes to the section a link names, on the same page and on another', async () => {
    const { router } = renderApp('/guides/clicked-a-phishing-link')
    await screen.findByRole('heading', { level: 1 })
    await userEvent.click(first(screen.getAllByRole('link', { name: 'You typed a password' })))
    await waitFor(() => {
      expect(document.getElementById('password')).toHaveFocus()
    })
    await act(() => router.navigate('/guides/changed-bank-details#sent'))
    await waitFor(() => {
      expect(document.getElementById('sent')).toHaveFocus()
    })
  })

  it('does not scroll when it takes focus on the way back, so the reader is where they were', async () => {
    const focus = vi.spyOn(HTMLElement.prototype, 'focus')
    const { router } = renderApp('/guides')
    await screen.findByRole('heading', { level: 1 })
    await act(() => router.navigate('/brand-watch'))
    await waitFor(() => {
      expect(document.title).toContain('Brand watch')
    })
    focus.mockClear()
    await act(() => router.navigate(-1))
    await waitFor(() => {
      expect(screen.getByRole('heading', { level: 1 })).toHaveFocus()
    })
    expect(focus.mock.calls.length).toBeGreaterThan(0)
    expect(focus.mock.calls.every(([options]) => options?.preventScroll === true)).toBe(true)
    focus.mockRestore()
  })
})
