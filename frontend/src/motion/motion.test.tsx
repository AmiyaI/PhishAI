import { act, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { useCallback, useRef } from 'react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { mockMatchMedia } from '../test/media.ts'
import { mockIntersection, mockWebAnimations, setVisibility } from '../test/motion.ts'
import { MotionProvider } from './MotionProvider.tsx'
import { MotionToggle } from './MotionToggle.tsx'
import { MOTION_STORAGE_KEY, REDUCED_MOTION_QUERY, useMotion } from './motionStore.ts'
import { useScriptedMotion } from './useScriptedMotion.ts'
import { isWatched } from './useSectionMotion.ts'
import { useSectionMotion } from './useSectionMotion.ts'

/** A section with one scripted animation, as the luminous sections are built. */
function Section() {
  const section = useRef<HTMLElement>(null)
  const motion = useSectionMotion(section)
  const build = useCallback(
    ({ width }: { width: number }) => {
      const target = section.current?.querySelector('.light')
      return target ? [{ element: target, keyframes: [{ transform: `translateX(${String(width)}px)` }], timing: { duration: 4000, iterations: Infinity } }] : []
    },
    [],
  )
  useScriptedMotion(section, motion, build)
  return (
    <section ref={section} aria-label="Lit" data-motion={motion}>
      <span className="light" />
    </section>
  )
}

function Still() {
  return <p>{useMotion().still ? 'still' : 'moving'}</p>
}

function renderSite(media: Record<string, boolean> = {}) {
  const controls = mockMatchMedia(media)
  const view = render(
    <MotionProvider>
      <Section />
      <Still />
      <footer>
        <MotionToggle />
      </footer>
    </MotionProvider>,
  )
  return { ...view, controls, section: screen.getByRole('region', { name: 'Lit' }) }
}

let animations: ReturnType<typeof mockWebAnimations> | null = null
afterEach(() => {
  animations?.restore()
  animations = null
})

describe('motion', () => {
  it('runs by default, and the footer control stops everything and remembers it', async () => {
    animations = mockWebAnimations()
    const { section, unmount } = renderSite()
    expect(section).toHaveAttribute('data-motion', 'running')
    expect(document.documentElement.dataset['motion']).toBe('auto')
    expect(animations.live()).toHaveLength(1)

    await userEvent.click(screen.getByRole('button', { name: 'Pause animations' }))
    expect(section).toHaveAttribute('data-motion', 'still')
    expect(document.documentElement.dataset['motion']).toBe('still')
    expect(screen.getByText('still')).toBeInTheDocument()
    // Still: the scripted animations are cancelled, not just held.
    expect(animations.live()).toHaveLength(0)
    expect(window.localStorage.getItem(MOTION_STORAGE_KEY)).toBe('paused')
    expect(screen.getByRole('status')).toHaveTextContent('Animations paused.')

    // The next visit starts still, and the control offers to play.
    unmount()
    const again = renderSite()
    expect(again.section).toHaveAttribute('data-motion', 'still')
    await userEvent.click(screen.getByRole('button', { name: 'Play animations' }))
    expect(again.section).toHaveAttribute('data-motion', 'running')
    expect(window.localStorage.getItem(MOTION_STORAGE_KEY)).toBeNull()
    expect(screen.getByRole('status')).toHaveTextContent('Animations playing.')
  })

  it('says its state one way: a label naming the action, with no pressed state', () => {
    renderSite()
    const control = screen.getByRole('button', { name: 'Pause animations' })
    expect(control).not.toHaveAttribute('aria-pressed')
    // Nothing is announced until the visitor uses it.
    expect(screen.getByRole('status')).toHaveTextContent('')
  })

  it('works from the keyboard', async () => {
    const { section } = renderSite()
    screen.getByRole('button', { name: 'Pause animations' }).focus()
    await userEvent.keyboard('{Enter}')
    expect(section).toHaveAttribute('data-motion', 'still')
    await userEvent.keyboard(' ')
    expect(section).toHaveAttribute('data-motion', 'running')
  })

  it('still pauses for the visit when storage is blocked', async () => {
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new Error('blocked')
    })
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('blocked')
    })
    const { section } = renderSite()
    await userEvent.click(screen.getByRole('button', { name: 'Pause animations' }))
    expect(section).toHaveAttribute('data-motion', 'still')
  })

  it('moves nothing under reduced motion, and offers no control there', () => {
    animations = mockWebAnimations()
    const { section, controls } = renderSite({ [REDUCED_MOTION_QUERY]: true })
    expect(section).toHaveAttribute('data-motion', 'still')
    expect(animations.created).toHaveLength(0)
    expect(screen.queryByRole('button', { name: /animations/ })).toBeNull()
    act(() => {
      controls.set(REDUCED_MOTION_QUERY, false)
    })
    expect(section).toHaveAttribute('data-motion', 'running')
    expect(screen.getByRole('button', { name: 'Pause animations' })).toBeVisible()
    expect(animations.live()).toHaveLength(1)
  })

  it('holds the animations off screen and in a hidden tab, and plays them again after', () => {
    animations = mockWebAnimations()
    const intersection = mockIntersection()
    const { section } = renderSite()
    const [animation] = animations.created
    if (!animation) throw new Error('No animation.')

    intersection.show(0.05)
    expect(section).toHaveAttribute('data-motion', 'paused')
    expect(animation.pause).toHaveBeenCalled()
    expect(animation.cancel).not.toHaveBeenCalled()
    intersection.show(0.6)
    expect(section).toHaveAttribute('data-motion', 'running')
    expect(animation.playState).toBe('running')

    setVisibility('hidden')
    expect(section).toHaveAttribute('data-motion', 'paused')
    expect(animation.playState).toBe('paused')
    setVisibility('visible')
    expect(animation.playState).toBe('running')
  })

  it('rebuilds scripted animations on a resize at the same point in their loop', () => {
    animations = mockWebAnimations()
    const observers: ResizeObserverCallback[] = []
    vi.stubGlobal(
      'ResizeObserver',
      class {
        constructor(callback: ResizeObserverCallback) {
          observers.push(callback)
        }
        observe = vi.fn()
        disconnect = vi.fn()
        unobserve = vi.fn()
      },
    )
    renderSite()
    const [first] = animations.created
    if (!first) throw new Error('No animation.')
    first.currentTime = 1234
    vi.spyOn(HTMLElement.prototype, 'offsetWidth', 'get').mockReturnValue(1200)
    act(() => {
      for (const callback of observers) callback([], {} as ResizeObserver)
    })
    expect(first.cancel).toHaveBeenCalled()
    const rebuilt = animations.live()
    expect(rebuilt).toHaveLength(1)
    expect(rebuilt[0]?.currentTime).toBe(1234)
    expect(rebuilt[0]?.keyframes).toEqual([{ transform: 'translateX(1200px)' }])
  })
})

describe('when a section counts as watched', () => {
  const screen800 = { height: 800 } as DOMRectReadOnly
  const rect = (height: number) => ({ height }) as DOMRectReadOnly
  it('is a tenth of it on screen, or half the screen taken by it', () => {
    expect(isWatched({ isIntersecting: true, intersectionRatio: 0.1 })).toBe(true)
    expect(isWatched({ isIntersecting: true, intersectionRatio: 0.05 })).toBe(false)
    // A section six screens tall fills the whole screen at a sixth of itself.
    expect(isWatched({ isIntersecting: true, intersectionRatio: 0.06, intersectionRect: rect(800), rootBounds: screen800 })).toBe(true)
    expect(isWatched({ isIntersecting: true, intersectionRatio: 0.03, intersectionRect: rect(300), rootBounds: screen800 })).toBe(false)
    expect(isWatched({ isIntersecting: false, intersectionRatio: 0, intersectionRect: rect(800), rootBounds: screen800 })).toBe(false)
  })
})
