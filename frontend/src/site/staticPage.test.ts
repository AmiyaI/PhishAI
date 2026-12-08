import { beforeEach, describe, expect, it } from 'vitest'
import { PRERENDERED_HEAD, removePrerenderedHead } from './staticPage.ts'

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
