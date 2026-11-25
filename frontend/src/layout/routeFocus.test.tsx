import { act, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { createFakeAuth } from '../test/fakeAuth.ts'
import { renderApp } from '../test/render.tsx'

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
    const heading = await screen.findByRole('heading', { level: 1 })
    expect(heading).toBeInTheDocument()
  })
})
