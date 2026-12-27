import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { HttpResponse, http } from 'msw/http'
import { beforeAll, describe, expect, it } from 'vitest'
import type { AttemptResult } from '../../api/types.ts'
import { createFakeAuth } from '../../test/fakeAuth.ts'
import { API_URL, SHIPPED_DEMO_AUDIO_URL, callScenario, demoScenarios, legitimateResult, missedResult, phishingResult } from '../../test/fixtures.ts'
import { renderApp } from '../../test/render.tsx'
import { LANDING_CHUNKS_TIMEOUT, loadLandingChunks } from '../../test/landing.ts'
import { deferred } from '../../test/deferred.ts'
import { gatewayError, problem, server } from '../../test/server.ts'

beforeAll(loadLandingChunks, LANDING_CHUNKS_TIMEOUT)

async function openDemo(options: Parameters<typeof renderApp>[1] = { auth: createFakeAuth() }) {
  renderApp('/', options)
  return screen.findByRole('region', { name: 'Phishing or legitimate?' })
}

async function answer(demo: HTMLElement, verdict: 'Phishing' | 'Legitimate') {
  await userEvent.click(await within(demo).findByRole('button', { name: verdict }))
}

describe('public demo', () => {
  it('shows the audio player for a demo call that ships a recording', async () => {
    server.use(
      http.get(`${API_URL}/v1/demo/scenarios`, () =>
        HttpResponse.json({ scenarios: [callScenario('demo-voice-01', SHIPPED_DEMO_AUDIO_URL)] }),
      ),
    )
    const demo = await openDemo()
    await userEvent.click(within(demo).getByRole('tab', { name: 'Phone call' }))
    const call = await within(demo).findByRole('article', { name: /^Phone call from/ })
    expect(call.querySelector('audio')?.getAttribute('src')).toBe(SHIPPED_DEMO_AUDIO_URL)
    expect(within(call).getByText('Transcript')).toBeInTheDocument()
  })

  it('tells the visitor when a demo recording fails to load and keeps the transcript', async () => {
    server.use(
      http.get(`${API_URL}/v1/demo/scenarios`, () =>
        HttpResponse.json({
          scenarios: [callScenario('demo-voice-01', SHIPPED_DEMO_AUDIO_URL), callScenario('demo-voice-02', SHIPPED_DEMO_AUDIO_URL)],
        }),
      ),
    )
    const demo = await openDemo()
    await userEvent.click(within(demo).getByRole('tab', { name: 'Phone call' }))
    const call = await within(demo).findByRole('article', { name: /^Phone call from/ })
    const player = call.querySelector('audio')
    if (!player) throw new Error('The call has no player.')
    fireEvent.error(player)

    expect(await within(call).findByText('The recording did not load. Every word of the call is in the transcript below.')).toBeInTheDocument()
    expect(call.querySelector('audio')).toBeNull()
    expect(within(call).getByText(/six digit code/)).toBeInTheDocument()

    // The next call gets its own player: one failed clip does not hide the others.
    await answer(demo, 'Phishing')
    await userEvent.click(await within(demo).findByRole('button', { name: 'Next scenario' }))
    const next = await within(demo).findByRole('article', { name: /^Phone call from/ })
    expect(next.querySelector('audio')?.getAttribute('src')).toBe(SHIPPED_DEMO_AUDIO_URL)
  })

  it('grades an email and highlights the red flags with their evidence', async () => {
    const demo = await openDemo()
    expect(await within(demo).findByRole('article', { name: 'Email: Unusual sign in attempt blocked' })).toBeInTheDocument()
    expect(within(demo).getByText('Scenario 1 of 5')).toBeInTheDocument()
    expect(demo.querySelectorAll('mark')).toHaveLength(0)

    await answer(demo, 'Phishing')

    expect(await within(demo).findByRole('heading', { name: 'Correct' })).toHaveFocus()
    expect(within(demo).getByText(phishingResult.explanation)).toBeInTheDocument()
    const marks = [...demo.querySelectorAll('mark')].map((mark) => mark.textContent)
    expect(marks).toEqual(['chase-secure-signin.test', 'within 24 hours or your account will be suspended'])
    expect(within(demo).queryByRole('button', { name: 'Phishing' })).toBeNull()

    await userEvent.click(within(demo).getByRole('button', { name: 'Next scenario' }))
    expect(within(demo).getByText('Scenario 2 of 5')).toBeInTheDocument()
    expect(demo.querySelectorAll('mark')).toHaveLength(0)
    // The button that was pressed is gone, so the next message takes focus.
    const next = await within(demo).findByRole('article', { name: /^Email: / })
    expect(within(next).getByRole('heading', { level: 3 })).toHaveFocus()
  })

  it.each([
    ['left the window', false],
    ['left the window and came back', true],
  ])('leaves focus alone when the visitor %s while the answer was graded, and announces the outcome', async (_, cameBack) => {
    const gate = deferred()
    server.use(
      http.post(`${API_URL}/v1/demo/scenarios/:id/attempts`, async () => {
        await gate.promise
        return HttpResponse.json(phishingResult)
      }),
    )
    const demo = await openDemo()
    await answer(demo, 'Phishing')
    window.dispatchEvent(new FocusEvent('blur'))
    if (cameBack) {
      window.dispatchEvent(new FocusEvent('focus'))
      document.body.dispatchEvent(new FocusEvent('focusin', { bubbles: true }))
    }
    gate.release()
    const outcome = await within(demo).findByRole('heading', { name: 'Correct' })
    await new Promise((resolve) => setTimeout(resolve, 50))
    expect(outcome).not.toHaveFocus()
    expect(within(demo).getAllByRole('status').some((element) => element.textContent === 'Correct. This was phishing.')).toBe(true)
  })

  it('sends the chosen verdict to the demo endpoint', async () => {
    let received: unknown
    server.use(
      http.post(`${API_URL}/v1/demo/scenarios/:id/attempts`, async ({ request, params }) => {
        received = { id: params['id'], body: await request.json() }
        return HttpResponse.json(legitimateResult)
      }),
    )
    const demo = await openDemo()
    await answer(demo, 'Legitimate')
    expect(await within(demo).findByText(/This one was legitimate\./)).toHaveTextContent('You answered legitimate.')
    expect(received).toEqual({ id: 'demo-email-0001', body: { verdict: 'legitimate' } })
  })

  it('progresses through five scenarios to a score and an invitation to sign up', async () => {
    const results: AttemptResult[] = [phishingResult, missedResult, phishingResult, legitimateResult, missedResult]
    let call = 0
    server.use(
      http.post(`${API_URL}/v1/demo/scenarios/:id/attempts`, () => HttpResponse.json(results[call++ % results.length])),
    )
    const demo = await openDemo()
    for (let index = 0; index < 5; index++) {
      await answer(demo, 'Phishing')
      await within(demo).findByRole('heading', { name: /Correct|Not quite/ })
      const next = index === 4 ? 'See your score' : 'Next scenario'
      await userEvent.click(within(demo).getByRole('button', { name: next }))
    }
    expect(await within(demo).findByRole('heading', { name: 'You spotted 3 of 5 emails' })).toBeInTheDocument()
    expect(within(demo).getByRole('link', { name: 'Create a free account' })).toHaveAttribute('href', '/sign-up')

    await userEvent.click(within(demo).getByRole('button', { name: 'Try phone calls' }))
    expect(await within(demo).findByRole('article', { name: 'Phone call from +1 555 0100' })).toBeInTheDocument()
    expect(within(demo).getByRole('tab', { name: 'Phone call' })).toHaveAttribute('aria-selected', 'true')
  })

  it('leads to the waitlist at the end while accounts are closed', async () => {
    const demo = await openDemo({ auth: createFakeAuth(), signupMode: 'waitlist' })
    for (let index = 0; index < 5; index += 1) {
      await answer(demo, 'Phishing')
      const next = index === 4 ? 'See your score' : 'Next scenario'
      await userEvent.click(within(demo).getByRole('button', { name: next }))
    }
    await within(demo).findByRole('heading', { name: /^You spotted/ })
    expect(within(demo).getByRole('link', { name: 'Join the waitlist' })).toHaveAttribute('href', '/waitlist')
    expect(within(demo).getByText(/Accounts with scenarios aimed at the warning signs you miss are not open yet/)).toBeInTheDocument()
    expect(within(demo).queryByRole('link', { name: 'Create a free account' })).toBeNull()
  })

  it('says sign in is not available at the end when Cognito is off', async () => {
    const demo = await openDemo({ auth: null })
    for (let index = 0; index < 5; index++) {
      await answer(demo, 'Phishing')
      await userEvent.click(
        await within(demo).findByRole('button', { name: index === 4 ? 'See your score' : 'Next scenario' }),
      )
    }
    expect(await within(demo).findByText(/Sign in is not available right now/)).toBeInTheDocument()
    expect(within(demo).queryByRole('link', { name: 'Create a free account' })).toBeNull()
    await userEvent.click(within(demo).getByRole('button', { name: 'Start over' }))
    expect(within(demo).getByText('Scenario 1 of 5')).toBeInTheDocument()
  })

  it('switches channel with the keyboard and keeps each channel’s place', async () => {
    const demo = await openDemo()
    await answer(demo, 'Phishing')
    await userEvent.click(await within(demo).findByRole('button', { name: 'Next scenario' }))

    const emailTab = within(demo).getByRole('tab', { name: 'Email' })
    emailTab.focus()
    await userEvent.keyboard('{ArrowRight}')
    const voiceTab = within(demo).getByRole('tab', { name: 'Phone call' })
    expect(voiceTab).toHaveFocus()
    expect(voiceTab).toHaveAttribute('aria-selected', 'true')
    expect(await within(demo).findByRole('article', { name: 'Phone call from +1 555 0100' })).toBeInTheDocument()
    // The demo pool ships no pre-rendered audio: a demo call is its transcript.
    expect(demo.querySelector('audio')).toBeNull()

    await userEvent.keyboard('{End}')
    expect(within(demo).getByRole('tab', { name: 'Website' })).toHaveFocus()
    expect(await within(demo).findByRole('article', { name: 'Website: ADP sign in' })).toBeInTheDocument()

    await userEvent.keyboard('{Home}')
    expect(within(demo).getByText('Scenario 2 of 5')).toBeInTheDocument()
  })

  it('shows skeletons while scenarios load', async () => {
    const gate = deferred()
    server.use(
      http.get(`${API_URL}/v1/demo/scenarios`, async () => {
        await gate.promise
        return HttpResponse.json({ scenarios: demoScenarios('email') })
      }),
    )
    const demo = await openDemo()
    expect(within(demo).getByRole('status', { name: 'Loading scenarios' })).toBeInTheDocument()
    gate.release()
    expect(await within(demo).findByRole('article', { name: /Email:/ })).toBeInTheDocument()
  })

  it('explains a failed load and retries', async () => {
    let fail = true
    server.use(
      http.get(`${API_URL}/v1/demo/scenarios`, () =>
        fail ? problem(500, 'internal_error') : HttpResponse.json({ scenarios: demoScenarios('email') }),
      ),
    )
    const demo = await openDemo()
    expect(await within(demo).findByRole('alert')).toHaveTextContent('The scenarios did not load.')
    fail = false
    await userEvent.click(within(demo).getByRole('button', { name: 'Try again' }))
    expect(await within(demo).findByRole('article', { name: /Email:/ })).toBeInTheDocument()
  })

  it('shows the try again state, not a broken page, when scenarios arrive without their organization', async () => {
    // An API older than the site, as during a rollback: contract 1.3 had no organization.
    let older = true
    server.use(
      http.get(`${API_URL}/v1/demo/scenarios`, ({ request }) => {
        const type = new URL(request.url).searchParams.get('type') as 'email'
        const scenarios = demoScenarios(type)
        return HttpResponse.json({ scenarios: older ? scenarios.map((scenario) => ({ ...scenario, organization: undefined })) : scenarios })
      }),
    )
    const demo = await openDemo()
    expect(await within(demo).findByRole('alert')).toHaveTextContent('PhishAI is being updated right now. Try again in a moment.')
    expect(within(demo).queryByRole('article')).toBeNull()
    older = false
    await userEvent.click(within(demo).getByRole('button', { name: 'Try again' }))
    expect(await within(demo).findByRole('article', { name: /Email:/ })).toBeInTheDocument()
  })

  it('explains when the demo is rate limited', async () => {
    server.use(http.get(`${API_URL}/v1/demo/scenarios`, () => gatewayError(429, 'Too Many Requests')))
    const demo = await openDemo()
    expect(await within(demo).findByRole('alert')).toHaveTextContent('The demo is busy right now. Wait a minute, then try again.')
  })

  it('handles an empty channel', async () => {
    server.use(http.get(`${API_URL}/v1/demo/scenarios`, () => HttpResponse.json({ scenarios: [] })))
    const demo = await openDemo()
    expect(await within(demo).findByText('There are no scenarios for this channel yet.')).toBeInTheDocument()
  })

  it('keeps the answer buttons usable after grading fails', async () => {
    server.use(http.post(`${API_URL}/v1/demo/scenarios/:id/attempts`, () => problem(500, 'internal_error')))
    const demo = await openDemo()
    await answer(demo, 'Phishing')
    expect(await within(demo).findByRole('alert')).toHaveTextContent('Your answer was not graded.')
    await waitFor(() => {
      expect(within(demo).getByRole('button', { name: 'Phishing' })).toBeEnabled()
    })
  })
})

