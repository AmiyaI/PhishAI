// A first visit to the signed in app: nothing of it is loaded yet. The signed in layout (its header,
// footer and the sound provider) and every page are lazily loaded routes (routes.tsx), each its own
// chunk, downloaded on the visit that first needs them. The shared helper (src/test/render.tsx) has
// them loaded, as a returning browser does; this file renders without it, with the layout's chunk
// held, and waits for each chunk itself (never inside a findBy's one second), so the path a new
// learner takes is tested as it runs. A layout chunk that fails is in layoutChunkFailure.test.tsx,
// and in a real browser in e2e/resilience.spec.ts.
import { act, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { createFakeAuth } from '../test/fakeAuth.ts'
import { renderApp } from '../test/appRender.tsx'

/** Each lazily loaded chunk this file waits for: held until released (the layout), and resolved once it has arrived. */
const chunks = vi.hoisted(() => {
  type Chunk = { hold: Promise<void> | null; release: () => void; arrived: Promise<void>; arrive: () => void }
  const make = (held: boolean): Chunk => {
    let release: () => void = () => undefined
    let arrive: () => void = () => undefined
    const hold = held
      ? new Promise<void>((resolve) => {
          release = resolve
        })
      : null
    const arrived = new Promise<void>((resolve) => {
      arrive = resolve
    })
    return { hold, release, arrived, arrive }
  }
  return {
    layout: make(true),
    home: make(false),
    round: make(false),
    review: make(false),
    analyze: make(false),
    progress: make(false),
  }
})

vi.mock('../layout/AppLayout.tsx', async (importOriginal) => {
  if (chunks.layout.hold) await chunks.layout.hold
  const module = await importOriginal<typeof import('../layout/AppLayout.tsx')>()
  chunks.layout.arrive()
  return module
})
vi.mock('../features/home/HomePage.tsx', async (importOriginal) => {
  const module = await importOriginal<typeof import('../features/home/HomePage.tsx')>()
  chunks.home.arrive()
  return module
})
vi.mock('../features/round/RoundPage.tsx', async (importOriginal) => {
  const module = await importOriginal<typeof import('../features/round/RoundPage.tsx')>()
  chunks.round.arrive()
  return module
})
vi.mock('../features/review/ReviewPage.tsx', async (importOriginal) => {
  const module = await importOriginal<typeof import('../features/review/ReviewPage.tsx')>()
  chunks.review.arrive()
  return module
})
vi.mock('../features/analyze/AnalyzePage.tsx', async (importOriginal) => {
  const module = await importOriginal<typeof import('../features/analyze/AnalyzePage.tsx')>()
  chunks.analyze.arrive()
  return module
})
vi.mock('../features/progress/ProgressPage.tsx', async (importOriginal) => {
  const module = await importOriginal<typeof import('../features/progress/ProgressPage.tsx')>()
  chunks.progress.arrive()
  return module
})

const signedIn = () => createFakeAuth({ signedIn: true })

/** Lets the router and React take in what arrived (no timer: what is waited for is the chunk itself). */
async function settle() {
  await act(async () => {
    for (let turn = 0; turn < 10; turn++) await Promise.resolve()
  })
}

// In order: the first test is the visit that downloads the layout.
describe('a first visit to the signed in app', () => {
  it('shows the page shaped placeholder while the layout’s chunk is on its way, then the layout and the page in one step, focus handed to the page as it arrives', async () => {
    renderApp('/app/round', { auth: signedIn() })
    await chunks.round.arrived
    await settle()
    // Held: the placeholder, which says what is loading, and nothing of the layout around it.
    const loading = screen.getByRole('status', { name: 'Loading' })
    expect(loading).toBeInTheDocument()
    expect(screen.queryByRole('banner')).toBeNull()
    expect(screen.queryByRole('main')).toBeNull()
    // The learner presses on the waiting page: focus is on the page itself, which is no one's (focusHandoff.ts).
    await userEvent.click(loading)
    expect(document.activeElement).toBe(document.body)
    // What the first frame with the layout holds: the header, the footer and the page in its main region together (the
    // round's own placeholder while it reads the round), never a layout without its page that the page then pushes into.
    let first: { header: boolean; footer: boolean; page: boolean } | null = null
    const watch = new MutationObserver(() => {
      if (first || !document.querySelector('header')) return
      first = { header: true, footer: document.querySelector('footer') !== null, page: (document.querySelector('main')?.childElementCount ?? 0) > 0 }
    })
    watch.observe(document.body, { childList: true, subtree: true })
    chunks.layout.release()
    await chunks.layout.arrived
    const heading = await screen.findByRole('heading', { level: 1, name: 'No round in progress' })
    watch.disconnect()
    expect(first).toEqual({ header: true, footer: true, page: true })
    expect(screen.queryByRole('status', { name: 'Loading' })).toBeNull()
    expect(within(screen.getByRole('banner')).getAllByRole('link', { name: 'Home' }).length).toBeGreaterThan(0)
    // An arrival no press here asked for: it takes focus only from where focus is no one's, the page itself, which it was.
    await waitFor(() => {
      expect(document.activeElement).toBe(heading)
    })
  })

  it.each([
    ['Home', '/app', 'home', /^Level \d+ · /],
    ['the review', '/app/review', 'review', 'Review'],
    ['the analyzer', '/app/analyze', 'analyze', 'Analyze'],
    ['progress', '/app/progress', 'progress', 'Progress'],
  ] as const)('loads %s on its first visit, its own chunk downloaded then', async (_, path, chunk, name) => {
    renderApp(path, { auth: signedIn() })
    await chunks[chunk].arrived
    expect(await screen.findByRole('heading', { level: 1, name })).toBeInTheDocument()
    expect(screen.getByRole('main')).toBeInTheDocument()
  })

  it('takes an old link to the trainer to Home on its first visit', async () => {
    const { router } = renderApp('/app/train', { auth: signedIn() })
    await chunks.home.arrived
    expect(await screen.findByRole('heading', { level: 1, name: /^Level \d+ · / })).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/app')
  })
})
