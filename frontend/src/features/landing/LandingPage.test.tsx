import { act, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { createFakeAuth } from '../../test/fakeAuth.ts'
import { SITE_URL } from '../../test/fixtures.ts'
import { renderApp } from '../../test/render.tsx'
import { waitlistEntry } from '../waitlist/content.ts'
import { faq, hero, tagline } from './content.ts'
import { allStats, sourceLabel, stakes } from './stakes.ts'

/** The landing page and its sections after the hero are chunks of their own, loaded on demand. */
const LOADED = { timeout: 5000 }

describe('landing page', () => {
  it('leads with one headline and one primary action', async () => {
    renderApp('/', { auth: createFakeAuth() })
    const heading = await screen.findByRole('heading', { level: 1 }, LOADED)
    expect(heading).toHaveTextContent(hero.headingLines.join(' '))
    const main = screen.getByRole('main')
    const primary = within(main).getAllByRole('link', { name: hero.cta })
    expect(primary[0]).toHaveAttribute('href', '/#demo')
    expect(screen.getByText(hero.reassurance)).toBeInTheDocument()
  })

  it('declares the site root as its canonical URL', async () => {
    renderApp('/', { auth: createFakeAuth() })
    await screen.findByRole('heading', { level: 1 }, LOADED)
    expect(document.head.querySelector('link[rel="canonical"]')).toHaveAttribute('href', `${SITE_URL}/`)
  })

  it('has why this matters, the demo, benefits, how it works, FAQ and a final call to action', async () => {
    renderApp('/', { auth: createFakeAuth() })
    for (const name of [
      stakes.heading,
      'Phishing or legitimate?',
      'Training that shows its work',
      'How it works',
      'One message in. Its red flags out.',
      'Questions, answered',
      'Ready to test your instincts?',
    ]) {
      expect(await screen.findByRole('heading', { level: 2, name }, LOADED)).toBeInTheDocument()
    }
  })

  it('answers each FAQ in a disclosure', async () => {
    renderApp('/', { auth: createFakeAuth() })
    const first = faq.items[0]
    const summary = await screen.findByText(first.question, {}, LOADED)
    const details = summary.closest('details')
    expect(details).not.toHaveAttribute('open')
    await userEvent.click(summary)
    expect(details).toHaveAttribute('open')
    expect(within(details as HTMLElement).getByText(first.answer)).toBeVisible()
  })

  it('says accounts are not open yet and links the waitlist in waitlist mode', async () => {
    renderApp('/', { auth: createFakeAuth(), signupMode: 'waitlist' })
    const cta = await screen.findByRole('heading', { level: 2, name: 'Ready to test your instincts?' }, LOADED)
    const section = cta.closest('section')
    if (!section) throw new Error('The final call to action is not in a section.')
    expect(within(section).getByRole('link', { name: 'Join the waitlist' })).toHaveAttribute('href', '/waitlist')
    expect(within(section).getByRole('link', { name: /Try the demo/ })).toHaveAttribute('href', '/#demo')
    const free = waitlistEntry.faqAnswers['Is PhishAI free?']
    expect(free).toBeDefined()
    expect(screen.getByText(free ?? '')).toBeInTheDocument()
    expect(screen.queryByText(/creating an account costs nothing/)).toBeNull()
  })

  it('keeps the open mode copy and has no waitlist link in open mode', async () => {
    renderApp('/', { auth: createFakeAuth(), signupMode: 'open' })
    await screen.findByRole('heading', { level: 2, name: 'Ready to test your instincts?' }, LOADED)
    expect(screen.queryByRole('link', { name: 'Join the waitlist' })).toBeNull()
    expect(screen.getByText(/creating an account costs nothing/)).toBeInTheDocument()
  })

  it('names every FAQ answer the waitlist replaces by a question the page asks', () => {
    const questions = new Set<string>(faq.items.map((item) => item.question))
    for (const question of Object.keys(waitlistEntry.faqAnswers)) expect(questions).toContain(question)
  })

  it('reveals the tagline one word at a time as it scrolls up the screen', async () => {
    let top = window.innerHeight
    vi.spyOn(HTMLHeadingElement.prototype, 'getBoundingClientRect').mockImplementation(() => ({ top, height: 100 }) as DOMRect)
    renderApp('/', { auth: createFakeAuth() })
    const words = await screen.findAllByText((_, element) => element?.classList.contains('tagline-word') ?? false, {}, LOADED)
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
  // ruled out here is invented proof and leftover third party media. The only
  // figures on the page are the sourced ones in why this matters (stakes.ts).
  it('makes no invented claims and embeds no third party media', async () => {
    renderApp('/', { auth: createFakeAuth() })
    await screen.findByRole('heading', { level: 2, name: stakes.heading }, LOADED)
    const outside = document.body.cloneNode(true) as HTMLElement
    outside.querySelector('#why-it-matters')?.remove()
    expect(outside.textContent).not.toMatch(/\d+\s*%|\d+\+|testimonial|upgrade|sagemaker|stable diffusion/i)
    expect(document.querySelector('img[src*="facebook"]')).toBeNull()
    expect(document.querySelector('video')).toBeNull()
  })

  it('shows every figure beside a link to its source, opening safely in a new tab', async () => {
    renderApp('/', { auth: createFakeAuth() })
    const section = (await screen.findByRole('heading', { level: 2, name: stakes.heading }, LOADED)).closest('section')
    if (!section) throw new Error('why this matters has no section')
    for (const stat of allStats) {
      const figure = within(section).getByText(stat.figure, { selector: '.stakes-figure' })
      const item = figure.closest('li') as HTMLElement
      expect(within(item).getByText(stat.label)).toBeInTheDocument()
      for (const source of stat.sources) {
        const link = within(item).getByRole('link', { name: `${sourceLabel(source)}, opens in a new tab` })
        expect(link).toHaveAttribute('href', source.url)
        expect(link).toHaveAttribute('target', '_blank')
        expect(link).toHaveAttribute('rel', 'noopener noreferrer')
      }
    }
    expect(within(section).getByRole('link', { name: stakes.bridge.cta })).toHaveAttribute('href', '/#demo')
  })
})
