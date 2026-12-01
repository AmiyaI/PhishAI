import { render } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { KeepScroll } from './KeepScroll.tsx'
import { chooseAnchor, headingsOf } from './scrollAnchor.ts'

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
