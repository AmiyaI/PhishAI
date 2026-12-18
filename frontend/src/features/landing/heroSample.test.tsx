import { appliedStyle } from '../../test/appliedStyle.ts'
import { screen, within } from '@testing-library/react'
import { beforeAll, describe, expect, it } from 'vitest'
import organizationsFixture from '../../../../backend/tests/fixtures/organizations.json'
import { createFakeAuth } from '../../test/fakeAuth.ts'
import { renderApp } from '../../test/render.tsx'
import { LANDING_CHUNKS_TIMEOUT, loadLandingChunks } from '../../test/landing.ts'
import { heroBrand, heroFlags, heroScenario, heroSummary } from './heroSample.ts'

// Free mailbox providers: a sender there says nothing about the brand, so the
// example would teach the wrong lesson. Outlook and Hotmail are Microsoft's own.
const FREE_MAIL = ['gmail.com', 'googlemail.com', 'outlook.com', 'hotmail.com', 'live.com', 'yahoo.com', 'icloud.com', 'aol.com', 'proton.me']
const RESERVED = /(^|\.)(example\.(com|net|org)|example|test|invalid|localhost)$/

const content = heroScenario.content
const hosts = [content.fromAddress.split('@')[1] ?? '', new URL(content.linkUrl ?? '').hostname]

/** Levenshtein distance, to tell a lookalike built from words from a one character typo. */
function distance(a: string, b: string): number {
  let previous = Array.from({ length: b.length + 1 }, (_, index) => index)
  for (const [i, charA] of Array.from(a).entries()) {
    const current = [i + 1]
    for (const [j, charB] of Array.from(b).entries()) {
      current.push(Math.min((previous[j + 1] ?? 0) + 1, (current[j] ?? 0) + 1, (previous[j] ?? 0) + (charA === charB ? 0 : 1)))
    }
    previous = current
  }
  return previous[b.length] ?? 0
}

beforeAll(loadLandingChunks, LANDING_CHUNKS_TIMEOUT)

describe('hero example', () => {
  it('impersonates a real company by name', () => {
    expect(content.fromName).toContain(heroBrand.name)
    expect(content.subject).toContain(heroBrand.name)
  })

  it('carries the company exactly as the API describes it, so it is branded like every scenario', () => {
    expect(organizationsFixture.organizations).toContainEqual(heroScenario.organization)
    expect(heroScenario.organization.name).toBe(heroBrand.name)
    // Simple Icons has no Microsoft logo: the example shows the wordmark, never a redrawn logo.
    expect(heroScenario.organization.logo).toBeNull()
  })

  it.each(hosts)('uses %s, a brand plus words lookalike on a public domain', (host) => {
    const realLabel = heroBrand.domain.split('.')[0] ?? ''
    expect(host === heroBrand.domain || host.endsWith(`.${heroBrand.domain}`), 'not the real domain').toBe(false)
    expect(host, 'a realistic domain, not a reserved example name').not.toMatch(RESERVED)
    expect(FREE_MAIL, 'not a free mailbox').not.toContain(host)
    const [label = ''] = host.split('.')
    const words = label.split('-')
    expect(words, 'the brand as a whole word').toContain(realLabel)
    expect(words.length, 'plus other words').toBeGreaterThan(1)
    expect(distance(host, heroBrand.domain), 'not a one character typo of the real domain').toBeGreaterThan(1)
  })

  it('quotes every red flag exactly from the email', () => {
    const text = Object.values(content).join('\n')
    for (const flag of heroFlags) expect(text).toContain(flag.evidence)
    // The lookalike domain flag points at the link, the sender flag at the sender.
    expect(content.fromAddress).toContain(heroFlags.find((flag) => flag.category === 'sender_mismatch')?.evidence)
    expect(content.linkUrl).toContain(heroFlags.find((flag) => flag.category === 'lookalike_domain')?.evidence)
  })

  it('names the real domain in its explanation', () => {
    expect(heroSummary).toContain(heroBrand.domain)
  })

  it('marks each red flag in the rendered email and never links the lookalike', async () => {
    renderApp('/', { auth: createFakeAuth() })
    const email = await screen.findByRole('article', { name: `Email: ${content.subject}` })
    const figure = email.closest('figure')
    if (!(figure instanceof HTMLElement)) throw new Error('The hero email is not in its figure.')

    // In reading order the sender, the deadline and the link: flags 1, 2 and 3, each marked once.
    const marks = [...email.querySelectorAll('mark')]
    expect(marks.map((mark) => [mark.textContent, mark.dataset['flag']])).toEqual(
      heroFlags.map((flag, index) => [flag.evidence, String(index + 1)]),
    )
    expect(within(figure).getByRole('heading', { name: `${String(heroFlags.length)} red flags found` })).toBeInTheDocument()
    expect(within(figure).getByText(heroSummary)).toBeInTheDocument()
    // Branded like Microsoft's own mail inside the message, with its name as the wordmark,
    // and its blue button.
    const message = email.querySelector('[data-sim="email"]')
    if (!(message instanceof HTMLElement)) throw new Error('The hero email has no simulated message.')
    expect(within(message).getByText('Microsoft', { selector: '[data-wordmark]' })).toBeInTheDocument()
    // The message's button colour is a class (styleClass.ts), not a style attribute the policy would block.
    expect([...message.classList].some((name) => name.startsWith('s-'))).toBe(true)
    expect(message.getAttribute('style')).toBeNull()
    // And it reached the element: the computed style, through the rule the class names in an installed stylesheet.
    expect(appliedStyle(message).getPropertyValue('--button-fill')).toBe('#0067B8')
    expect(email.querySelector('svg[data-logo]')).toBeNull()
    // The sender picture is the neutral initial of an unverified sender, never the brand:
    // a mail app would not show Microsoft's logo beside a lookalike address.
    const avatar = email.querySelector('header [data-sender-avatar]')
    expect(avatar).toHaveTextContent(/^M$/)
    expect(avatar).toHaveClass('bg-surface-3')
    // Scenario links are text: nothing in the example can be opened.
    expect(within(figure).queryAllByRole('link')).toEqual([])
    expect(figure.querySelector('a[href]')).toBeNull()
  })
})
