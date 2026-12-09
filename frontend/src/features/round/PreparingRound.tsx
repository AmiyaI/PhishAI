import { useQueryClient } from '@tanstack/react-query'
import { useCallback, useEffect, useReducer, useRef, useState } from 'react'
import { Link } from 'react-router'
import { describeDailyReset } from '../../api/resetTime.ts'
import { ApiError, SessionChangedError } from '../../api/client.ts'
import { describeError, quotaResetMessage, type ErrorCopy } from '../../api/errorMessage.ts'
import type { Practice, Progression } from '../../api/types.ts'
import { queryKeys } from '../../api/queryKeys.ts'
import { useApi } from '../../api/useApi.ts'
import { ReadInterruptedError, useSessionGuard } from '../../api/useSessionMutation.ts'
import { useSignedInUser } from '../../auth/useAuth.ts'
import { ErrorMessage } from '../../components/ErrorMessage.tsx'
import type { FocusClaim } from '../../components/focusHandoff.ts'
import { useFocusHandoff } from '../../components/useFocusHandoff.ts'
import { useProgressionChanged } from '../../progression/queries.ts'
import { OtherWays } from './OtherWays.tsx'
import { fillEvent, fillProgress, fillReducer, startFilling } from './poolFill.ts'

const FILL_ERRORS: ErrorCopy = {
  code: {
    upstream_error: 'The AI service could not write a message this time.',
    content_blocked: 'The safety filter stopped a message while it was written.',
  },
  fallback: 'A new message could not be written this time.',
}

type Props = {
  practice: Practice
  /** The claim of the start that found the pool short, retained by the page across it. */
  claim: FocusClaim
  /** Enough scenarios exist: start the round. */
  onReady: () => void
  /** Nothing new is left to write for this learner. */
  /** No practice is left; `practice` is what the API said with it (when practice returns), if it said. */
  onOutOfPractice: (practice: Practice | null) => void
}

/**
 * "Preparing your round": writes the new scenarios this learner's next round needs, one
 * request at a time, within today's limits, and starts the round the moment it can.
 * Progress is the server's own count. It never spins: every stop says why and what to do.
 */
