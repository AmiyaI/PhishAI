import { beforeEach, describe, expect, it } from 'vitest'
import { PRERENDERED_HEAD, canHydratePrerendered, removePrerenderedHead } from './startup.ts'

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
