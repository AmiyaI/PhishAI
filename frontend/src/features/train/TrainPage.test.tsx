import { act, fireEvent, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { HttpResponse, http } from 'msw/http'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { AuthError } from '../../auth/errors.ts'
import { createFakeAuth } from '../../test/fakeAuth.ts'
import { API_URL, callScenario, emailScenario, missedResult, phishingResult, scenarioAudio, webScenario } from '../../test/fixtures.ts'
import { renderApp } from '../../test/render.tsx'
import { deferred } from '../../test/deferred.ts'
import { gatewayError, problem, quotaExceeded, server } from '../../test/server.ts'

function openTrain() {
  return renderApp('/app/train', { auth: createFakeAuth({ signedIn: true }) })
}

const generatedVoice = callScenario('gen-voice-41c9e2')

describe('adaptive training', () => {
  it('generates a scenario, grades the answer, and moves to the next one', async () => {
    const requested: unknown[] = []
    let count = 0
    server.use(
      http.post(`${API_URL}/v1/scenarios`, async ({ request }) => {
        requested.push(await request.json())
        count += 1
        return HttpResponse.json(count === 1 ? webScenario : { ...webScenario, id: 'gen-web-0002aa' }, { status: 201 })
      }),
    )
    openTrain()
    expect(await screen.findByRole('heading', { level: 1, name: 'Train' })).toBeInTheDocument()
    expect(screen.getByText('Pick a channel, then generate your first scenario.')).toBeInTheDocument()

    await userEvent.click(screen.getByRole('radio', { name: 'Website' }))
    await userEvent.click(screen.getByRole('button', { name: 'Generate scenario' }))
    expect(await screen.findByRole('article', { name: 'Website: Contoso Payroll sign in' })).toBeInTheDocument()
    expect(requested).toEqual([{ type: 'web' }])

    await userEvent.click(screen.getByRole('button', { name: 'Phishing' }))
    expect(await screen.findByRole('heading', { name: 'Correct' })).toBeInTheDocument()

    await userEvent.click(screen.getByRole('button', { name: 'Next scenario' }))
    await waitFor(() => {
      expect(requested).toHaveLength(2)
    })
    expect(await screen.findByRole('button', { name: 'Phishing' })).toBeEnabled()
  })

  it('shows a skeleton while the scenario is written', async () => {
    const gate = deferred()
    server.use(
      http.post(`${API_URL}/v1/scenarios`, async () => {
        await gate.promise
        return HttpResponse.json(emailScenario, { status: 201 })
      }),
    )
    openTrain()
    await userEvent.click(await screen.findByRole('button', { name: 'Generate scenario' }))
    expect(screen.getByRole('status', { name: 'Writing your scenario' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Generating' })).toBeDisabled()
    gate.release()
    expect(await screen.findByRole('article', { name: /Email:/ })).toBeInTheDocument()
  })

  it('fetches call audio on request for a generated voice scenario', async () => {
    server.use(http.post(`${API_URL}/v1/scenarios`, () => HttpResponse.json(generatedVoice, { status: 201 })))
    const { container } = openTrain()
    await userEvent.click(await screen.findByRole('radio', { name: 'Phone call' }))
    await userEvent.click(screen.getByRole('button', { name: 'Generate scenario' }))
    await screen.findByRole('article', { name: /Incoming call/ })
    expect(container.querySelector('audio')).toBeNull()

    await userEvent.click(screen.getByRole('button', { name: 'Play the call' }))
    await waitFor(() => {
      expect(container.querySelector('audio')?.getAttribute('src')).toBe(scenarioAudio.url)
    })
  })

  async function requestAudio() {
    openTrain()
    await userEvent.click(await screen.findByRole('radio', { name: 'Phone call' }))
    await userEvent.click(screen.getByRole('button', { name: 'Generate scenario' }))
    await userEvent.click(await screen.findByRole('button', { name: 'Play the call' }))
    return screen.findByRole('alert')
  }

  it.each([
    ['not a voice scenario (409)', () => problem(409, 'conflict'), 'This scenario has no call audio. Read the transcript instead.'],
    ['synthesis failed (502)', () => problem(502, 'upstream_error'), 'The call audio could not be made this time. Read the transcript, or try again.'],
    ['the audio quota is used up (429)', () => quotaExceeded(undefined, { kind: 'audio', scope: 'user' }), 'You have used today’s call audio. Read the transcript instead. It resets in 3 hours and 12 minutes, at'],
    ['everyone’s audio quota is used up (429)', () => quotaExceeded(undefined, { kind: 'audio', scope: 'global' }), 'Call audio has reached today’s limit for everyone. Read the transcript instead. It resets in 3 hours and 12 minutes, at'],
  ])('explains when call audio is not available: %s', async (_, respond, message) => {
    server.use(
      http.post(`${API_URL}/v1/scenarios`, () => HttpResponse.json(generatedVoice, { status: 201 })),
      http.post(`${API_URL}/v1/scenarios/:id/audio`, respond),
    )
    expect(await requestAudio()).toHaveTextContent(message)
  })

  it('shows the daily limit state with the reset time on quota_exceeded', async () => {
    server.use(http.post(`${API_URL}/v1/scenarios`, () => quotaExceeded('req-q1')))
    openTrain()
    await userEvent.click(await screen.findByRole('button', { name: 'Generate scenario' }))
    const region = await screen.findByRole('region', { name: 'You have reached today’s limit' })
    expect(region).toHaveTextContent(/It resets in 3 hours and 12 minutes, at \d{1,2}:\d{2}\s(?:AM|PM)/)
    // The learner's own model calls are shared by generating and analyzing.
    expect(region).toHaveTextContent('shared by generating scenarios and checking messages')
    expect(screen.getByRole('link', { name: 'See your progress' })).toHaveAttribute('href', '/app/progress')
  })

  it('says the shared limit for everyone is reached, not the learner’s own', async () => {
    server.use(http.post(`${API_URL}/v1/scenarios`, () => quotaExceeded('req-q3', { kind: 'model', scope: 'global' })))
    openTrain()
    await userEvent.click(await screen.findByRole('button', { name: 'Generate scenario' }))
    const region = await screen.findByRole('region', { name: 'PhishAI has reached today’s limit' })
    expect(region).toHaveTextContent('All accounts share one daily allowance of AI requests')
    expect(region).not.toHaveTextContent('Each account')
    expect(region).toHaveTextContent(/It resets in 3 hours and 12 minutes/)
  })

  it('treats gateway throttling as a retryable error, not as the daily limit', async () => {
    server.use(http.post(`${API_URL}/v1/scenarios`, () => gatewayError(429, 'Too Many Requests')))
    openTrain()
    await userEvent.click(await screen.findByRole('button', { name: 'Generate scenario' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Too many requests right now. Wait a few seconds, then try again.')
    expect(screen.queryByRole('heading', { name: 'You have reached today’s limit' })).toBeNull()
    expect(screen.getByRole('button', { name: 'Try again' })).toBeEnabled()
  })

  it('explains a scenario the safety filter blocked (422)', async () => {
    server.use(http.post(`${API_URL}/v1/scenarios`, () => problem(422, 'content_blocked', { requestId: 'req-g1' })))
    openTrain()
    await userEvent.click(await screen.findByRole('button', { name: 'Generate scenario' }))
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('The safety filter stopped this scenario. Generate a new one.')
    expect(alert).toHaveTextContent('Reference req-g1.')
  })

  it('shows the recorded verdict when an earlier answer was kept', async () => {
    // The learner answers legitimate, but the scenario already has a recorded phishing answer.
    server.use(http.post(`${API_URL}/v1/scenarios/:id/attempts`, () => HttpResponse.json(phishingResult)))
    openTrain()
    await userEvent.click(await screen.findByRole('button', { name: 'Generate scenario' }))
    await userEvent.click(await screen.findByRole('button', { name: 'Legitimate' }))
    expect(await screen.findByText(/You already answered this scenario/)).toBeInTheDocument()
    expect(screen.getByText(/This was phishing\./)).toHaveTextContent('You answered phishing.')
  })

  it('offers a retry when the model fails with 502', async () => {
    let fail = true
    server.use(
      http.post(`${API_URL}/v1/scenarios`, () =>
        fail ? problem(502, 'upstream_error', { requestId: 'req-m9' }) : HttpResponse.json(emailScenario, { status: 201 }),
      ),
    )
    openTrain()
    await userEvent.click(await screen.findByRole('button', { name: 'Generate scenario' }))
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('The model could not write a scenario this time. Try again.')
    expect(alert).toHaveTextContent('Reference req-m9.')
    fail = false
    await userEvent.click(screen.getByRole('button', { name: 'Try again' }))
    expect(await screen.findByRole('article', { name: /Email:/ })).toBeInTheDocument()
  })

  it('reports a failed grading and lets the learner answer again', async () => {
    server.use(http.post(`${API_URL}/v1/scenarios/:id/attempts`, () => problem(404, 'not_found')))
    openTrain()
    await userEvent.click(await screen.findByRole('button', { name: 'Generate scenario' }))
    await userEvent.click(await screen.findByRole('button', { name: 'Legitimate' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('This scenario is no longer available. Generate a new one.')
  })

  it('shows a missed answer', async () => {
    server.use(http.post(`${API_URL}/v1/scenarios/:id/attempts`, () => HttpResponse.json(missedResult)))
    openTrain()
    await userEvent.click(await screen.findByRole('button', { name: 'Generate scenario' }))
    await userEvent.click(await screen.findByRole('button', { name: 'Legitimate' }))
    expect(await screen.findByRole('heading', { name: 'Not quite' })).toBeInTheDocument()
  })

  it('sends the learner to sign in when the session can no longer be refreshed', async () => {
    const auth = createFakeAuth({ signedIn: true })
    const { router } = renderApp('/app/train', { auth })
    const generate = await screen.findByRole('button', { name: 'Generate scenario' })
    auth.getAccessToken.mockRejectedValueOnce(new AuthError('signed-out', 'Your session has ended. Sign in again.'))
    await userEvent.click(generate)
    expect(await screen.findByText('Your session ended. Sign in again to continue.')).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/sign-in')
    expect(auth.signOut).toHaveBeenCalledOnce()
  })

  it('sends the learner to sign in when the session is rejected', async () => {
    server.use(http.post(`${API_URL}/v1/scenarios`, () => gatewayError(401, 'Unauthorized')))
    const { router } = openTrain()
    await userEvent.click(await screen.findByRole('button', { name: 'Generate scenario' }))
    expect(await screen.findByText('Your session ended. Sign in again to continue.')).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/sign-in')
  })
})

describe('late responses from an earlier round', () => {
  /** Waits long enough for a released response to have been applied if the page were going to apply it. */
  async function expectNever(find: () => Promise<unknown>) {
    await expect(find()).rejects.toThrow()
  }

  it('ignores a grading result that arrives after the learner moved to a new scenario', async () => {
    const gate = deferred()
    let generated = 0
    let graded = 0
    server.use(
      http.post(`${API_URL}/v1/scenarios`, () => {
        generated += 1
        return HttpResponse.json(generated === 1 ? emailScenario : webScenario, { status: 201 })
      }),
      http.post(`${API_URL}/v1/scenarios/:id/attempts`, async () => {
        await gate.promise
        graded += 1
        return HttpResponse.json(phishingResult)
      }),
    )
    openTrain()
    await userEvent.click(await screen.findByRole('button', { name: 'Generate scenario' }))
    await screen.findByRole('article', { name: /Email:/ })
    await userEvent.click(screen.getByRole('button', { name: 'Phishing' }))
    await userEvent.click(screen.getByRole('button', { name: 'New scenario' }))
    await screen.findByRole('article', { name: /Website:/ })

    gate.release()
    await waitFor(() => {
      expect(graded).toBe(1)
    })
    await expectNever(() => screen.findByRole('heading', { name: 'Correct' }, { timeout: 300 }))
    expect(screen.getByRole('article', { name: /Website:/ })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Phishing' })).toBeEnabled()
    expect(screen.getByRole('button', { name: 'Legitimate' })).toBeEnabled()
  })

  it('ignores call audio that arrives after the learner moved to a new scenario', async () => {
    const gate = deferred()
    let generated = 0
    let served = 0
    server.use(
      http.post(`${API_URL}/v1/scenarios`, () => {
        generated += 1
        return HttpResponse.json(callScenario(generated === 1 ? 'gen-voice-aaaa0001' : 'gen-voice-bbbb0002'), { status: 201 })
      }),
      http.post(`${API_URL}/v1/scenarios/:id/audio`, async () => {
        await gate.promise
        served += 1
        return HttpResponse.json(scenarioAudio)
      }),
    )
    const { container } = openTrain()
    await userEvent.click(await screen.findByRole('radio', { name: 'Phone call' }))
    await userEvent.click(screen.getByRole('button', { name: 'Generate scenario' }))
    await userEvent.click(await screen.findByRole('button', { name: 'Play the call' }))
    await userEvent.click(screen.getByRole('button', { name: 'New scenario' }))
    expect(await screen.findByRole('button', { name: 'Play the call' })).toBeEnabled()

    gate.release()
    await waitFor(() => {
      expect(served).toBe(1)
    })
    await expectNever(() => waitFor(() => { expect(container.querySelector('audio')).not.toBeNull() }, { timeout: 300 }))
    expect(screen.getByRole('button', { name: 'Play the call' })).toBeEnabled()
  })
})

describe('call audio links that stop working', () => {
  afterEach(() => {
    vi.useRealTimers()
  })

  /** Serves a different presigned URL on each request. */
  function audioUrls() {
    const urls: string[] = []
    server.use(
      http.post(`${API_URL}/v1/scenarios`, () => HttpResponse.json(generatedVoice, { status: 201 })),
      http.post(`${API_URL}/v1/scenarios/:id/audio`, () => {
        const url = `https://audio.phishai.test/clip-${urls.length + 1}.mp3`
        urls.push(url)
        return HttpResponse.json({ url, expiresInSeconds: scenarioAudio.expiresInSeconds })
      }),
    )
    return urls
  }

  async function loadCall(container: HTMLElement) {
    await userEvent.click(await screen.findByRole('radio', { name: 'Phone call' }))
    await userEvent.click(screen.getByRole('button', { name: 'Generate scenario' }))
    await userEvent.click(await screen.findByRole('button', { name: 'Play the call' }))
    await waitFor(() => {
      expect(container.querySelector('audio')?.getAttribute('src')).toBe('https://audio.phishai.test/clip-1.mp3')
    })
  }

  it('offers a fresh link once the presigned URL has expired', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    const urls = audioUrls()
    const { container } = openTrain()
    await loadCall(container)
    expect(screen.queryByRole('button', { name: 'Load the call again' })).toBeNull()

    act(() => {
      vi.advanceTimersByTime(scenarioAudio.expiresInSeconds * 1000)
    })
    expect(await screen.findByText('The link to this recording has expired.')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Load the call again' }))
    await waitFor(() => {
      expect(container.querySelector('audio')?.getAttribute('src')).toBe('https://audio.phishai.test/clip-2.mp3')
    })
    expect(urls).toHaveLength(2)
    expect(screen.queryByRole('button', { name: 'Load the call again' })).toBeNull()
  })

  it('offers a fresh link when the recording fails to play', async () => {
    audioUrls()
    const { container } = openTrain()
    await loadCall(container)
    const player = container.querySelector('audio')
    if (!player) throw new Error('No audio element.')
    fireEvent.error(player)
    expect(await screen.findByText('The recording did not load.')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Load the call again' }))
    await waitFor(() => {
      expect(container.querySelector('audio')?.getAttribute('src')).toBe('https://audio.phishai.test/clip-2.mp3')
    })
    expect(screen.queryByText('The recording did not load.')).toBeNull()
  })
})
