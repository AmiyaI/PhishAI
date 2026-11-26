import { act, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { mockMatchMedia } from '../../test/media.ts'
import { MotionProvider } from '../../motion/MotionProvider.tsx'
import { OFFER_DWELL_MS, SoundOffer, SoundToggle } from './SoundControls.tsx'
import { SoundProvider } from './SoundProvider.tsx'
import { soundKeys, unsavedLine } from './soundStore.ts'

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

  it('never while the page is hidden: the dwell stops when the tab is hidden and starts again when it is shown (Codex’s third pass on #32)', () => {
    const observer = drivenObserver()
    renderOffer()
    const visibility = (state: DocumentVisibilityState) => {
      Object.defineProperty(document, 'visibilityState', { configurable: true, value: state })
      act(() => {
        document.dispatchEvent(new Event('visibilitychange'))
      })
    }
    try {
      observer.show(0.5)
      visibility('hidden')
      act(() => {
        vi.advanceTimersByTime(OFFER_DWELL_MS * 3)
      })
      expect(made()).toBe(false)
      visibility('visible')
      act(() => {
        vi.advanceTimersByTime(OFFER_DWELL_MS - 50)
      })
      expect(made()).toBe(false)
      act(() => {
        vi.advanceTimersByTime(100)
      })
      expect(made()).toBe(true)
    } finally {
      Reflect.deleteProperty(document, 'visibilityState')
    }
  })

  it('a tall card scrolled to fill half the window between two observer steps still counts: the page checks as it scrolls (Codex’s third pass on #32)', () => {
    const observer = drivenObserver()
    renderOffer()
    const card = offer()
    if (!card) throw new Error('No offer.')
    Object.defineProperty(window, 'innerHeight', { configurable: true, value: 400 })
    try {
      // 180 px of a 900 px card visible in a 400 px window: the observer's last report (a fifth of it).
      const at = (visible: number) => {
        card.getBoundingClientRect = () => ({ top: 400 - visible, bottom: 400 - visible + 900, height: 900, left: 0, right: 300, width: 300, x: 0, y: 400 - visible, toJSON: () => ({}) })
      }
      at(180)
      observer.show(0.2, { height: 900, screen: 400 })
      // Scrolled to 207 px: past half the window, still under the next step (a quarter), so the observer says nothing.
      at(207)
      act(() => {
        window.dispatchEvent(new Event('scroll'))
      })
      act(() => {
        vi.advanceTimersByTime(OFFER_DWELL_MS + 50)
      })
      expect(made()).toBe(true)
    } finally {
      Object.defineProperty(window, 'innerHeight', { configurable: true, value: 768 })
    }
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

  it('says plainly when turning sound on could not be saved: it stays off (Codex’s third pass on #32)', () => {
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('full')
    })
    drivenObserver()
    renderOffer()
    fireEvent.click(screen.getByRole('button', { name: 'Turn on sound' }))
    const line = screen.getByText(unsavedLine({ sound: true, vibration: false }) ?? 'missing', { selector: 'p[tabindex]' })
    expect(line).toHaveFocus()
    // Said once, by the line that took focus, not again by the region.
    expect(document.querySelector('[data-sound-status]')?.textContent).toBe('')
    vi.restoreAllMocks()
  })

  it('confirms only what was turned on: sound saved, vibration not (Codex’s fourth pass on #32)', () => {
    Object.defineProperty(navigator, 'vibrate', { configurable: true, value: vi.fn(() => true) })
    mockMatchMedia({ '(pointer: coarse)': true })
    const realSet = Storage.prototype.setItem.bind(window.localStorage)
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation((key: string, value: string) => {
      if (key === soundKeys(LEARNER).vibration) throw new Error('full')
      realSet(key, value)
    })
    drivenObserver()
    renderOffer()
    fireEvent.click(screen.getByRole('button', { name: 'Turn them on' }))
    const line = screen.getByText(/^Sound is on\./, { selector: 'p[tabindex]' })
    expect(line).toHaveFocus()
    expect(line).toHaveTextContent('This browser could not save the vibration setting on this device, so vibration stays off.')
    expect(line).not.toHaveTextContent('Sound and vibration are on')
    expect(window.localStorage.getItem(soundKeys(LEARNER).sound)).toBe('on')
    expect(window.localStorage.getItem(soundKeys(LEARNER).vibration)).toBeNull()
    vi.restoreAllMocks()
    Reflect.deleteProperty(navigator, 'vibrate')
  })

  it('follows what is on now: sound switched off on the same screen after turning it on is never said to be on (Codex’s review of #38)', () => {
    drivenObserver()
    render(
      <MotionProvider>
        <SoundProvider owner={LEARNER} loadEngine={() => new Promise(() => undefined)}>
          <SoundOffer event="answer:first" eligible />
          <SoundToggle />
        </SoundProvider>
      </MotionProvider>,
    )
    fireEvent.click(screen.getByRole('button', { name: 'Turn on sound' }))
    const line = screen.getByText(/^Sound is on\./, { selector: 'p[tabindex]' })
    fireEvent.click(screen.getByRole('switch', { name: 'Sound' }))
    expect(line).not.toHaveTextContent('Sound is on')
    expect(line).toHaveTextContent('Sound stays off. The speaker in the round bar turns sound on whenever you like.')
    // And back on: the line says so again, never that sound stays off.
    fireEvent.click(screen.getByRole('switch', { name: 'Sound' }))
    expect(line).toHaveTextContent(/^Sound is on\./)
    window.localStorage.clear()
  })

  it('follows what is on now after No thanks too: sound switched on afterwards is not said to stay off', () => {
    drivenObserver()
    render(
      <MotionProvider>
        <SoundProvider owner={LEARNER} loadEngine={() => new Promise(() => undefined)}>
          <SoundOffer event="answer:first" eligible />
          <SoundToggle />
        </SoundProvider>
      </MotionProvider>,
    )
    fireEvent.click(screen.getByRole('button', { name: 'No thanks' }))
    const line = screen.getByText(/^Sound stays off\./, { selector: 'p[tabindex]' })
    fireEvent.click(screen.getByRole('switch', { name: 'Sound' }))
    expect(line).toHaveTextContent(/^Sound is on\./)
    window.localStorage.clear()
  })
})
