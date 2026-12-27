import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { HttpResponse, http } from 'msw/http'
import { afterEach, describe, expect, it } from 'vitest'
import retention from '../../../../backend/tests/fixtures/waitlist_retention.json'
import type { WaitlistRequest } from '../../api/types.ts'
import { CONTACT_EMAIL } from '../../site/contact.ts'
import { PUBLIC_PAGES } from '../../site/seo/pages.ts'
import { API_URL } from '../../test/fixtures.ts'
import { renderApp } from '../../test/render.tsx'
import { problem, quotaExceeded, server } from '../../test/server.ts'
import { privacy } from '../legal/content.ts'
import { BACKUP_SENTENCE } from '../legal/retention.ts'
import { INTEREST_CONSENT_VERSION, INTEREST_EMAIL_SENTENCE, INTEREST_NAMES, INTEREST_RETENTION_SENTENCE, interestConsentText } from '../waitlist/interestConsent.ts'
import { rememberArrivalSource } from '../waitlist/source.ts'
import { businessPages, interestErrors, interestForm } from './content.ts'
import { BUSINESS_PAGES, businessPath } from './list.ts'
import { invitationPreview, reportPreview } from './previews.ts'

function captureRequests(): WaitlistRequest[] {
  const bodies: WaitlistRequest[] = []
  server.use(
    http.post(`${API_URL}/v1/waitlist`, async ({ request }) => {
      bodies.push((await request.json()) as WaitlistRequest)
      return HttpResponse.json({ status: 'received' }, { status: 202 })
    }),
  )
  return bodies
}

async function ask(submit: string, address = 'dana@example.com') {
  await userEvent.type(await screen.findByLabelText('Email'), address)
  await userEvent.click(screen.getByRole('button', { name: submit }))
}

afterEach(() => {
  rememberArrivalSource('')
})

describe.each(BUSINESS_PAGES)('$name', ({ slug, interest, name }) => {
  const page = businessPages[slug]
  const path = businessPath(slug)

  it('says what state the offer is in before anything else, in either sign up mode', async () => {
    for (const signupMode of ['open', 'waitlist'] as const) {
      const { unmount } = renderApp(path, { signupMode })
      const heading = await screen.findByRole('heading', { level: 1, name: page.title })
      expect(heading.closest('header')).toHaveTextContent(page.status)
      expect(screen.getByRole('button', { name: page.submit })).toBeEnabled()
      unmount()
    }
  })

  it.each(['open', 'waitlist'] as const)('asks for its own list with its own consent text, in %s mode', async (signupMode) => {
    rememberArrivalSource('?utm_source=google&utm_medium=cpc')
    const bodies = captureRequests()
    renderApp(path, { signupMode })
    await ask(page.submit, '  Dana@Example.com ')
    const done = await screen.findByRole('heading', { name: interestForm.successTitle })
    expect(done).toHaveFocus()
    expect(done.closest('[role="status"]')).toHaveTextContent(interestForm.successBody)
    expect(bodies).toEqual([{ email: 'Dana@Example.com', interest, consentVersion: INTEREST_CONSENT_VERSION, source: 'ads' }])
    expect(screen.queryByLabelText('Email')).not.toBeInTheDocument()
  })

  it('shows the consent text the version stands for, beside the button', async () => {
    renderApp(path)
    const button = await screen.findByRole('button', { name: page.submit })
    const consent = document.getElementById(button.getAttribute('aria-describedby') ?? '') ?? document.createElement('p')
    expect(consent).toHaveTextContent(interestConsentText(interest))
    expect(within(consent).getByRole('link', { name: CONTACT_EMAIL })).toHaveAttribute('href', `mailto:${CONTACT_EMAIL}`)
    expect(within(consent).getByRole('link', { name: 'privacy page' })).toHaveAttribute('href', '/privacy')
    expect(interestConsentText(interest)).toContain(`only to write to you about ${name}.`)
  })

  it('checks the address before sending anything', async () => {
    const bodies = captureRequests()
    renderApp(path)
    await userEvent.click(await screen.findByRole('button', { name: page.submit }))
    expect(screen.getByText('Enter your email address.')).toBeInTheDocument()
    expect(screen.getByLabelText('Email')).toHaveFocus()
    expect(bodies).toEqual([])
  })

  it.each([
    ['the network limit', () => quotaExceeded(undefined, { kind: 'waitlist', scope: 'user' }), interestErrors.networkLimit],
    ['the limit for everyone', () => quotaExceeded(undefined, { kind: 'waitlist', scope: 'global' }), interestErrors.everyoneLimit],
    ['a full list', () => problem(409, 'waitlist_full'), interestErrors.full],
    ['a refused address', () => problem(400, 'validation_error'), interestErrors.invalid],
    ['an API from before the lists', () => problem(409, 'signup_open'), interestErrors.notYet],
    ['no answer', () => HttpResponse.error(), interestErrors.unknown],
  ])('explains %s, keeps the address and leaves another way to ask', async (_, respond, message) => {
    server.use(http.post(`${API_URL}/v1/waitlist`, respond))
    renderApp(path)
    await ask(page.submit)
    expect(await screen.findByRole('alert')).toHaveTextContent(message)
    expect(screen.getByLabelText('Email')).toHaveValue('dana@example.com')
    expect(screen.getByRole('button', { name: page.submit })).toBeEnabled()
    expect(screen.getAllByRole('link', { name: CONTACT_EMAIL }).length).toBeGreaterThan(1)
  })

  it('hides the extra field from people, keyboards and screen readers', async () => {
    const { container } = renderApp(path)
    await screen.findByLabelText('Email')
    const hidden = container.querySelector('input[name="leave-empty"]')
    expect(hidden).toHaveAttribute('tabindex', '-1')
    expect(hidden?.closest('[aria-hidden="true"]')).toHaveAttribute('inert')
    expect(screen.getAllByRole('textbox')).toHaveLength(1)
  })

  it('links only to pages there are', () => {
    const paths = PUBLIC_PAGES.map((candidate) => candidate.path)
    for (const item of page.meanwhile.items) expect(paths).toContain(item.to.split('#')[0])
  })
})

