import { useEffect, useRef, useState, type RefObject } from 'react'
import type { Scenario, ScenarioAudio } from '../api/types.ts'
import { handOffFocus } from '../components/focusHandoff.ts'
import { useScopedMutation } from '../api/useScopedMutation.ts'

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
}

/**
 * The recording of a call scenario, fetched only when the learner asks for it, so no one
 * pays for audio they will not play. The link is presigned and short lived: at its expiry,
 * or when the player cannot load it, a fresh one is offered rather than a player that fails.
 * Everything belongs to the scenario on screen; a response for another one is dropped.
 */
export function useCallAudio(scenario: Scenario | undefined, fetchAudio: (scenarioId: string) => Promise<ScenarioAudio>): CallAudio {
  const [clip, setClip] = useState<Clip | null>(null)
  const playerRef = useRef<HTMLDivElement>(null)
  /**
   * Where focus was when the learner pressed the button (undefined: nothing asked). The player
   * that replaces it takes focus when the link arrives, unless the learner moved focus elsewhere meanwhile.
   */
  const asked = useRef<Element | null | undefined>(undefined)
  const scenarioId = scenario?.id ?? ''
  const current = clip?.scenarioId === scenarioId ? clip : null

  const request = useScopedMutation({
    scope: scenarioId,
    mutationFn: (id: string) => fetchAudio(id),
    onSuccess: ({ url, expiresInSeconds }, id) => {
      setClip({ scenarioId: id, url, expiresAt: Date.now() + expiresInSeconds * 1000, stale: null })
    },
  })

  const live = current?.stale === null ? current : null
  const liveUrl = live?.url
  useEffect(() => {
    if (liveUrl && asked.current !== undefined) {
      const origin = asked.current
      asked.current = undefined
      handOffFocus(playerRef.current, origin)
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
        asked.current = document.activeElement
        request.mutate(scenarioId)
      }
    },
    playerRef,
    failed: () => {
      setClip((value) => (value?.scenarioId === scenarioId && value.stale === null ? { ...value, stale: 'failed' } : value))
    },
  }
}
