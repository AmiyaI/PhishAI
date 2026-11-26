// The recording of a call, fetched on request, for the two kinds of call the site plays: a
// learner's own generated scenario (POST /v1/scenarios/{id}/audio) and an item served from
// the practice pool (POST /v1/practice-pool/items/{id}/audio). Both go through useCallAudio
// and CallAudioButton, so what holds for one holds for the other; these tests pin it for each.
import { QueryClientProvider } from '@tanstack/react-query'
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { HttpResponse, http } from 'msw/http'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { createQueryClient } from '../app/queryClient.ts'
import { ApiError, createApiClient } from '../api/client.ts'
import type { Scenario, ScenarioAudio } from '../api/types.ts'
import { AuthContext } from '../auth/useAuth.ts'
import { deferred } from '../test/deferred.ts'
import { TEST_USER, createFakeAuth } from '../test/fakeAuth.ts'
import { API_URL, callScenario, scenarioAudio } from '../test/fixtures.ts'
import { TEST_ACCESS_TOKEN, gatewayError, problem, quotaExceeded, server } from '../test/server.ts'
import { CallAudioButton } from './CallAudioButton.tsx'
import { ScenarioView } from './ScenarioView.tsx'

const SESSION = { userId: TEST_USER.userId }
import { useCallAudio } from './useCallAudio.ts'

type Fetch = (scenarioId: string) => Promise<ScenarioAudio>

/** The learner's own generated scenario: the contract's POST /v1/scenarios/{scenarioId}/audio, answered as the client would. */
const ownScenarioAudio: Fetch = async (scenarioId) => {
  const response = await fetch(`${API_URL}/v1/scenarios/${scenarioId}/audio`, { method: 'POST' })
  const body: unknown = await response.json()
  if (!response.ok) {
    const retryAfter = Number(response.headers.get('Retry-After'))
    throw new ApiError(response.status, { problem: body as ApiError['problem'] & object, retryAfterSeconds: Number.isFinite(retryAfter) && retryAfter > 0 ? retryAfter : null })
  }
  return body as ScenarioAudio
}

const pooledItemAudio: Fetch = (itemId) =>
  createApiClient({ baseUrl: API_URL, getAccessToken: () => Promise.resolve(TEST_ACCESS_TOKEN), currentSession: () => SESSION, onUnauthorized: () => undefined, onAccountMismatch: () => undefined })
    .bindTo(SESSION)
    .createPoolItemAudio(itemId)

const SOURCES = [
  { name: 'a learner’s own scenario', fetchAudio: ownScenarioAudio, id: 'gen-voice-41c9e2', route: '/v1/scenarios/:id/audio' },
  { name: 'a pooled item', fetchAudio: pooledItemAudio, id: 'pool-voice-0009', route: '/v1/practice-pool/items/:id/audio' },
] as const

function Harness({ scenario, fetchAudio }: { scenario: Scenario; fetchAudio: Fetch }) {
  const audio = useCallAudio(scenario, fetchAudio)
  return (
    <>
      <ScenarioView scenario={scenario} evidence={[]} audioUrl={audio.url} onAudioError={audio.failed} audioRef={audio.playerRef} />
      <CallAudioButton audio={audio} />
      <button type="button">Elsewhere</button>
    </>
  )
}

function renderCall(scenario: Scenario, fetchAudio: Fetch) {
  const auth = createFakeAuth({ signedIn: true })
  const value = { state: { status: 'signed-in' as const, user: TEST_USER }, service: auth, refresh: () => Promise.resolve(), signOut: () => Promise.resolve(), expireSession: () => undefined, session: SESSION, currentSession: () => SESSION, sessionMayHaveChanged: () => undefined }
  const queryClient = createQueryClient({ retry: false })
  const tree = (current: Scenario) => (
    <QueryClientProvider client={queryClient}>
      <AuthContext value={value}>
        <Harness scenario={current} fetchAudio={fetchAudio} />
      </AuthContext>
    </QueryClientProvider>
  )
  const view = render(tree(scenario))
  return { ...view, show: (next: Scenario) => { view.rerender(tree(next)) } }
}

const audioElement = (container: HTMLElement) => container.querySelector('audio')

