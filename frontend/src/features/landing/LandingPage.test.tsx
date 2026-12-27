import { act, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeAll, describe, expect, it, vi } from 'vitest'
import { createFakeAuth } from '../../test/fakeAuth.ts'
import { SITE_URL } from '../../test/fixtures.ts'
import { renderApp } from '../../test/render.tsx'
import { LANDING_CHUNKS_TIMEOUT, loadLandingChunks } from '../../test/landing.ts'
import { waitlistEntry } from '../waitlist/content.ts'
import { checkNow, faq, hero, tagline } from './content.ts'
import { allStats, sourceLabel, sourceTag, stakes } from './stakes.ts'

beforeAll(loadLandingChunks, LANDING_CHUNKS_TIMEOUT)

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

  it('has a way on for somebody with a strange message right after the first screen', async () => {
    renderApp('/', { auth: createFakeAuth() })
    const now = within(await screen.findByRole('region', { name: checkNow.question }))
    expect(now.getByRole('link', { name: checkNow.action })).toHaveAttribute('href', '/check')
    expect(now.getByRole('link', { name: checkNow.clicked })).toHaveAttribute('href', '/guides/clicked-a-phishing-link')
    const stage = document.querySelector('.hero-stage')
    expect(stage?.nextElementSibling).toBe(screen.getByRole('region', { name: checkNow.question }))
  })

  it('leads from the card about checking a message to the checker while accounts are closed, and only then', async () => {
    for (const [options, link] of [
      [{ auth: createFakeAuth(), signupMode: 'waitlist' }, true],
      [{ auth: null }, true],
      [{ auth: createFakeAuth() }, false],
    ] as const) {
      const { unmount } = renderApp('/', options)
      const card = (await screen.findByRole('heading', { name: 'Check a message yourself' })).closest('li')
      expect(within(card ?? document.body).queryAllByRole('link', { name: checkNow.card })).toHaveLength(link ? 1 : 0)
      unmount()
    }
  })

  it('declares the site root as its canonical URL', async () => {
    renderApp('/', { auth: createFakeAuth() })
    await screen.findByRole('heading', { level: 1 })
    expect(document.head.querySelector('link[rel="canonical"]')).toHaveAttribute('href', `${SITE_URL}/`)
  })

  it('has why this matters, the demo, key features, how it works, FAQ and a final call to action', async () => {
    renderApp('/', { auth: createFakeAuth() })
    for (const name of [
      stakes.heading,
      'Phishing or legitimate?',
      'Key features',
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
    const summary = await screen.findByText(first.question, {})
    const details = summary.closest('details')
    expect(details).not.toHaveAttribute('open')
    await userEvent.click(summary)
    expect(details).toHaveAttribute('open')
    expect(within(details as HTMLElement).getByText(first.answer)).toBeVisible()
  })

  it('says accounts are not open yet and links the waitlist in waitlist mode', async () => {
    renderApp('/', { auth: createFakeAuth(), signupMode: 'waitlist' })
    const cta = await screen.findByRole('heading', { level: 2, name: 'Ready to test your instincts?' })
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
    await screen.findByRole('heading', { level: 2, name: 'Ready to test your instincts?' })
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
    const words = await screen.findAllByText((_, element) => element?.classList.contains('tagline-word') ?? false, {})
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
    await screen.findByRole('heading', { level: 2, name: stakes.heading })
    const outside = document.body.cloneNode(true) as HTMLElement
    outside.querySelector('#why-it-matters')?.remove()
    // The key features figures are derived from their sources and held by scripts/key-features.test.ts.
    for (const figure of outside.querySelectorAll('.key-stat-value')) figure.remove()
    expect(outside.textContent).not.toMatch(/\d+\s*%|\d+\+|testimonial|upgrade|sagemaker|stable diffusion/i)
    expect(document.querySelector('img[src*="facebook"]')).toBeNull()
    expect(document.querySelector('video')).toBeNull()
  })

  it('shows every figure beside a link to its source, opening safely in a new tab', async () => {
    renderApp('/', { auth: createFakeAuth() })
    const section = (await screen.findByRole('heading', { level: 2, name: stakes.heading })).closest('section')
    if (!section) throw new Error('why this matters has no section')
    for (const stat of allStats) {
      // A screen reader reads the figure whole, never a count on its way up.
      const figure = within(section).getByText(stat.figure, { selector: '.stakes-figure > .sr-only' })
      const item = figure.closest('li') as HTMLElement
      expect(within(item).getByText(stat.label)).toBeInTheDocument()
      for (const source of stat.sources) {
        // The compact tag is what shows; the link's name starts with it and goes on to the source's full name.
        const full = source.name === source.short ? '' : `: ${source.name}`
        const link = within(item).getByRole('link', { name: `${sourceTag(source)}${full}, opens in a new tab` })
        expect(link).toHaveAttribute('href', source.url)
        expect(link).toHaveAttribute('target', '_blank')
        expect(link).toHaveAttribute('rel', 'noopener noreferrer')
      }
    }
    expect(within(section).getByRole('link', { name: stakes.bridge.cta })).toHaveAttribute('href', '/#demo')
  })

  it('tells each case in one line until the reader opens it, then its full account and sources in place', async () => {
    const user = userEvent.setup()
    renderApp('/', { auth: createFakeAuth() })
    const heading = await screen.findByRole('heading', { level: 3, name: stakes.stories.heading })
    const stories = heading.closest('section')
    if (!stories) throw new Error('the cases have no section')
    for (const story of stakes.stories.items) {
      const card = within(stories).getByRole('heading', { level: 4, name: story.title }).closest('li')
      if (!card) throw new Error(`${story.id} has no card`)
      expect(within(card).getByText(story.place)).toBeVisible()
      expect(within(card).getByText(story.summary)).toBeVisible()
      const toggle = within(card).getByRole('button', { name: 'Read the story' })
      expect(toggle).toHaveAttribute('aria-expanded', 'false')
      const panel = document.getElementById(toggle.getAttribute('aria-controls') ?? '')
      if (!panel) throw new Error(`${story.id} has no panel`)
      expect(panel).not.toBeVisible()
      await user.click(toggle)
      expect(toggle).toHaveAttribute('aria-expanded', 'true')
      expect(toggle).toHaveAccessibleName('Close the story')
      expect(panel).toBeVisible()
      expect(within(panel).getByText(story.body)).toBeVisible()
      if (story.lesson) expect(within(panel).getByText(story.lesson)).toBeVisible()
      for (const source of story.sources) {
        const link = within(panel).getByRole('link', { name: `${sourceLabel(source)}, opens in a new tab` })
        expect(link).toHaveAttribute('href', source.url)
        expect(link).toHaveAttribute('rel', 'noopener noreferrer')
      }
      await user.click(toggle)
      expect(toggle).toHaveAttribute('aria-expanded', 'false')
      expect(panel).not.toBeVisible()
    }
  })
})
