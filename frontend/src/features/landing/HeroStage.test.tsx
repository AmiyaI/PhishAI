import { act, render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router'
import { describe, expect, it, vi } from 'vitest'
import { mockMatchMedia } from '../../test/media.ts'
import { heroConduitsArt, heroFishArt } from './art.ts'
import { PULSE_POINTS } from './conduits.ts'
import { hero } from './content.ts'
import { HeroStage } from './HeroStage.tsx'
import { AMBIENT_STORAGE_KEY } from './useAmbientMotion.ts'

const REDUCED = '(prefers-reduced-motion: reduce)'

/** A controllable IntersectionObserver: `show(ratio)` reports how much of the observed element is on screen. */
function mockIntersection() {
  const callbacks: IntersectionObserverCallback[] = []
  class FakeObserver {
    constructor(callback: IntersectionObserverCallback) {
      callbacks.push(callback)
    }
    observe = vi.fn()
    disconnect = vi.fn()
    unobserve = vi.fn()
    takeRecords = () => []
  }
  vi.stubGlobal('IntersectionObserver', FakeObserver)
  return {
    show(ratio: number) {
      const entry = { isIntersecting: ratio > 0, intersectionRatio: ratio } as IntersectionObserverEntry
      act(() => {
        for (const callback of callbacks) callback([entry], {} as IntersectionObserver)
      })
    },
  }
}

function renderHero(media: Record<string, boolean> = {}) {
  const controls = mockMatchMedia(media)
  const view = render(
    <MemoryRouter>
      <HeroStage />
    </MemoryRouter>,
  )
  const stage = screen.getByRole('region', { name: hero.headingLines.join(' ') })
  return { ...view, controls, stage }
}

function setVisibility(state: DocumentVisibilityState) {
  Object.defineProperty(document, 'visibilityState', { configurable: true, get: () => state })
  act(() => {
    document.dispatchEvent(new Event('visibilitychange'))
  })
}

describe('hero stage', () => {
  it('leads with the headline and one primary action', () => {
    const { stage } = renderHero()
    expect(within(stage).getByRole('heading', { level: 1 })).toHaveTextContent(hero.headingLines.join(' '))
    expect(within(stage).getByRole('link', { name: hero.cta })).toHaveAttribute('href', '/#demo')
    // The pause control is the only other control above the sample.
    expect(within(stage).getAllByRole('button')).toHaveLength(1)
  })

  it('shows the fish as the eager, high priority, decorative hero picture', () => {
    const { stage } = renderHero()
    const slot = stage.querySelector('[data-art="hero-fish"]')
    const image = slot?.querySelector('img')
    if (!image) throw new Error('No hero fish.')
    const [base] = heroFishArt.renditions
    expect(image).toHaveAttribute('alt', '')
    expect(image).toHaveAttribute('fetchpriority', 'high')
    expect(image).not.toHaveAttribute('loading')
    expect(image).toHaveAttribute('width', String(base.width))
    expect(image).toHaveAttribute('height', String(base.height))
    expect(image).toHaveAttribute('src', base.fallback)
    expect(image).toHaveAttribute('sizes', heroFishArt.sizes)
    const sources = [...(slot?.querySelectorAll('source') ?? [])]
    expect(sources.map((source) => source.getAttribute('type'))).toEqual(['image/avif', 'image/webp'])
    expect(sources[0]).toHaveAttribute('srcset', heroFishArt.renditions.map((r) => `${r.avif} ${String(r.width)}w`).join(', '))
    // Nothing in the hero is announced as an image: the headline carries the meaning.
    expect(within(stage).queryByRole('img')).toBeNull()
  })

  it('draws the conduits lazily, hidden from assistive technology, with a pulse along each tube', () => {
    const { stage } = renderHero()
    const layer = stage.querySelector('[data-art="hero-conduits"]')
    expect(layer).toHaveAttribute('aria-hidden', 'true')
    const images = [...(layer?.querySelectorAll('img') ?? [])]
    // One centred copy from sm, and a copy per upper corner on phones: one file, fetched once.
    expect(images).toHaveLength(3)
    for (const image of images) {
      expect(image).toHaveAttribute('loading', 'lazy')
      expect(image).toHaveAttribute('decoding', 'async')
      expect(image).toHaveAttribute('alt', '')
      expect(image).toHaveAttribute('src', heroConduitsArt.renditions[0].fallback)
    }
    // Two conduits in the wide copy, one in each phone copy.
    expect(layer?.querySelectorAll('.hero-pulse')).toHaveLength(PULSE_POINTS * 4)
  })

  it('pauses and resumes the background motion from its control, and remembers the choice', async () => {
    const { stage, unmount } = renderHero()
    expect(stage).toHaveAttribute('data-ambient', 'running')
    const pause = screen.getByRole('button', { name: 'Pause background motion' })
    expect(pause).toHaveAttribute('aria-pressed', 'false')

    await userEvent.click(pause)
    expect(stage).toHaveAttribute('data-ambient', 'paused')
    const play = screen.getByRole('button', { name: 'Play background motion' })
    expect(play).toHaveAttribute('aria-pressed', 'true')
    expect(window.localStorage.getItem(AMBIENT_STORAGE_KEY)).toBe('paused')

    // The next visit starts paused.
    unmount()
    const again = renderHero()
    expect(again.stage).toHaveAttribute('data-ambient', 'paused')
    await userEvent.click(screen.getByRole('button', { name: 'Play background motion' }))
    expect(again.stage).toHaveAttribute('data-ambient', 'running')
    expect(window.localStorage.getItem(AMBIENT_STORAGE_KEY)).toBeNull()
  })

  it('works from the keyboard', async () => {
    const { stage } = renderHero()
    const pause = screen.getByRole('button', { name: 'Pause background motion' })
    pause.focus()
    await userEvent.keyboard('{Enter}')
    expect(stage).toHaveAttribute('data-ambient', 'paused')
    await userEvent.keyboard(' ')
    expect(stage).toHaveAttribute('data-ambient', 'running')
  })

  it('still pauses when storage is blocked', async () => {
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('blocked')
    })
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new Error('blocked')
    })
    const { stage } = renderHero()
    await userEvent.click(screen.getByRole('button', { name: 'Pause background motion' }))
    expect(stage).toHaveAttribute('data-ambient', 'paused')
  })

  it('moves nothing and offers no pause control under reduced motion', () => {
    const { stage, controls } = renderHero({ [REDUCED]: true })
    expect(stage).toHaveAttribute('data-ambient', 'paused')
    expect(screen.queryByRole('button', { name: /background motion/ })).toBeNull()
    // Turning the setting off at the system level brings the motion and its control back.
    act(() => {
      controls.set(REDUCED, false)
    })
    expect(stage).toHaveAttribute('data-ambient', 'running')
    expect(screen.getByRole('button', { name: 'Pause background motion' })).toBeVisible()
  })

  it('pauses while the stage is off screen and while the tab is hidden', () => {
    const intersection = mockIntersection()
    const { stage } = renderHero()
    intersection.show(0.05)
    expect(stage).toHaveAttribute('data-ambient', 'paused')
    intersection.show(0.6)
    expect(stage).toHaveAttribute('data-ambient', 'running')

    setVisibility('hidden')
    expect(stage).toHaveAttribute('data-ambient', 'paused')
    setVisibility('visible')
    expect(stage).toHaveAttribute('data-ambient', 'running')
  })
})