describe('what the offers promise', () => {
  const words = (slug: keyof typeof businessPages) => JSON.stringify(businessPages[slug])

  it('teams is not offered as available', () => {
    expect(businessPages.teams.status).toMatch(/not available yet/)
    expect(BUSINESS_PAGES[0].description).toMatch(/Not available yet/)
  })

  it('Brand watch promises no removal, no speed, no results and no subscription', () => {
    expect(words('brand-watch')).toMatch(/does not take sites down/)
    expect(words('brand-watch')).toMatch(/not a subscription/)
    expect(words('brand-watch')).toMatch(/has not been measured yet/)
    expect(words('brand-watch')).toMatch(/holds no security certificate/)
    expect(words('brand-watch')).not.toMatch(/guarantee|within \d+ (hours|days)|24\/7|monitor/i)
  })

  it('neither names a price, a client or a result', () => {
    for (const slug of ['teams', 'brand-watch'] as const) expect(words(slug)).not.toMatch(/[$€£]\s?\d|clients? (say|trust)|click rates?|certified by/i)
  })
})

describe('the texts about the interest lists', () => {
  const section = privacy.sections.find((candidate) => candidate.heading.startsWith('Asking about'))
  const paragraphs = (section?.paragraphs ?? []).map((p) => (typeof p === 'string' ? p : p.map((part) => (typeof part === 'string' ? part : part.text)).join('')))

  it('state the period the backend keeps an entry, in the consent and on the privacy page', () => {
    expect(INTEREST_RETENTION_SENTENCE).toContain(`${String(retention.entryDays)} days after the day you first asked`)
    for (const sentence of [INTEREST_RETENTION_SENTENCE, BACKUP_SENTENCE, INTEREST_EMAIL_SENTENCE]) {
      expect(interestConsentText('teams')).toContain(sentence)
      expect(interestConsentText('brand_watch')).toContain(sentence)
      expect(paragraphs.some((p) => p.includes(sentence))).toBe(true)
    }
  })

  it('names each offer on the privacy page', () => {
    for (const name of Object.values(INTEREST_NAMES)) expect(section?.heading).toContain(name)
  })

  it('says of the checker what the checker does', () => {
    const checker = privacy.sections.find((candidate) => candidate.heading === 'The link and sender checker')
    expect(checker?.paragraphs[0]).toMatch(/not sent to PhishAI or anybody else, is not stored, not even in your browser, and is never opened/)
  })
})

describe('the pictures of what a firm would get', () => {
  it.each([
    ['/teams', invitationPreview],
    ['/brand-watch', reportPreview],
  ] as const)('%s says beside its picture that it is made up, and nothing in it can be pressed', async (path, preview) => {
    renderApp(path)
    const picture = (await screen.findByRole('heading', { name: preview.title })).closest('section')?.querySelector('figure') ?? document.body
    expect(picture).toHaveTextContent(preview.label)
    expect(picture).toHaveTextContent(preview.note)
    expect(preview.note).toContain('made up')
    expect(picture.querySelectorAll('a, button, input')).toHaveLength(0)
  })

  it('writes every address in the report so that nobody can click it', () => {
    const text = JSON.stringify(reportPreview)
    expect(text).toContain('rdental[.]example')
    expect(text).not.toMatch(/dental\.example/)
  })
})
