import { act, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { HttpResponse, http } from 'msw/http'
import { describe, expect, it } from 'vitest'
import { deferred } from '../test/deferred.ts'
import { createFakeAuth } from '../test/fakeAuth.ts'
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
})