describe('demo network failures', () => {
  it('says the API could not be reached', async () => {
    server.use(http.post(`${API_URL}/v1/demo/scenarios/:id/attempts`, () => HttpResponse.error()))
    const demo = await openDemo()
    await answer(demo, 'Phishing')
    expect(await within(demo).findByRole('alert')).toHaveTextContent('Could not reach PhishAI. Check your connection and try again.')
  })
})

describe('a graded answer belongs to the scenario it was sent for', () => {
  it('does not mark a later scenario when an earlier answer arrives after switching channels', async () => {
    const gate = deferred()
    let call = 0
    server.use(
      http.post(`${API_URL}/v1/demo/scenarios/:id/attempts`, async ({ params }) => {
        if (call++ === 0) {
          await gate.promise
          return HttpResponse.json(phishingResult)
        }
        return HttpResponse.json({ ...legitimateResult, explanation: `Graded ${String(params['id'])}.` })
      }),
    )
    const demo = await openDemo()
    await answer(demo, 'Phishing') // held: its response is late
    await userEvent.click(within(demo).getByRole('tab', { name: 'Phone call' }))
    await within(demo).findByRole('article', { name: /^Phone call from/ })
    await userEvent.click(within(demo).getByRole('tab', { name: 'Email' }))
    await answer(demo, 'Phishing')
    await userEvent.click(await within(demo).findByRole('button', { name: 'Next scenario' }))
    expect(within(demo).getByText('Scenario 2 of 5')).toBeInTheDocument()

    gate.release()
    await new Promise((resolve) => setTimeout(resolve, 100))

    // Scenario 2 was never answered: it still asks, and nothing is graded on it.
    expect(within(demo).getByRole('button', { name: 'Phishing' })).toBeEnabled()
    expect(within(demo).queryByRole('heading', { name: /Correct|Not quite/ })).toBeNull()
  })
})
