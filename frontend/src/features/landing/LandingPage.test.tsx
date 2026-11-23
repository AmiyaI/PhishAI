import { act, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { createFakeAuth } from '../../test/fakeAuth.ts'
import { renderApp } from '../../test/render.tsx'
import { faq, hero, tagline } from './content.ts'

type ObserverRecord = { callback: IntersectionObserverCallback; targets: Element[] }

/** A controllable IntersectionObserver, so tests can move elements across the trigger line. */
function mockIntersectionObserver() {
  const observers: ObserverRecord[] = []
  class FakeObserver {
    private readonly record: ObserverRecord
    constructor(callback: IntersectionObserverCallback) {
      this.record = { callback, targets: [] }
      observers.push(this.record)
    }
    observe(target: Element) {
      this.record.targets.push(target)
    }
    unobserve(target: Element) {
      this.record.targets = this.record.targets.filter((item) => item !== target)
    }
    disconnect() {
      this.record.targets = []
    }
  }
  vi.stubGlobal('IntersectionObserver', FakeObserver)
  return {
    intersect(match: (target: Element) => boolean) {
      for (const record of observers) {
        const entries = record.targets
          .filter(match)
          .map((target) => ({ target, isIntersecting: true }) as unknown as IntersectionObserverEntry)
        if (entries.length > 0) record.callback(entries, record as unknown as IntersectionObserver)
      }
    },
  }
}

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('landing page', () => {
  it('leads with one headline and one primary action', async () => {
    renderApp('/', { auth: createFakeAuth() })
    const heading = await screen.findByRole('heading', { level: 1 })
    expect(heading).toHaveTextContent(hero.headingLines.join(' '))
    const main = screen.getByRole('main')
    const primary = within(main).getAllByRole('link', { name: hero.cta })
    expect(primary[0]).toHaveAttribute('href', '/#demo')
    expect(screen.getByText(hero.reassurance)).toBeInTheDocument()
  })

  it('has the demo, benefits, how it works, FAQ and a final call to action', async () => {
    renderApp('/', { auth: createFakeAuth() })
    for (const name of [
      'Phishing or legitimate? Make the call.',
      'Training that shows its work',
      'How it works',
      'Questions, answered',
      'Ready to test your instincts?',
    ]) {
      expect(await screen.findByRole('heading', { level: 2, name })).toBeInTheDocument()
    }
  })

  it('answers each FAQ in a disclosure', async () => {
    renderApp('/', { auth: createFakeAuth() })
    const first = faq.items[0]
    const summary = await screen.findByText(first.question)
    const details = summary.closest('details')
    expect(details).not.toHaveAttribute('open')
    await userEvent.click(summary)
    expect(details).toHaveAttribute('open')
    expect(within(details as HTMLElement).getByText(first.answer)).toBeVisible()
  })

  it('reveals the tagline one word at a time as words cross the trigger line', async () => {
    const observer = mockIntersectionObserver()
    renderApp('/', { auth: createFakeAuth() })
    const words = await screen.findAllByText((_, element) => element?.classList.contains('tagline-word') ?? false)
    expect(words.map((word) => word.textContent).join(' ')).toBe(tagline.join(' '))
    expect(words.every((word) => word.dataset['active'] === 'false')).toBe(true)

    act(() => {
      observer.intersect((target) => target === words[0])
    })
    expect(words[0]?.dataset['active']).toBe('true')
    expect(words[1]?.dataset['active']).toBe('false')
  })

  it('shows the tagline in full where IntersectionObserver is unavailable', async () => {
    vi.stubGlobal('IntersectionObserver', undefined)
    renderApp('/', { auth: createFakeAuth() })
    const words = await screen.findAllByText((_, element) => element?.classList.contains('tagline-word') ?? false)
    expect(words.every((word) => word.dataset['active'] === 'true')).toBe(true)
  })

  it('makes no invented claims and no third party brand mentions', async () => {
    renderApp('/', { auth: createFakeAuth() })
    await screen.findByRole('heading', { level: 1 })
    const text = document.body.textContent
    expect(text).not.toMatch(/\d+\s*%|\d+\+|testimonial|upgrade|sagemaker|stable diffusion/i)
    expect(document.querySelector('img[src*="facebook"]')).toBeNull()
    expect(document.querySelector('video')).toBeNull()
  })
})
