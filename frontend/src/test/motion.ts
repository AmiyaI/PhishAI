import { act } from '@testing-library/react'
import { vi } from 'vitest'

/** A stand in for a Web Animation, recording what it was asked to do. */
export class FakeAnimation {
  currentTime: number | null = 0
  playState: AnimationPlayState = 'running'
  readonly play = vi.fn(() => {
    this.playState = 'running'
  })
  readonly pause = vi.fn(() => {
    this.playState = 'paused'
  })
  readonly cancel = vi.fn(() => {
    this.playState = 'idle'
  })
  constructor(
    readonly element: Element,
    readonly keyframes: Keyframe[],
    readonly timing: KeyframeEffectOptions,
  ) {}
}

/**
 * jsdom has no Web Animations and lays nothing out. This gives elements an
 * `animate` that records fake animations and a laid out size, so scripted
 * motion can be tested. Undone by the setup's restoreMocks and unstubGlobals.
 */
export function mockWebAnimations(size = { width: 800, height: 450 }) {
  const created: FakeAnimation[] = []
  Object.defineProperty(Element.prototype, 'animate', {
    configurable: true,
    value(this: Element, keyframes: Keyframe[], timing: KeyframeEffectOptions) {
      const animation = new FakeAnimation(this, keyframes, timing)
      created.push(animation)
      return animation
    },
  })
  vi.spyOn(HTMLElement.prototype, 'offsetWidth', 'get').mockReturnValue(size.width)
  vi.spyOn(HTMLElement.prototype, 'offsetHeight', 'get').mockReturnValue(size.height)
  return {
    created,
    live: () => created.filter((animation) => animation.playState !== 'idle'),
    restore() {
      delete (Element.prototype as Partial<Element>).animate
    },
  }
}

/** A controllable IntersectionObserver: `show(ratio)` reports how much of every observed element is on screen. */
export function mockIntersection() {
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

export function setVisibility(state: DocumentVisibilityState) {
  Object.defineProperty(document, 'visibilityState', { configurable: true, get: () => state })
  act(() => {
    document.dispatchEvent(new Event('visibilitychange'))
  })
}
