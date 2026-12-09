// Navigation to a route whose chunk is slow, rendered without the shared helper (src/test/render.tsx
// has every chunk loaded already, so it can never see a late download). Two cases a browser meets:
// a signed in page whose own chunk is late while the layout is there, and a public page followed
// into the signed in app on a visit that has downloaded none of it. In each the page the learner
// is on stays until the next one can replace it, in one step, with focus theirs until then; the
// layout around it is never rebuilt or shown without its page. A chunk that fails is in
// layoutChunkFailure.test.tsx and e2e/resilience.spec.ts.
import { act, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { deferred } from '../test/deferred.ts'
import { createFakeAuth } from '../test/fakeAuth.ts'
import { renderApp } from '../test/appRender.tsx'

/** The chunks this file holds back until a test releases them. */
const held = vi.hoisted(() => ({ layout: null as Promise<void> | null, review: null as Promise<void> | null, layoutArrived: null as Promise<void> | null }))
vi.mock('../layout/AppLayout.tsx', async (importOriginal) => {
  if (held.layout) await held.layout
  return importOriginal<typeof import('../layout/AppLayout.tsx')>()
})
vi.mock('../features/review/ReviewPage.tsx', async (importOriginal) => {
  if (held.review) await held.review
  return importOriginal<typeof import('../features/review/ReviewPage.tsx')>()
})

const signedIn = () => createFakeAuth({ signedIn: true })

/** Lets the router and React take in what arrived (no timer: what is waited for is the chunk itself). */
async function settle() {
  await act(async () => {
    for (let turn = 0; turn < 10; turn++) await Promise.resolve()
  })
}

/** How many main regions the page has at every change to it, so a frame with none or two shows. */
function watchMainRegions() {
  const counts = new Set<number>()
  const record = () => counts.add(document.querySelectorAll('main').length)
  const watch = new MutationObserver(record)
  watch.observe(document.body, { childList: true, subtree: true })
  record()
  return {
    counts,
    stop: () => {
      watch.disconnect()
    },
  }
}

// In order: the first test is the visit that downloads the layout, which the second then has.
describe('following a link to a route whose chunk is slow', () => {
  it('keeps the public page, and focus on the link, while the signed in app downloads, then swaps to the app in one step with focus on its heading', async () => {
    const layout = deferred()
    held.layout = layout.promise
    const { router } = renderApp('/privacy', { auth: signedIn() })
    const link = (await screen.findAllByRole('link', { name: 'Open the app' }))[0]
    if (!link) throw new Error('No link to the app.')
    const publicHeading = screen.getByRole('heading', { level: 1 })
    const main = watchMainRegions()
    await userEvent.click(link)
    await settle()
    // Held: the page the learner is on, untouched, and no placeholder or half built app beside it.
    expect(router.state.navigation.state).toBe('loading')
    expect(router.state.location.pathname).toBe('/privacy')
    expect(publicHeading).toBeInTheDocument()
    expect(screen.queryByRole('status', { name: 'Loading' })).toBeNull()
    expect(screen.queryByRole('navigation', { name: 'App' })).toBeNull()
    expect(link).toHaveFocus()
    layout.release()
    const heading = await screen.findByRole('heading', { level: 1, name: /^Level \d+ · / })
    main.stop()
    // One main region in every state the page passed through, the app's header in place of the public one, focus on the new page.
    expect([...main.counts]).toEqual([1])
    expect(router.state.location.pathname).toBe('/app')
    expect(screen.queryByRole('navigation', { name: 'Main' })).toBeNull()
    expect(screen.getAllByRole('navigation', { name: 'App' }).length).toBeGreaterThan(0)
    expect(heading).toHaveFocus()
    held.layout = null
  })

  it('keeps the page and the layout around it while the next page’s chunk downloads, then shows the new page in the same layout with focus on its heading', async () => {
    const review = deferred()
    held.review = review.promise
    const { router } = renderApp('/app', { auth: signedIn() })
    await screen.findByRole('heading', { level: 1, name: /^Level \d+ · / })
    const header = document.querySelector('header')
    const footer = document.querySelector('footer')
    if (!header || !footer) throw new Error('The layout has no header or footer.')
    const mainRegion = screen.getByRole('main')
    const link = within(header).getAllByRole('link', { name: 'Review' })[0]
    if (!link) throw new Error('No Review link.')
    const regions = watchMainRegions()
    await userEvent.click(link)
    await settle()
    // Held: still Home, in the same layout, no placeholder; focus is where the learner put it (the link they pressed), not lost to the page.
    expect(router.state.navigation.state).toBe('loading')
    expect(router.state.location.pathname).toBe('/app')
    expect(screen.getByRole('heading', { level: 1, name: /^Level \d+ · / })).toBeInTheDocument()
    expect(screen.queryByRole('status', { name: 'Loading' })).toBeNull()
    expect(link).toHaveFocus()
    expect(document.activeElement).not.toBe(document.body)
    review.release()
    const heading = await screen.findByRole('heading', { level: 1, name: 'Review' })
    regions.stop()
    // The layout was never rebuilt (the same elements), never without a main region, and focus is on the new page's heading.
    expect(document.querySelector('header')).toBe(header)
    expect(document.querySelector('footer')).toBe(footer)
    expect(screen.getByRole('main')).toBe(mainRegion)
    expect([...regions.counts]).toEqual([1])
    expect(router.state.location.pathname).toBe('/app/review')
    expect(heading).toHaveFocus()
    held.review = null
  })
})