export function PreparingRound({ practice, claim, onReady, onOutOfPractice }: Props) {
  const api = useApi()
  const queryClient = useQueryClient()
  const { userId } = useSignedInUser()
  const changed = useProgressionChanged()
  const [state, dispatch] = useReducer(fillReducer, practice, (initial) => startFilling(initial.itemsNeeded, initial.fillsAvailable))
  const inFlight = useRef(false)
  const rechecking = useRef(false)
  const sameSession = useSessionGuard()
  /**
   * The practice block from a progression read that STARTED after what it follows (a fill): any
   * progression request already in flight was sent before the write and can carry the count from
   * before it, so it is cancelled, and only a newer successful update is an answer (the safeguards
   * `useSessionMutation` reads with). Never a read joined to an older request: that could say a
   * round is still short (a second paid fill) or ready when it is not.
   */
  const readPractice = useCallback(async (): Promise<Practice> => {
    const key = queryKeys.progression(userId)
    await queryClient.cancelQueries({ queryKey: key })
    const before = queryClient.getQueryState(key)?.dataUpdateCount ?? 0
    await queryClient.query({ queryKey: key, queryFn: () => api.getProgression(), staleTime: 0 })
    if (!sameSession()) throw new SessionChangedError('The session ended while the pool was being checked.')
    const read = queryClient.getQueryState<Progression>(key)
    if (read?.status !== 'success' || read.data === undefined || read.dataUpdateCount <= before) throw new ReadInterruptedError('The read was cancelled before it answered.')
    return read.data.practice
  }, [api, queryClient, sameSession, userId])
  const [checking, setChecking] = useState(false)
  const alive = useRef(true)

  // Whatever led here is gone: focus the screen's heading, unless the learner moved focus or
  // pressed anything else while the start was on its way; then the screen is announced instead.
  const { ref: heading, said: arrived } = useFocusHandoff<HTMLHeadingElement>(claim, 'Preparing your round.', 'preparing')

  useEffect(() => {
    alive.current = true
    return () => {
      alive.current = false
    }
  }, [])

  // One fill at a time, while filling.
  useEffect(() => {
    if (state.status !== 'filling' || inFlight.current) return
    inFlight.current = true
    void (async () => {
      try {
        await api.addPracticePoolItem()
      } catch (error) {
        inFlight.current = false
        if (alive.current) dispatch(fillEvent(error, Date.now()))
        return
      }
      // Written to the shared pool whether or not this page is still open. What is still needed
      // is read from the server after each fill, never taken from the fill's own answer, which
      // can lag after a fully wrong round: the read is also what Home and Progress now show.
      try {
        const practice = await readPractice()
        inFlight.current = false
        if (alive.current) dispatch({ type: 'filled', itemsNeeded: practice.itemsNeeded, fillsAvailable: practice.fillsAvailable })
      } catch (error) {
        inFlight.current = false
        changed()
        // A count that cannot be checked is not gone on from: stop, and read it again when asked.
        if (alive.current) dispatch({ type: 'unread', error })
      }
    })()
  }, [api, changed, readPractice, state.status, state.made, state.busy])

  // A busy answer is waited out for its Retry-After.
  useEffect(() => {
    if (state.status !== 'waiting' || state.retryAt === null) return
    const timer = setTimeout(
      () => {
        dispatch({ type: 'resume' })
      },
      Math.max(0, state.retryAt - Date.now()),
    )
    return () => {
      clearTimeout(timer)
    }
  }, [state.status, state.retryAt])

  // Each outcome is reported once, however often the parent re-renders with new callbacks.
  const reported = useRef(false)
  useEffect(() => {
    if (reported.current) return
    if (state.status === 'ready') {
      reported.current = true
      onReady()
    } else if (state.stop === 'out-of-practice') {
      reported.current = true
      onOutOfPractice(state.error instanceof ApiError ? state.error.practice : null)
    }
  }, [state.status, state.stop, state.error, onReady, onOutOfPractice])

  const { done, total } = fillProgress(state)
  const working = state.status === 'filling' || state.status === 'waiting' || state.status === 'ready'
  const retry = () => {
    dispatch({ type: 'retry', itemsNeeded: state.itemsNeeded, fillsAvailable: state.fillsLeft })
  }
  // After a read that failed: read what is still needed again before writing anything more.
  const recheck = () => {
    // One read at a time: the button is disabled while it runs, and a second press that still gets through (a ref is set before any render) is ignored.
    if (rechecking.current) return
    rechecking.current = true
    setChecking(true)
    void (async () => {
      try {
        const practice = await readPractice()
        if (alive.current) dispatch({ type: 'checked', itemsNeeded: practice.itemsNeeded, fillsAvailable: practice.fillsAvailable })
      } catch (error) {
        if (alive.current) dispatch({ type: 'unread', error })
      } finally {
        rechecking.current = false
        if (alive.current) setChecking(false)
      }
    })()
  }

  return (
    <section aria-labelledby="preparing-heading" className="flex flex-col items-start gap-6 rounded-2xl border border-line bg-surface p-6 sm:p-8">
      <title>Preparing your round · PhishAI</title>
      <p className="sr-only" role="status" aria-live="polite">
        {arrived}
      </p>
      <div className="flex flex-col gap-3">
        <h1 data-focus-handoff id="preparing-heading" ref={heading} tabIndex={-1} className="heading-5 focus:outline-none">
          {working ? 'Preparing your round' : 'Your round is not ready yet'}
        </h1>
        <p className="body-3 max-w-[680px] text-pretty text-ink-muted">
          Rounds only use messages you have not seen, so a few new ones are being written for you. Each takes 10 to 30 seconds. You can leave this page; anything already written is kept.
        </p>
      </div>

      <div className="flex w-full max-w-md flex-col gap-2">
        {/* While a message is being written the track breathes like a loading placeholder (and holds still with motion off), so a 30 second wait never looks stalled. */}
        <div aria-hidden className={`h-2 w-full overflow-hidden rounded-full bg-surface-3 ${state.status === 'filling' ? 'skeleton' : ''}`}>
          <div
            className="h-full w-full origin-left rounded-full bg-accent transition-transform duration-500 ease-base"
            style={{ transform: `scaleX(${String(total === 0 ? 1 : done / total)})` }}
          />
        </div>
        <p role="status" aria-live="polite" className="caption-1 text-ink-muted tabular-nums">
          {state.status === 'ready'
            ? 'Ready. Starting your round.'
            : state.status === 'waiting'
              ? `${String(done)} of ${String(total)} ready. PhishAI is busy, so it tries again in a moment.`
              : working
                ? `${String(done)} of ${String(total)} ready. Writing the next one.`
                : `${String(done)} of ${String(total)} ready.`}
        </p>
      </div>

      {state.stop === 'quota' && (
        <>
          <ErrorMessage
            error={{
              message: `Today’s limit for writing new messages is reached. ${quotaResetMessage(state.error) ?? describeDailyReset()}`,
              reference: state.error instanceof ApiError ? (state.error.requestId ?? null) : null,
            }}
          />
          <OtherWays />
        </>
      )}
      {state.stop === 'limit' && (
        <>
          <p className="body-5">Today’s limit for writing new messages is used up. {describeDailyReset()}</p>
          <OtherWays />
        </>
      )}
      {state.stop === 'busy' && (
        <ErrorMessage
          error={{ message: 'PhishAI stayed busy, so preparing stopped. Nothing was lost. Try again in a minute.', reference: null }}
          action={
            <button type="button" className="btn btn-secondary btn-sm" onClick={retry}>
              Try again
            </button>
          }
        />
      )}
      {state.stop === 'unread' && (
        <ErrorMessage
          error={{ message: 'A new message was written, but PhishAI could not check how many more are needed. Nothing was lost.', reference: state.error instanceof ApiError ? (state.error.requestId ?? null) : null }}
          action={
            <button type="button" className="btn btn-secondary btn-sm" disabled={checking} aria-busy={checking} onClick={recheck}>
              Try again
            </button>
          }
        />
      )}
      {state.stop === 'failed' && (
        <ErrorMessage
          error={(() => {
            const description = describeError(state.error, FILL_ERRORS)
            return { ...description, message: `${description.message} Nothing was lost.` }
          })()}
          action={
            <button type="button" className="btn btn-secondary btn-sm" onClick={retry}>
              Try again
            </button>
          }
        />
      )}
      {working && (
        <Link to="/app" className="btn btn-ghost btn-sm -ms-3">
          Back to Home
        </Link>
      )}
    </section>
  )
}
