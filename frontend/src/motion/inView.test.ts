import { afterEach, describe, expect, it, vi } from 'vitest'
import { observeInView, viewMargin } from './inView.ts'

/** Records every IntersectionObserver made: its options, and whether it was disconnected. */
function recordObservers() {
  const made: { options: IntersectionObserverInit | undefined; disconnected: boolean }[] = []
  class Recording {
    readonly record: (typeof made)[number]
    constructor(_callback: IntersectionObserverCallback, options?: IntersectionObserverInit) {
      this.record = { options, disconnected: false }
      made.push(this.record)
    }
    observe = vi.fn()
    unobserve = vi.fn()
    takeRecords = () => []
    disconnect = () => {
      this.record.disconnected = true
    }
  }
  vi.stubGlobal('IntersectionObserver', Recording)
  return made
}

function resizeTo(height: number) {
  vi.stubGlobal('innerHeight', height)
  window.dispatchEvent(new Event('resize'))
}

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('watching an element come into view', () => {
  it('turns shares of the window height into pixels, top and bottom only', () => {
    expect(viewMargin({ bottom: -0.25 }, 600)).toBe('0px 0px -150px 0px')
    expect(viewMargin({ top: 1, bottom: 1 }, 657)).toBe('657px 0px 657px 0px')
    expect(viewMargin({}, 900)).toBe('0px 0px 0px 0px')
  })

  it('observes with pixels from the window height, and again with fresh ones when the height changes', () => {
    const made = recordObservers()
    resizeTo(600)
    const stop = observeInView(document.body, { bottom: -0.25 }, () => undefined)
    expect(made.map((observer) => observer.options?.rootMargin)).toEqual(['0px 0px -150px 0px'])
    // A width only change keeps the observer.
    window.dispatchEvent(new Event('resize'))
    expect(made).toHaveLength(1)
    resizeTo(1000)
    expect(made.map((observer) => observer.options?.rootMargin)).toEqual(['0px 0px -150px 0px', '0px 0px -250px 0px'])
    expect(made[0]?.disconnected).toBe(true)
    stop()
    expect(made[1]?.disconnected).toBe(true)
    resizeTo(700)
    expect(made).toHaveLength(2)
  })

  it('leaves no percentage rootMargin anywhere in the site: a percentage resolves against the width', () => {
    const sources = import.meta.glob<string>(['../**/*.{ts,tsx}', '!../**/*.test.{ts,tsx}'], { query: '?raw', import: 'default', eager: true })
    expect(Object.keys(sources).length).toBeGreaterThan(50)
    const offenders = Object.entries(sources).filter(([, text]) => /rootMargin\s*:\s*['"`][^'"`]*%/.test(text)).map(([file]) => file)
    expect(offenders).toEqual([])
  })
})
