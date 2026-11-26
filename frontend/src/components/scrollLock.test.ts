import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { lockScroll } from './scrollLock.ts'

const root = document.documentElement

/**
 * A window `width` wide whose page shows a classic scrollbar `bar` pixels wide (0: an overlay
 * scrollbar, or none). It goes when the page cannot scroll, unless its gutter is kept and the
 * browser keeps it (`keepsGutter`).
 */
function viewport(width: number, bar: number, { keepsGutter = true }: { keepsGutter?: boolean } = {}) {
  vi.stubGlobal('innerWidth', width)
  const shown = () => document.body.style.overflow !== 'hidden' || (keepsGutter && root.style.scrollbarGutter === 'stable')
  Object.defineProperty(root, 'clientWidth', { configurable: true, get: () => width - (shown() ? bar : 0) })
}

/** The page scrolled to (x, y); `scrollTo` moves it there, as the browser does. */
function scrolledTo(x: number, y: number) {
  const position = { x, y }
  vi.stubGlobal('scrollX', position.x)
  vi.stubGlobal('scrollY', position.y)
  const scrollTo = vi.fn((options: ScrollToOptions) => {
    vi.stubGlobal('scrollX', options.left ?? 0)
    vi.stubGlobal('scrollY', options.top ?? 0)
  })
  vi.stubGlobal('scrollTo', scrollTo)
  return scrollTo
}

beforeEach(() => {
  viewport(1280, 0)
  scrolledTo(0, 0)
})

afterEach(() => {
  document.body.style.overflow = ''
  document.body.style.paddingRight = ''
  root.style.scrollbarGutter = ''
  root.style.removeProperty('overscroll-behavior')
  root.style.removeProperty('--scroll-lock-gutter')
  Reflect.deleteProperty(root, 'clientWidth')
  vi.unstubAllGlobals()
})

