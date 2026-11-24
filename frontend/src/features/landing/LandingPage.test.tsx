import { act, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { createFakeAuth } from '../../test/fakeAuth.ts'
import { SITE_URL } from '../../test/fixtures.ts'
import { renderApp } from '../../test/render.tsx'
import { faq, hero, tagline } from './content.ts'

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

  it('declares the site root as its canonical URL', async () => {
    renderApp('/', { auth: createFakeAuth() })
    await screen.findByRole('heading', { level: 1 })
    expect(document.head.querySelector('link[rel="canonical"]')).toHaveAttribute('href', `${SITE_URL}/`)
  })

  it('has the demo, benefits, how it works, FAQ and a final call to action', async () => {
    renderApp('/', { auth: createFakeAuth() })
    for (const name of [
      'Phishing or legitimate?',
      'Training that shows its work',
      'How it works',
      'One message in. Its red flags out.',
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

  it('reveals the tagline one word at a time as it scrolls up the screen', async () => {
    let top = window.innerHeight
    vi.spyOn(HTMLHeadingElement.prototype, 'getBoundingClientRect').mockImplementation(() => ({ top, height: 100 }) as DOMRect)
    renderApp('/', { auth: createFakeAuth() })
    const words = await screen.findAllByText((_, element) => element?.classList.contains('tagline-word') ?? false)
    expect(words.map((word) => word.textContent).join(' ')).toBe(tagline.join(' '))
    const lit = () => words.filter((word) => word.dataset['active'] === 'true').length

    act(() => {
      window.dispatchEvent(new Event('scroll'))
    })
    await waitFor(() => {
      expect(lit()).toBe(0)
    })

    top = window.innerHeight * 0.6
    act(() => {
      window.dispatchEvent(new Event('scroll'))
    })
    await waitFor(() => {
      expect(lit()).toBeGreaterThan(0)
    })
    expect(lit()).toBeLessThan(words.length)
    // Reading order: the lit words are always the first ones.
    expect(words.slice(0, lit()).every((word) => word.dataset['active'] === 'true')).toBe(true)

    top = -1000
    act(() => {
      window.dispatchEvent(new Event('scroll'))
    })
    await waitFor(() => {
      expect(lit()).toBe(words.length)
    })
  })

  // The hero example names a real company on purpose (heroSample.test.tsx); what is
  // ruled out here is invented proof and leftover third party media.
  it('makes no invented claims and embeds no third party media', async () => {
    renderApp('/', { auth: createFakeAuth() })
    await screen.findByRole('heading', { level: 1 })
    const text = document.body.textContent
    expect(text).not.toMatch(/\d+\s*%|\d+\+|testimonial|upgrade|sagemaker|stable diffusion/i)
    expect(document.querySelector('img[src*="facebook"]')).toBeNull()
    expect(document.querySelector('video')).toBeNull()
  })
})
