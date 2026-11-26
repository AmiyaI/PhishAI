import { act, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { mockMatchMedia } from '../../test/media.ts'
import { MotionProvider } from '../../motion/MotionProvider.tsx'
import { OFFER_DWELL_MS, SoundOffer } from './SoundControls.tsx'
import { SoundProvider } from './SoundProvider.tsx'
import { soundKeys } from './soundStore.ts'

const LEARNER = 'sub-learner'
const OFFER = soundKeys(LEARNER).offer
const made = () => window.localStorage.getItem(OFFER) === 'made'
const offer = () => screen.queryByRole('group', { name: 'Sound can mark right answers and milestones. It is off now.' })

/** An observer the test drives: `show` reports how much of the offer is on screen, in a window `screen` pixels tall. */
function drivenObserver() {
  const observers: { callback: IntersectionObserverCallback; targets: Element[] }[] = []
  class Observer {
    targets: Element[] = []
    constructor(public callback: IntersectionObserverCallback) {
      observers.push(this)
    }
    observe(target: Element) {
      this.targets.push(target)
    }
    disconnect() {
      this.targets = []
    }
    unobserve() {
      this.targets = []
    }
    takeRecords() {
      return []
    }
  }
  vi.stubGlobal('IntersectionObserver', Observer)
  return {
    show(ratio: number, { height = 200, screen: tall = 800 }: { height?: number; screen?: number } = {}) {
      act(() => {
        for (const observer of observers) {
          for (const target of observer.targets) {
            const entry = { target, isIntersecting: ratio > 0, intersectionRatio: ratio, intersectionRect: { height: height * ratio }, rootBounds: { height: tall } }
            observer.callback([entry as unknown as IntersectionObserverEntry], observer as unknown as IntersectionObserver)
          }
        }
      })
    },
  }
}

function renderOffer() {
  return render(
    <MotionProvider>
      <SoundProvider owner={LEARNER} loadEngine={() => new Promise(() => undefined)}>
        <SoundOffer event="answer:first" eligible />
        <button type="button">Next message</button>
      </SoundProvider>
    </MotionProvider>,
  )
}

beforeEach(() => {
  mockMatchMedia()
  vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
})

afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

describe('the one time sound offer counts as made once it was presented (Codex’s verification of #32)', () => {
  it('without an observer, not as it is drawn, but when the learner next acts after it appeared', () => {
    vi.stubGlobal('IntersectionObserver', undefined)
    Reflect.deleteProperty(window, 'IntersectionObserver')
    renderOffer()
    expect(offer()).toBeInTheDocument()
    act(() => {
      vi.advanceTimersByTime(OFFER_DWELL_MS * 4)
    })
    expect(made()).toBe(false)
    fireEvent.pointerDown(screen.getByRole('button', { name: 'Next message' }))
    expect(made()).toBe(true)
  })

  it('when part of it has been on screen for a short dwell, not for a glimpse', () => {
    const observer = drivenObserver()
    renderOffer()
    observer.show(0.5)
    act(() => {
      vi.advanceTimersByTime(OFFER_DWELL_MS / 2)
    })
    observer.show(0)
    act(() => {
      vi.advanceTimersByTime(OFFER_DWELL_MS * 2)
    })
    expect(made()).toBe(false)
    // Half of it in view (Codex's case, which the old 60% threshold never counted), long enough.
    observer.show(0.5)
    act(() => {
      vi.advanceTimersByTime(OFFER_DWELL_MS)
    })
    expect(made()).toBe(true)
  })

  it('in a window shorter than the card: filling half the window counts, whatever share of the card that is', () => {
    const observer = drivenObserver()
    renderOffer()
    // A 900 px card in a 400 px window: at most 44% of it can be on screen. A fifth of it (180 px) is under half the window.
    observer.show(0.2, { height: 900, screen: 400 })
    act(() => {
      vi.advanceTimersByTime(OFFER_DWELL_MS)
    })
    expect(made()).toBe(false)
    observer.show(0.44, { height: 900, screen: 400 })
    act(() => {
      vi.advanceTimersByTime(OFFER_DWELL_MS)
    })
    expect(made()).toBe(true)
  })

  it('when focus enters it (a keyboard or screen reader user reaching its buttons), seen or not', () => {
    drivenObserver()
    renderOffer()
    act(() => {
      screen.getByRole('button', { name: 'Turn on sound' }).focus()
    })
    expect(made()).toBe(true)
  })

  it('never by being drawn alone, with an observer that reports nothing', () => {
    drivenObserver()
    renderOffer()
    act(() => {
      vi.advanceTimersByTime(OFFER_DWELL_MS * 10)
    })
    fireEvent.pointerDown(screen.getByRole('button', { name: 'Next message' }))
    expect(made()).toBe(false)
  })
})
