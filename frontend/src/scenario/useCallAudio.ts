import { useEffect, useLayoutEffect, useRef, useState, type RefObject } from 'react'
import type { Scenario, ScenarioAudio } from '../api/types.ts'
import { claimFocus, handOffFocus, type FocusClaim } from '../components/focusHandoff.ts'
import { useScopedMutation } from '../api/useScopedMutation.ts'
import type { SessionScope } from '../api/useSessionMutation.ts'

/** A presigned recording link, and whether it can still be played. */
type Clip = {
  scenarioId: string
  url: string
  /** Epoch milliseconds when the presigned URL stops working. */
  expiresAt: number
  /** Why a new link is needed: it expired, or the player could not load it (a 403 once its signature lapsed). */
  stale: 'expired' | 'failed' | null
}

export type CallAudio = {
  /** A call whose recording is fetched on request (pooled items carry no audioUrl). */
  fetches: boolean
  /** No playable link yet, or the last one went stale: offer to load it. */
  needed: boolean
  url: string | undefined
  stale: Clip['stale']
  pending: boolean
  error: unknown
  load: () => void
  /** The region holding the player the loaded link plays in: focus moves to it when the learner asked for the link, since the button that asked is gone. */
  playerRef: RefObject<HTMLDivElement | null>
  /** The player could not load the link. */
  failed: () => void
  /**
   * What the polite status beside the button says: that the recording is ready, when its player
   * did not take focus because the learner may have moved on (focusHandoff.ts). Empty otherwise.
   */
  announcement: string
}

export const RECORDING_READY = 'The recording of the call is ready to play, above the transcript.'

/**
 * The recording of a call scenario, fetched only when the learner asks for it, so no one
 * pays for audio they will not play. The link is presigned and short lived: at its expiry,
 * or when the player cannot load it, a fresh one is offered rather than a player that fails.
 * Everything belongs to the scenario on screen; a response for another one is dropped.
 */
export function useCallAudio(scenario: Scenario | undefined, fetchAudio: (scenarioId: string, session: SessionScope) => Promise<ScenarioAudio>): CallAudio {
  const [clip, setClip] = useState<Clip | null>(null)
  const playerRef = useRef<HTMLDivElement>(null)
  /**
   * When the learner asked for the recording (undefined: nothing asked). The player that
   * replaces the button takes focus when the link arrives, unless the learner made any focus
   * change meanwhile, even one back to where they were.
   */
  const asked = useRef<FocusClaim | undefined>(undefined)
  const scenarioId = scenario?.id ?? ''
  const current = clip?.scenarioId === scenarioId ? clip : null

  const request = useScopedMutation({
    scope: scenarioId,
    mutationFn: (id: string, session) => fetchAudio(id, session),
    onSuccess: ({ url, expiresInSeconds }, id) => {
      setClip({ scenarioId: id, url, expiresAt: Date.now() + expiresInSeconds * 1000, stale: null })
    },
  })

  const live = current?.stale === null ? current : null
  const liveUrl = live?.url
  /** The link the announcement is about, so it never outlives its recording or its scenario. */
  const [announcedFor, setAnnouncedFor] = useState<string | null>(null)
  useLayoutEffect(() => {
    if (liveUrl && asked.current !== undefined) {
      const claim = asked.current
      asked.current = undefined
      setAnnouncedFor(handOffFocus(playerRef.current, claim) ? null : liveUrl)
    }
  }, [liveUrl])
  useEffect(() => {
    if (!live) return
    const timer = setTimeout(
      () => {
        setClip((value) => (value?.url === live.url && value.stale === null ? { ...value, stale: 'expired' } : value))
      },
      Math.max(0, live.expiresAt - Date.now()),
    )
    return () => {
      clearTimeout(timer)
    }
  }, [live])

  const fetches = scenario?.type === 'voice' && !scenario.content.audioUrl
  return {
    fetches,
    needed: fetches && current?.stale !== null,
    url: current?.stale === null ? current.url : undefined,
    stale: current?.stale ?? null,
    pending: request.isPending,
    error: request.isError ? request.error : null,
    load: () => {
      if (scenarioId && !request.isPending) {
        asked.current = claimFocus()
        request.mutate(scenarioId)
      }
    },
    playerRef,
    announcement: liveUrl !== undefined && announcedFor === liveUrl ? RECORDING_READY : '',
    failed: () => {
      setClip((value) => (value?.scenarioId === scenarioId && value.stale === null ? { ...value, stale: 'failed' } : value))
    },
  }
}
