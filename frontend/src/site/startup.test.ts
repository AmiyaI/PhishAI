import { beforeEach, describe, expect, it, vi } from 'vitest'
import { PRERENDERED_HEAD, canHydratePrerendered, documentIsAtFragment, keepScrollPosition, removePrerenderedHead } from './startup.ts'

function container(prerendered?: string): HTMLElement {
  const element = document.createElement('div')
  if (prerendered !== undefined) element.dataset['prerendered'] = prerendered
  return element
}

describe('canHydratePrerendered', () => {
  it('hydrates a pristine visit to the page the build wrote', () => {
    expect(canHydratePrerendered(container('/privacy'), '/privacy', null)).toBe(true)
    expect(canHydratePrerendered(container('/'), '/', { idx: 0, key: 'default' })).toBe(true)
  })

  it('has one spelling per page: a trailing slash or another case is another address, never hydrated', () => {
    expect(canHydratePrerendered(container('/privacy'), '/privacy/', null)).toBe(false)
    expect(canHydratePrerendered(container('/privacy'), '/PRIVACY', null)).toBe(false)
  })

  it('renders from scratch where the page was written for another address, or none was written', () => {
    expect(canHydratePrerendered(container('/'), '/privacy', null)).toBe(false)
    expect(canHydratePrerendered(container(), '/privacy', null)).toBe(false)
  })

  it('renders from scratch where the browser kept route state a redirect left (the build cannot know it)', () => {
    expect(canHydratePrerendered(container('/sign-in'), '/sign-in', { usr: { expired: true, from: '/app/progress' }, key: 'k', idx: 1 })).toBe(false)
    expect(canHydratePrerendered(container('/sign-in'), '/sign-in', { usr: null, key: 'k', idx: 1 })).toBe(true)
  })
})

describe('removePrerenderedHead', () => {
  beforeEach(() => {
    document.head.innerHTML = ''
  })

  it('removes every tag the build writes for a page, and no other', () => {
    document.head.innerHTML = [
      '<meta charset="UTF-8" />',
      '<title>Old</title>',
      '<meta name="description" content="d" />',
      '<meta name="robots" content="noindex, nofollow" />',
      '<meta property="og:title" content="t" />',
      '<meta name="twitter:card" content="summary_large_image" />',
      '<link rel="canonical" href="https://phishai.test/" />',
      '<meta name="theme-color" content="#000000" />',
      '<link rel="icon" href="/brand/favicon-32.png" />',
    ].join('')
    removePrerenderedHead(document)
    expect(document.head.querySelectorAll(PRERENDERED_HEAD)).toHaveLength(0)
    expect(document.head.querySelector('meta[charset]')).not.toBeNull()
    expect(document.head.querySelector('meta[name="theme-color"]')).not.toBeNull()
    expect(document.head.querySelector('link[rel="icon"]')).not.toBeNull()
  })
})

describe('keepScrollPosition', () => {
  beforeEach(() => {
    window.sessionStorage.clear()
  })

  it("gives the router's scroll restoration the document's position for the location, keeping the others", () => {
    window.sessionStorage.setItem('react-router-scroll-positions', JSON.stringify({ other: 40 }))
    keepScrollPosition('default', 1234)
    expect(JSON.parse(window.sessionStorage.getItem('react-router-scroll-positions') ?? '{}')).toEqual({ other: 40, default: 1234 })
  })

  it('does nothing, and does not throw, with storage blocked', () => {
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new DOMException('Blocked', 'SecurityError')
    })
    expect(() => {
      keepScrollPosition('default', 10)
    }).not.toThrow()
  })
})

describe('documentIsAtFragment', () => {
  // A fragment 6000 px down with the anchors' 96 px scroll margin: the browser puts the element's top at 96 px from the viewport's top.
  const margin = 96
  const target = 6000
  const at = (scrollY: number) => documentIsAtFragment({ scrollY, elementTop: target - scrollY + margin, margin })

  it('is true where the browser put the document, within a few pixels of anchoring drift', () => {
    expect(at(6000)).toBe(true)
    expect(at(6000 + 23)).toBe(true)
    expect(at(6000 - 23)).toBe(true)
  })

  it('is true for a document not yet scrolled (exactly the top, give or take a pixel or two)', () => {
    expect(at(0)).toBe(true)
    expect(at(1)).toBe(true)
    expect(at(2)).toBe(true)
  })

  it("is false for every other position: the visitor's own, kept", () => {
    for (const scrollY of [3, 100, 151, 650, target - 100, target - 25, target + 25, target + 100]) expect(at(scrollY), String(scrollY)).toBe(false)
  })

  it('has no fragment element to be at', () => {
    expect(documentIsAtFragment({ scrollY: 500, elementTop: null, margin: 0 })).toBe(false)
    expect(documentIsAtFragment({ scrollY: 0, elementTop: null, margin: 0 })).toBe(false)
  })
})
