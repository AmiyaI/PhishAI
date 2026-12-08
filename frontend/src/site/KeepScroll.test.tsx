import { render } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { KeepScroll } from './KeepScroll.tsx'
import { chooseAnchor, headingsOf, layoutTop } from './scrollAnchor.ts'
import { forgetInputBeforeApp, scrolledBeforeApp } from './visitorInput.ts'

afterEach(() => {
  vi.restoreAllMocks()
  document.body.innerHTML = ''
})

describe('chooseAnchor', () => {
  const headings = [
    { key: 'H1:A#0', top: -900 },
    { key: 'H2:B#0', top: -200 },
    { key: 'H2:C#0', top: 150 },
    { key: 'H2:D#0', top: 700 },
  ]

  it('is the last heading at or above the line the visitor reads along', () => {
    expect(chooseAnchor(headings, 300)?.key).toBe('H2:C#0')
    expect(chooseAnchor(headings, 150)?.key).toBe('H2:C#0')
    expect(chooseAnchor(headings, 149)?.key).toBe('H2:B#0')
    expect(chooseAnchor(headings, 5000)?.key).toBe('H2:D#0')
  })

  it('is none above the first heading', () => {
    expect(chooseAnchor(headings, -1000)).toBeNull()
    expect(chooseAnchor([], 300)).toBeNull()
  })
})

describe('headingsOf', () => {
  it('keys a heading by tag, text and which of that text it is, and skips what takes no room', () => {
    document.body.innerHTML = '<main><h1>Title</h1><h2>Same</h2><h2>Same</h2><h2>Hidden</h2><p>text</p></main><h2>Outside</h2>'
    const box = (width: number) => () => ({ width, height: width, top: 0 }) as DOMRect
    vi.spyOn(Element.prototype, 'getBoundingClientRect').mockImplementation(function (this: Element) {
      return box(this.textContent === 'Hidden' ? 0 : 10)()
    })
    expect(headingsOf(document).map((heading) => heading.key)).toEqual(['H1:Title#0', 'H2:Same#0', 'H2:Same#1'])
  })
})

describe('KeepScroll', () => {
  it('puts the heading the visitor was under at the same distance from the top, in the live page', () => {
    document.body.innerHTML = '<main><h1>Top</h1><h2>First</h2><h2>Second</h2></main>'
    vi.spyOn(window, 'scrollX', 'get').mockReturnValue(0)
    vi.spyOn(window, 'scrollY', 'get').mockReturnValue(4000)
    vi.spyOn(window, 'innerHeight', 'get').mockReturnValue(900)
    // Static page: scrolled 4000, "Second" 100 px from the top. Live page: "Second" is 2200 px further down the document.
    let live = false
    vi.spyOn(Element.prototype, 'getBoundingClientRect').mockImplementation(function (this: Element) {
      const top = this.textContent === 'Second' ? (live ? 2300 : 100) : this.textContent === 'First' ? -900 : -4000
      return { width: 10, height: 10, top } as DOMRect
    })
    const scrollTo = vi.spyOn(window, 'scrollTo').mockImplementation(() => undefined)
    // The first tree reads the static page while it renders; the live page exists by the time the layout effect writes.
    function GoLive() {
      live = true
      return null
    }
    render(
      <>
        <KeepScroll />
        <GoLive />
      </>,
    )
    expect(scrollTo).toHaveBeenCalledTimes(1)
    // "Second" is at 2300 + 4000 in the document now; at 100 from the top the document is scrolled to 6200.
    expect(scrollTo).toHaveBeenCalledWith({ left: 0, top: 6200, behavior: 'instant' })
  })

  it('writes the number for a visitor at the very top, and when the heading is not in the live page', () => {
    vi.spyOn(window, 'scrollX', 'get').mockReturnValue(0)
    vi.spyOn(window, 'scrollY', 'get').mockReturnValue(0)
    const scrollTo = vi.spyOn(window, 'scrollTo').mockImplementation(() => undefined)
    document.body.innerHTML = '<main><h2>First</h2></main>'
    render(<KeepScroll />)
    expect(scrollTo).toHaveBeenCalledWith({ left: 0, top: 0, behavior: 'instant' })
  })
})

describe('layoutTop', () => {
  it('is where a heading in a pinned (sticky) block rests in the flow, not where the block is stuck, and leaves the block as it was', () => {
    document.body.innerHTML = '<main><div id="pin" style="position: sticky; top: 96px"><h2>Pinned</h2></div></main>'
    const pin = document.getElementById('pin')
    const heading = document.querySelector('h2')
    if (!pin || !heading) throw new Error('the page is missing its block or heading')
    // Stuck, the block is at 96 px whatever the scroll; in the flow it is 1,000 px above the screen.
    vi.spyOn(Element.prototype, 'getBoundingClientRect').mockImplementation(function (this: Element) {
      return { width: 10, height: 10, top: pin.style.position === 'static' ? -1000 : 96 } as DOMRect
    })
    expect(layoutTop(heading)).toBe(-1000)
    expect(pin.style.position).toBe('sticky')
  })

  it('is the plain position for a heading with no sticky ancestor', () => {
    document.body.innerHTML = '<main><h2>Plain</h2></main>'
    vi.spyOn(Element.prototype, 'getBoundingClientRect').mockImplementation(() => ({ width: 10, height: 10, top: 42 }) as DOMRect)
    expect(layoutTop(document.body.getElementsByTagName('h2')[0] ?? document.body)).toBe(42)
  })
})

describe('visitor input before the app', () => {
  it('is noted by the first script as an attribute, and forgotten after the first commit', () => {
    const root = document.createElement('html')
    expect(scrolledBeforeApp(root)).toBe(false)
    root.setAttribute('data-visitor-input', '')
    expect(scrolledBeforeApp(root)).toBe(true)
    forgetInputBeforeApp(root)
    expect(scrolledBeforeApp(root)).toBe(false)
  })
})