describe.each(SOURCES)('call audio for $name', ({ fetchAudio, id, route }) => {
  afterEach(() => {
    vi.useRealTimers()
  })

  /** Serves a different presigned URL on each request. */
  function audioUrls() {
    const urls: string[] = []
    server.use(
      http.post(`${API_URL}${route}`, () => {
        const url = `https://audio.phishai.test/clip-${String(urls.length + 1)}.mp3`
        urls.push(url)
        return HttpResponse.json({ url, expiresInSeconds: scenarioAudio.expiresInSeconds })
      }),
    )
    return urls
  }

  async function loadCall(container: HTMLElement) {
    await userEvent.click(await screen.findByRole('button', { name: 'Play the call' }))
    await waitFor(() => {
      expect(audioElement(container)?.getAttribute('src')).toBe('https://audio.phishai.test/clip-1.mp3')
    })
  }

  it('fetches the recording only when asked', async () => {
    audioUrls()
    const { container } = renderCall(callScenario(id), fetchAudio)
    expect(audioElement(container)).toBeNull()
    await loadCall(container)
  })

  it('moves focus to the player that replaces the button, so it is not lost', async () => {
    audioUrls()
    const { container } = renderCall(callScenario(id), fetchAudio)
    const button = await screen.findByRole('button', { name: 'Play the call' })
    button.focus()
    await userEvent.click(button)
    await waitFor(() => {
      expect(audioElement(container)).not.toBeNull()
    })
    expect(screen.getByRole('group', { name: 'Call recording' })).toHaveFocus()
  })

  it('leaves focus where the learner moved it while the recording loaded', async () => {
    const gate = deferred()
    server.use(
      http.post(`${API_URL}${route}`, async () => {
        await gate.promise
        return HttpResponse.json(scenarioAudio)
      }),
    )
    const { container } = renderCall(callScenario(id), fetchAudio)
    await userEvent.click(await screen.findByRole('button', { name: 'Play the call' }))
    await screen.findByRole('button', { name: 'Loading the call' })
    const elsewhere = screen.getByRole('button', { name: 'Elsewhere' })
    elsewhere.focus()
    gate.release()
    await waitFor(() => {
      expect(audioElement(container)).not.toBeNull()
    })
    await new Promise((resolve) => setTimeout(resolve, 50))
    expect(document.activeElement).toBe(elsewhere)
  })

  it('leaves focus where it was when the learner left it and came back while the recording loaded', async () => {
    const gate = deferred()
    server.use(
      http.post(`${API_URL}${route}`, async () => {
        await gate.promise
        return HttpResponse.json(scenarioAudio)
      }),
    )
    const { container } = renderCall(callScenario(id), fetchAudio)
    const button = await screen.findByRole('button', { name: 'Play the call' })
    // Asked for without moving focus (a switch or a screen reader's activation): focus stays where it was.
    const elsewhere = screen.getByRole('button', { name: 'Elsewhere' })
    elsewhere.focus()
    button.click()
    await screen.findByRole('button', { name: 'Loading the call' })
    // The learner goes somewhere else (as to Skip to content) and comes back.
    const away = document.createElement('button')
    document.body.append(away)
    away.focus()
    elsewhere.focus()
    gate.release()
    await waitFor(() => {
      expect(audioElement(container)).not.toBeNull()
    })
    await new Promise((resolve) => setTimeout(resolve, 50))
    expect(document.activeElement).toBe(elsewhere)
    away.remove()
  })

  it.each([
    ['left the window', false],
    ['left the window and came back to the same control', true],
  ])('leaves focus where it is when the learner %s while the recording loaded, and announces the recording instead', async (_, cameBack) => {
    const gate = deferred()
    server.use(
      http.post(`${API_URL}${route}`, async () => {
        await gate.promise
        return HttpResponse.json(scenarioAudio)
      }),
    )
    const { container } = renderCall(callScenario(id), fetchAudio)
    const button = await screen.findByRole('button', { name: 'Play the call' })
    button.focus()
    await userEvent.click(button)
    await screen.findByRole('button', { name: 'Loading the call' })
    window.dispatchEvent(new FocusEvent('blur'))
    if (cameBack) button.dispatchEvent(new FocusEvent('focusin', { bubbles: true }))
    gate.release()
    await waitFor(() => {
      expect(audioElement(container)).not.toBeNull()
    })
    await new Promise((resolve) => setTimeout(resolve, 50))
    expect(screen.getByRole('group', { name: 'Call recording' })).not.toHaveFocus()
    expect(screen.getByText('The recording of the call is ready to play, above the transcript.')).toBeInTheDocument()
  })

  it('says nothing extra when the player took focus', async () => {
    audioUrls()
    const { container } = renderCall(callScenario(id), fetchAudio)
    const button = await screen.findByRole('button', { name: 'Play the call' })
    button.focus()
    await userEvent.click(button)
    await waitFor(() => {
      expect(audioElement(container)).not.toBeNull()
    })
    expect(screen.getByRole('group', { name: 'Call recording' })).toHaveFocus()
    expect(screen.queryByText('The recording of the call is ready to play, above the transcript.')).toBeNull()
  })

  it('offers a fresh link once the presigned URL has expired', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    const urls = audioUrls()
    const { container } = renderCall(callScenario(id), fetchAudio)
    await loadCall(container)
    expect(screen.queryByRole('button', { name: 'Load the call again' })).toBeNull()

    act(() => {
      vi.advanceTimersByTime(scenarioAudio.expiresInSeconds * 1000)
    })
    expect(await screen.findByText('The link to this recording has expired.')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Load the call again' }))
    await waitFor(() => {
      expect(audioElement(container)?.getAttribute('src')).toBe('https://audio.phishai.test/clip-2.mp3')
    })
    expect(urls).toHaveLength(2)
    expect(screen.queryByRole('button', { name: 'Load the call again' })).toBeNull()
  })

  it('offers a fresh link when the recording fails to play', async () => {
    audioUrls()
    const { container } = renderCall(callScenario(id), fetchAudio)
    await loadCall(container)
    const player = audioElement(container)
    if (!player) throw new Error('No audio element.')
    fireEvent.error(player)
    expect(await screen.findByText('The recording did not load.')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Load the call again' }))
    await waitFor(() => {
      expect(audioElement(container)?.getAttribute('src')).toBe('https://audio.phishai.test/clip-2.mp3')
    })
    expect(screen.queryByText('The recording did not load.')).toBeNull()
  })

  it('ignores a recording that arrives after the learner moved to another call', async () => {
    const gate = deferred()
    let served = 0
    server.use(
      http.post(`${API_URL}${route}`, async () => {
        await gate.promise
        served += 1
        return HttpResponse.json(scenarioAudio)
      }),
    )
    const { container, show } = renderCall(callScenario(id), fetchAudio)
    await userEvent.click(await screen.findByRole('button', { name: 'Play the call' }))
    expect(screen.getByRole('button', { name: 'Loading the call' })).toHaveAttribute('aria-disabled', 'true')

    show(callScenario(`${id}-next`))
    expect(await screen.findByRole('button', { name: 'Play the call' })).toBeEnabled()
    gate.release()
    await waitFor(() => {
      expect(served).toBe(1)
    })
    await new Promise((resolve) => setTimeout(resolve, 150))
    expect(audioElement(container)).toBeNull()
    expect(screen.getByRole('button', { name: 'Play the call' })).toBeEnabled()
  })

  it('does not keep the recording of one call for the next', async () => {
    audioUrls()
    const { container, show } = renderCall(callScenario(id), fetchAudio)
    await loadCall(container)
    show(callScenario(`${id}-next`))
    expect(audioElement(container)).toBeNull()
    expect(await screen.findByRole('button', { name: 'Play the call' })).toBeEnabled()
  })

  it.each([
    ['not a voice scenario (409)', () => problem(409, 'conflict'), 'This scenario has no call audio. Read the transcript instead.'],
    ['it is gone (404)', () => problem(404, 'not_found'), 'This call is no longer available. Read the transcript instead.'],
    ['synthesis failed (502)', () => problem(502, 'upstream_error'), 'The call audio could not be made this time. Read the transcript, or try again.'],
    ['the gateway failed (500)', () => gatewayError(500, 'Internal Server Error'), 'The call audio did not load. Try again.'],
    ['the audio quota is used up (429)', () => quotaExceeded(undefined, { kind: 'audio', scope: 'user' }), 'You have used today’s call audio. Read the transcript instead.'],
    ['everyone’s audio quota is used up (429)', () => quotaExceeded(undefined, { kind: 'audio', scope: 'global' }), 'Call audio has reached today’s limit for everyone. Read the transcript instead.'],
  ])('explains when the audio is not available: %s', async (_, respond, message) => {
    server.use(http.post(`${API_URL}${route}`, respond))
    renderCall(callScenario(id), fetchAudio)
    await userEvent.click(await screen.findByRole('button', { name: 'Play the call' }))
    expect(await screen.findByRole('alert')).toHaveTextContent(message)
    // The learner can try again, and no player was left behind.
    expect(screen.getByRole('button', { name: 'Play the call' })).toBeEnabled()
  })

  it('names when the daily audio limit resets', async () => {
    server.use(http.post(`${API_URL}${route}`, () => quotaExceeded(undefined, { kind: 'audio', scope: 'user' })))
    renderCall(callScenario(id), fetchAudio)
    await userEvent.click(await screen.findByRole('button', { name: 'Play the call' }))
    expect(await screen.findByRole('alert')).toHaveTextContent(/It resets in 3 hours and 12 minutes, at/)
  })

  it('takes a new request after a failed one', async () => {
    let calls = 0
    server.use(
      http.post(`${API_URL}${route}`, () => {
        calls += 1
        return calls === 1 ? problem(502, 'upstream_error') : HttpResponse.json(scenarioAudio)
      }),
    )
    const { container } = renderCall(callScenario(id), fetchAudio)
    await userEvent.click(await screen.findByRole('button', { name: 'Play the call' }))
    await screen.findByRole('alert')
    await userEvent.click(screen.getByRole('button', { name: 'Play the call' }))
    await waitFor(() => {
      expect(audioElement(container)?.getAttribute('src')).toBe(scenarioAudio.url)
    })
    expect(screen.queryByRole('alert')).toBeNull()
  })
})

describe('call audio that is already on the scenario', () => {
  it('offers no button when a call carries its own recording', () => {
    const { container } = renderCall(callScenario('demo-voice-0001', 'https://audio.phishai.test/own.mp3'), pooledItemAudio)
    expect(screen.queryByRole('button', { name: 'Play the call' })).toBeNull()
    expect(audioElement(container)?.getAttribute('src')).toBe('https://audio.phishai.test/own.mp3')
  })
})
