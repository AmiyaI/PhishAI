// Holds every guide to what it promises: its messages are the ones the demo serves, its marks are
// in the message, its addresses belong to who it says, its links lead somewhere and its words
// follow the copy rules.
import { screen, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import organizations from '../../../../backend/tests/fixtures/organizations.json'
import linkChecks from '../../../../backend/tests/fixtures/link_checks.json'
import servedPool from '../../../../backend/src/phishai/data/demo_scenarios.json'
import { splitByEvidence } from '../../scenario/highlight.ts'
import { flagsInReadingOrder } from '../../scenario/readingOrder.ts'
import { PUBLIC_PAGES } from '../../site/seo/pages.ts'
import { renderApp } from '../../test/render.tsx'
import { check } from '../check/check.ts'
import { companyOf } from '../check/imitation.ts'
import { registrableDomain } from '../check/suffixes.ts'
import pool from './data/scenarios.json'
import { poolExample } from './examples.ts'
import { sourceIds, type Block, type Fact, type Guide, type Text } from './guide.ts'
import { GUIDES, guideEntry, guidePath } from './list.ts'
import { GUIDE_MODULES } from './modules.ts'
import { SOURCES } from './sources.ts'
import { AFTER_A_CLICK, OPENING, SPECIMENS } from './specimens.ts'

const guides: Guide[] = await Promise.all(GUIDES.map(async ({ slug }) => (await GUIDE_MODULES[slug]()).guide))
const blocksOf = (guide: Guide): Block[] => guide.sections.flatMap((section) => [...section.blocks])
const factsOf = (block: Block): readonly Fact[] => (block.kind === 'text' ? [block] : block.kind === 'list' || block.kind === 'steps' ? block.items : [])
const allFacts = guides.flatMap((guide) => blocksOf(guide).flatMap(factsOf))
const plain = (text: Text): string => (typeof text === 'string' ? text : text.map((part) => (typeof part === 'string' ? part : part.text)).join(''))
const linksIn = (text: Text): string[] => (typeof text === 'string' ? [] : text.flatMap((part) => (typeof part === 'string' ? [] : [part.to])))

describe('the messages in the guides', () => {
  it('are the ones the demo serves, word for word, with the company as the API describes it', () => {
    const served = new Map(servedPool.map((scenario) => [scenario.id, scenario]))
    const described = new Map(organizations.organizations.map((organization) => [organization.id, organization]))
    for (const [id, copy] of Object.entries(pool)) {
      const source = served.get(id)
      expect({ ...copy, organization: { id: copy.organization.id } }, id).toEqual(source)
      expect(copy.organization, id).toEqual(described.get(copy.organization.id))
    }
  })

  it('are all used, and none is missing', () => {
    const used = guides.flatMap(blocksOf).flatMap((block) => (block.kind === 'scenario' ? [block.id] : []))
    expect([...new Set(used)].sort()).toEqual(Object.keys(pool).sort())
    expect(used).toHaveLength(new Set(used).size)
  })

  const madeUp = guides.flatMap(blocksOf).flatMap((block) => (block.kind === 'made-up' ? [block] : []))

  it('that were written for a guide say so, and every mark is in the message', () => {
    expect(madeUp.length).toBeGreaterThan(2)
    for (const { message, caption } of madeUp) {
      expect(caption).toMatch(/^Written for this guide\./)
      const texts = message.type === 'text' ? [message.body] : Object.values(message.scenario.content).map(String)
      const evidence = message.flags.map((flag) => flag.evidence)
      const marked = new Set(texts.flatMap((text) => splitByEvidence(text, evidence)).flatMap((segment) => (segment.flag === null ? [] : [segment.flag])))
      expect([...marked].sort(), caption).toEqual(message.flags.map((_, index) => index))
    }
  })

  it('that were written for a guide use numbers kept for fiction and addresses nobody is accused with', () => {
    const drawable = new Set(linkChecks.links.filter((entry) => entry.imitates !== undefined).map((entry) => entry.host))
    for (const { message } of madeUp) {
      if (message.type === 'text') expect(message.from).toMatch(/^\(\d{3}\) 555-01\d{2}$/)
      const text = message.type === 'text' ? message.body : Object.values(message.scenario.content).join(' ')
      for (const [, host = ''] of text.matchAll(/(?:https:\/\/|@)([a-z0-9.-]+)/g)) expect(host.endsWith('.example') || drawable.has(host), host).toBe(true)
    }
  })
})

describe('a message that may be honest', () => {
  it('is not called phishing over an explanation that says so', () => {
    const unclear = guides.flatMap(blocksOf).filter((block) => block.kind === 'made-up' && block.explanation.includes('honest mistake'))
    expect(unclear).toHaveLength(1)
    for (const block of unclear) expect(block).toMatchObject({ verdict: 'unclear' })
  })

  it('has a heading of its own on the page', async () => {
    renderApp(guidePath('text-message-scams'))
    const heading = await screen.findByRole('heading', { name: 'It could be either. What to notice' })
    expect(heading.closest('figure')).toHaveAttribute('data-example', 'unclear')
  })
})

describe('the guide for somebody who already clicked', () => {
  const guide = guides.find(({ slug }) => slug === 'clicked-a-phishing-link')
  const section = (id: string) => guide?.sections.find((candidate) => candidate.id === id)?.blocks.flatMap(factsOf) ?? []

  it('starts with the one thing that is happening right now', () => {
    expect(guide?.sections[0]?.id).toBe('device')
    expect(plain(guide?.short[0] ?? '')).toMatch(/control of your device.*mobile data/)
  })

  it('goes offline first, calls the bank next and is online again before it updates', () => {
    const steps = section('device').map((fact) => plain(fact.text))
    expect(steps[0]).toMatch(/mobile data/)
    expect(steps[1]).toMatch(/bank/)
    expect(steps.findIndex((step) => step.includes('Update'))).toBeGreaterThan(1)
  })

  it('leads from each line of the short answer to its steps, and names the other cases once', async () => {
    renderApp(guidePath('clicked-a-phishing-link'))
    const answer = within(await screen.findByRole('region', { name: 'The short answer' }))
    const others = within(screen.getByRole('navigation', { name: 'Also on this page' }))
    const ids = (links: HTMLElement[]) => links.map((link) => link.getAttribute('href')?.split('#')[1])
    expect(ids(answer.getAllByRole('link'))).toEqual(['device', 'money', 'card', 'code', 'password', 'only-clicked'])
    expect(ids(others.getAllByRole('link'))).toEqual(['identity', 'work', 'report'])
  })

  it('has a line for each way to pay, and sends every amount to the FBI', () => {
    const lines = section('money').map((fact) => plain(fact.text)).join(' ')
    for (const way of ['wire', 'By card', 'gift card', 'Zelle', 'Venmo', 'Cash App', 'cryptocurrency', 'cash by mail']) expect(lines).toContain(way)
    expect(lines).toMatch(/Whatever the amount/)
  })
})

describe('the addresses taken apart', () => {
  const addresses = guides.flatMap(blocksOf).flatMap((block) => (block.kind === 'addresses' ? [...block.items] : []))

  it.each(addresses.map((address) => [address.before + address.domain + address.after, address] as const))('marks the part of %s that counts, as the checker does', (written, address) => {
    expect(registrableDomain(address.domain)).toBe(address.domain)
    const checked = check(written)
    expect(checked.kind).toBe('result')
    if (checked.kind !== 'result') return
    expect(checked.result.shown.domain).toBe(address.domain)
    // The colour, the words and the checker say the same.
    const real = companyOf(address.domain)?.id === 'paypal'
    expect(address.is === 'real').toBe(real)
    expect(address.verdict).toBe(real ? 'PayPal’s own domain' : 'Not PayPal')
    expect(checked.result.outcome === 'known').toBe(real)
    expect(address.is === 'mailbox').toBe(checked.result.freeMailbox)
  })
})

describe('the facts', () => {
  it('name a source for every figure and for every body that is quoted', () => {
    for (const fact of allFacts) {
      const text = plain(fact.text)
      // 7726 and the like are numbers to dial; a figure is a count, a sum or a year.
      if (/\$\d|\b\d{1,3},\d{3}\b|\b20\d\d\b|\bFBI(?:’s)? (?:says|said|warns|describes|calls|gives)|\bFTC(?:’s)? (?:says|said|puts|lists|has warned|rule)/.test(text)) {
        expect(sourceIds(fact.source).length, text).toBeGreaterThan(0)
      }
    }
  })

  it('use every source, each a public body or the company itself, over https', () => {
    const used = new Set(allFacts.flatMap((fact) => sourceIds(fact.source)))
    for (const [id, source] of Object.entries(SOURCES)) {
      expect(used, id).toContain(id)
      expect(new URL(source.url).protocol).toBe('https:')
      expect(registrableDomain(new URL(source.url).hostname), id).toMatch(/\.gov$|^(ncsc\.gov\.uk|paypal\.com|google\.com)$/)
    }
  })
})

describe('the links', () => {
  const pages = new Set(PUBLIC_PAGES.map((page) => page.path))
  const sections = new Map(guides.map((guide) => [guidePath(guide.slug), new Set(guide.sections.map((section) => section.id))]))

  it('lead to pages and sections that exist', () => {
    const links = guides.flatMap((guide) => [...guide.short.flatMap(linksIn), ...blocksOf(guide).flatMap(factsOf).flatMap((fact) => linksIn(fact.text))])
    expect(links.length).toBeGreaterThan(5)
    for (const link of links) {
      const [path = '', section] = link.split('#')
      expect(pages, link).toContain(path)
      if (section) expect(sections.get(path), link).toContain(section)
    }
  })

  it('go on to other guides, never to the same one', () => {
    for (const guide of guides) {
      expect(guide.next.length, guide.slug).toBeGreaterThan(0)
      expect(guide.next).not.toContain(guide.slug)
    }
  })
})

describe('the words', () => {
  const copy = guides.flatMap((guide) => {
    const entry = guideEntry(guide.slug)
    return [
      entry.title,
      entry.name,
      entry.description,
      guide.lead,
      ...guide.short.map(plain),
      ...guide.sections.map((section) => section.heading),
      ...guide.questions.flatMap((item) => [item.question, item.answer]),
      ...blocksOf(guide).flatMap(factsOf).map((fact) => plain(fact.text)),
      ...blocksOf(guide).flatMap((block) =>
        block.kind === 'compare' ? [block.caption, ...block.columns, ...block.rows.flat()] : block.kind === 'steps' ? block.items.map((item) => item.title) : block.kind === 'made-up' ? [block.caption, block.explanation] : [],
      ),
    ]
  })

  it.each(copy)('follow the copy rules: %s', (text) => {
    expect(text).not.toMatch(/\S-\S|\s-\s|[–—]/)
    expect(text).not.toMatch(/!|'/)
    expect(text).not.toMatch(/\d\s*%/)
  })

  it('promise no result and call nothing safe that a reader has not checked', () => {
    const joined = copy.join(' ').toLowerCase()
    expect(joined).not.toMatch(/guarantee|click rates?|never fall for|protects you from (every|all)/)
  })
})

describe('a guide’s page', () => {

  it.each(GUIDES.map((guide) => guide.slug))('%s shows its answer, its sections, its questions and its sources', async (slug) => {
    const guide = guides.find((candidate) => candidate.slug === slug)
    if (!guide) throw new Error(slug)
    renderApp(guidePath(slug))
    expect(await screen.findByRole('heading', { level: 1, name: guideEntry(slug).title })).toBeInTheDocument()
    const main = within(screen.getByRole('main'))
    expect(main.getByRole('heading', { level: 2, name: 'The short answer' })).toBeInTheDocument()
    for (const section of guide.sections) {
      expect(main.getByRole('heading', { level: 2, name: section.heading })).toBeInTheDocument()
      expect(main.getByRole('link', { name: section.heading })).toHaveAttribute('href', `${guidePath(slug)}#${section.id}`)
    }
    for (const { question } of guide.questions) expect(main.getByText(question)).toBeInTheDocument()
    const types = [...document.querySelectorAll('script[type="application/ld+json"]')].map((script) => (JSON.parse(script.textContent) as { '@type'?: string })['@type'])
    expect(types).toEqual(expect.arrayContaining(['Article', 'BreadcrumbList', 'FAQPage']))
    // The examples are pictures: nothing in them can be followed.
    for (const example of document.querySelectorAll('.scenario-frame')) expect(example.querySelectorAll('a, button, input')).toHaveLength(0)
  })

  it.each(GUIDES.map((guide) => guide.slug))('%s numbers the flags as they are met in the message', async (slug) => {
    renderApp(guidePath(slug))
    await screen.findByRole('heading', { level: 1 })
    for (const example of document.querySelectorAll('.scenario-frame')) {
      const met = [...example.querySelectorAll<HTMLElement>('mark[data-flag]')].map((mark) => Number(mark.dataset['flag']))
      expect([...new Set(met)]).toEqual(Array.from({ length: new Set(met).size }, (_, index) => index + 1))
    }
  })

  it('gives the answer before the message, and marks a real domain apart from a borrowed one', async () => {
    renderApp(guidePath('fake-payment-emails'))
    const answer = await screen.findByRole('heading', { level: 2, name: 'The short answer' })
    const example = document.querySelector('.scenario-frame')
    expect(example && answer.compareDocumentPosition(example) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    const domain = (text: string) => screen.getAllByText(text, { selector: 'li > p > mark' })[0]
    expect(domain('paypal.com')).toHaveClass('bg-success')
    expect(domain('paypal-security-verify.com')).toHaveClass('bg-danger')
    expect(domain('gmail.com')).toHaveClass('bg-surface-3')
  })

  it('is listed with every other on the index', async () => {
    renderApp('/guides')
    expect(await screen.findByRole('heading', { level: 1 })).toBeInTheDocument()
    for (const guide of GUIDES) expect(screen.getAllByRole('link', { name: new RegExp(guide.title.replace(/[?.]/g, '\\$&')) })[0]).toHaveAttribute('href', guidePath(guide.slug))
  })
  it('opens on a message of the guide it leads to, with the same marks', () => {
    const guide = guides.find(({ slug }) => slug === OPENING.slug)
    const message = guide ? blocksOf(guide).flatMap((block) => (block.kind === 'made-up' && block.message.type === 'text' ? [block.message] : []))[0] : undefined
    expect(message).toMatchObject({ from: OPENING.from, body: OPENING.body })
    expect(flagsInReadingOrder([OPENING.body], message?.flags ?? []).map((flag) => flag.evidence)).toEqual(OPENING.flags.map((flag) => flag.evidence))
  })

  it('opens on a line that is in the example of the guide it stands for', () => {
    // The pool writes a straight apostrophe; the index sets one as the site's own text does.
    const straight = (text: string) => text.replaceAll('’', "'")
    const wordsOf = (block: Block): string =>
      block.kind === 'scenario' ? JSON.stringify(poolExample(block.id).scenario) : block.kind === 'addresses' ? block.items.map((item) => item.before + item.domain + item.after).join(' ') : JSON.stringify(block)
    for (const guide of guides) {
      if (guide.slug === 'clicked-a-phishing-link') {
        for (const line of AFTER_A_CLICK) expect(guide.sections.map((section) => section.heading)).toContain(line)
        continue
      }
      const { before, marked, after } = SPECIMENS[guide.slug]
      expect(straight((guide.sections[0]?.blocks ?? []).map(wordsOf).join(' ')), guide.slug).toContain(straight(before + marked + after))
    }
  })
})