describe('scroll lock', () => {
  it('holds the page while any holder is open, and restores it exactly when the last lets go', () => {
    document.body.style.overflow = 'clip'
    const menu = lockScroll()
    expect(document.body.style.overflow).toBe('hidden')
    const dialog = lockScroll()
    menu()
    // The dialog still holds it.
    expect(document.body.style.overflow).toBe('hidden')
    dialog()
    expect(document.body.style.overflow).toBe('clip')
  })

  it('ignores a release called twice, so it never frees another holder’s lock', () => {
    const first = lockScroll()
    const second = lockScroll()
    first()
    first()
    expect(document.body.style.overflow).toBe('hidden')
    second()
    expect(document.body.style.overflow).toBe('')
  })

  it('keeps the room a classic scrollbar took, so nothing on the page moves sideways (Codex’s verification of #33)', () => {
    viewport(1280, 15)
    const release = lockScroll()
    // The scrollbar's gutter stays reserved while the page cannot scroll: the layout keeps its width.
    expect(root.style.scrollbarGutter).toBe('stable')
    expect(document.body.style.paddingRight).toBe('')
    release()
    expect(root.style.scrollbarGutter).toBe('')
  })

  it('pads the page by the scrollbar’s width where the browser does not keep the gutter, adding to its own padding', () => {
    viewport(1280, 17, { keepsGutter: false })
    document.body.style.paddingRight = '4px'
    const release = lockScroll()
    expect(root.style.scrollbarGutter).toBe('')
    expect(document.body.style.paddingRight).toMatch(/^calc\((?:4px \+ 17px|21px)\)$/)
    // What is fixed to the viewport (the header) is compensated by the same width (.scroll-lock-fixed).
    expect(root.style.getPropertyValue('--scroll-lock-gutter')).toBe('17px')
    release()
    expect(document.body.style.paddingRight).toBe('4px')
    expect(root.style.getPropertyValue('--scroll-lock-gutter')).toBe('')
  })

  it('pads the page when the browser keeps the gutter only a frame late, or never for this scrollbar (a styled one, in Chromium and Safari), measured on the next frame', async () => {
    let honoured = true
    vi.stubGlobal('innerWidth', 1280)
    Object.defineProperty(root, 'clientWidth', { configurable: true, get: () => 1280 - (document.body.style.overflow !== 'hidden' || honoured ? 15 : 0) })
    const release = lockScroll()
    // At first the width reads as kept; by the next frame the scrollbar has gone.
    expect(document.body.style.paddingRight).toBe('')
    honoured = false
    await new Promise((resolve) => requestAnimationFrame(resolve))
    expect(root.style.scrollbarGutter).toBe('')
    expect(document.body.style.paddingRight).toMatch(/^calc\((?:0px \+ 15px|15px)\)$/)
    release()
    expect(document.body.style.paddingRight).toBe('')
  })

  it('reserves nothing where the scrollbar takes no room (an overlay scrollbar, a phone)', () => {
    viewport(390, 0)
    const release = lockScroll()
    expect(root.style.scrollbarGutter).toBe('')
    expect(document.body.style.paddingRight).toBe('')
    release()
  })

  it('stops the page itself overscrolling (a phone’s rubber band, pull to refresh) while it is held', () => {
    const release = lockScroll()
    expect(root.style.getPropertyValue('overscroll-behavior')).toBe('none')
    release()
    expect(root.style.getPropertyValue('overscroll-behavior')).toBe('')
  })

  it('puts the page back exactly where it was, at once, when the lock moved it (a shorter page near its foot clamps the position)', () => {
    const scrollTo = scrolledTo(0, 2400)
    const release = lockScroll()
    // While held, the page grew shorter and the browser clamped the position.
    vi.stubGlobal('scrollY', 2310)
    release()
    // Instantly, never smoothly (the page scrolls smoothly otherwise).
    expect(scrollTo).toHaveBeenCalledExactlyOnceWith({ left: 0, top: 2400, behavior: 'instant' })
  })

  it('leaves the position alone when it did not move, and when the page changed meanwhile (a link in the menu)', () => {
    const scrollTo = scrolledTo(0, 600)
    lockScroll()()
    expect(scrollTo).not.toHaveBeenCalled()
    const release = lockScroll()
    window.history.pushState(null, '', '/elsewhere')
    vi.stubGlobal('scrollY', 0)
    release()
    // The new page starts where the router puts it, not where the last one was.
    expect(scrollTo).not.toHaveBeenCalled()
    window.history.pushState(null, '', '/')
  })

  it('never leaves what has focus off screen when it puts the page back: focus placed on something that moved while held is brought back into view (Codex’s review of #38)', () => {
    vi.stubGlobal('innerHeight', 800)
    scrolledTo(0, 2400)
    const target = document.createElement('button')
    document.body.append(target)
    // Where the button sits in the window: in view at the position focus scrolled to, above it once the page is put back.
    target.getBoundingClientRect = () => {
      const top = 300 - (window.scrollY - 900)
      return DOMRect.fromRect({ x: 0, y: top, width: 100, height: 40 })
    }
    const intoView = vi.fn()
    target.scrollIntoView = intoView
    const release = lockScroll()
    // Focus placed while held scrolled the page to the button.
    target.focus()
    vi.stubGlobal('scrollY', 900)
    release()
    expect(intoView).toHaveBeenCalledExactlyOnceWith({ block: 'nearest', inline: 'nearest', behavior: 'instant' })
    target.remove()
  })

  it('leaves focus where it is when it stays in view after the page is put back', () => {
    vi.stubGlobal('innerHeight', 800)
    scrolledTo(0, 2400)
    const target = document.createElement('button')
    document.body.append(target)
    target.getBoundingClientRect = () => DOMRect.fromRect({ x: 0, y: 200, width: 100, height: 40 })
    const intoView = vi.fn()
    target.scrollIntoView = intoView
    const release = lockScroll()
    target.focus()
    vi.stubGlobal('scrollY', 2310)
    release()
    expect(intoView).not.toHaveBeenCalled()
    target.remove()
  })
})
