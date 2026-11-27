import { ArrowRightIcon, TimerIcon } from '@phosphor-icons/react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useEffectEvent, useLayoutEffect, useRef, useState, type ReactNode } from 'react'
import { Link, useLocation, useNavigate } from 'react-router'
import { ApiError } from '../../api/client.ts'
import { describeError, type ErrorCopy } from '../../api/errorMessage.ts'
import { queryKeys } from '../../api/queryKeys.ts'
import type { Practice, Round, RoundSummary as Summary, Verdict } from '../../api/types.ts'
import { useApi } from '../../api/useApi.ts'
import { provesNothingRecorded, requestMayHaveActed, type Refusal } from '../../api/outcome.ts'
import { useSessionGuard, useSessionMutation } from '../../api/useSessionMutation.ts'
import { useVisitRead } from '../../api/useVisitRead.ts'
import { useScopedMutation } from '../../api/useScopedMutation.ts'
import { useSignedInUser } from '../../auth/useAuth.ts'
import { Announcer } from '../../components/Announcer.tsx'
import { MomentLedger } from '../../reward/MomentLedger.tsx'
import { useAnnouncement } from '../../components/announce.ts'
import { ErrorMessage } from '../../components/ErrorMessage.tsx'
import { claimArrival, claimFocus, handOffFocus, placeFocus, type FocusClaim } from '../../components/focusHandoff.ts'
import { useFocusHandoff } from '../../components/useFocusHandoff.ts'
import { practiceReturnsLine, roundClosesLine, roundLengthLine, score } from '../../progression/copy.ts'
import { forgetCompletedRound, recallCompletedRound, rememberCompletedRound } from '../../progression/lastRound.ts'
import { currentRoundQuery, useCurrentRound, useProgressionChanged } from '../../progression/queries.ts'
import { isSettled, roundEntry, settleRound } from '../../progression/roundEntry.ts'
import { ScenarioSkeleton } from '../../scenario/ScenarioSkeleton.tsx'
import { OtherWays } from './OtherWays.tsx'
import { PreparingRound } from './PreparingRound.tsx'
import { COMPLETE_ERRORS } from './copy.ts'
import { RoundPlayer } from './RoundPlayer.tsx'
import { RoundSummary } from './RoundSummary.tsx'
// The round's moments (styles/moments.css) arrive with the round's chunk, so the landing page never loads them.
import '../../styles/moments.css'
import { ANSWER_REFUSALS, answeredCount, browserTimeZone, newRoundId, nextPosition, roundFacts, roundView, startIdOutlives, withResult, type RoundView } from './roundState.ts'

const LOAD_ERRORS: ErrorCopy = { fallback: 'Your round did not load. Your answers are saved, so try again.' }
// A failure may come after the round started (startIdOutlives keeps its id), so it never
// says the round did not start: the retry sends the same id and gets that round.
const START_ERRORS: ErrorCopy = {
  fallback: 'PhishAI could not confirm that your round started. Try again in a moment: if it did, you get that round.',
}
const RESTORE_ERRORS: ErrorCopy = { fallback: 'The results of your last round did not load. They are saved, so try again.' }
/** completeRound's answer when no such round is recorded for this learner: the remembered id is of no use. */
const COMPLETION_MISSING: Refusal = { status: 404, codes: ['not_found'] }
/** A start that keeps finding the pool short after preparing gives up here rather than looping. */
const MAX_PREPARES = 3

/** A closed round's items, from its answers: every item of a completed round was answered. */
function itemsAnswered(summary: Summary): number {
  return score(summary.calibration).answered
}

/** Where the learner came from asked for a new round (Home's start button), as router state. */
type RoundIntent = { start?: boolean } | null

/** `claim`: of what led to the screen (RoundPage's `led`), for its focus. */
function Panel({ title, claim, children, icon }: { title: string; claim: FocusClaim; children: ReactNode; icon?: ReactNode }) {
  // The button that led here is gone: take focus to what this screen is, once per screen, unless the learner moved it or pressed anything else while it loaded; then it is announced.
  const { ref: heading, said: arrived } = useFocusHandoff<HTMLHeadingElement>(claim, `${title}.`, title)
  useAnnouncement(title, arrived)
  return (
    <section aria-labelledby="round-panel-heading" className="enter flex flex-col items-start gap-4 rounded-2xl border border-line bg-surface p-6 sm:p-8">
      <title>{`${title} · PhishAI`}</title>
      {icon}
      <h1 data-focus-handoff id="round-panel-heading" ref={heading} tabIndex={-1} className="heading-5 text-balance focus:outline-none">
        {title}
      </h1>
      {children}
    </section>
  )
}

function RoundSkeleton({ label, claim }: { label: string; claim: FocusClaim }) {
  const stage = useRef<HTMLDivElement>(null)
  // Whatever was pressed to get here (Next round, Start) is gone: keep focus on the page, not the body. The handoff keeps the claim, so what loads next for it may take focus on (focusHandoff.ts). The skeleton's own status says what is loading.
  const handOff = useEffectEvent(() => {
    handOffFocus(stage.current, claim)
  })
  useLayoutEffect(() => {
    handOff()
  }, [])
  return (
    <div ref={stage} tabIndex={-1} className="flex flex-col gap-4 focus:outline-none">
      <title>Round · PhishAI</title>
      <div aria-hidden className="flex flex-col gap-3">
        <div className="skeleton h-8 w-36 rounded-full" />
        <div className="skeleton h-7 w-44" />
        <div className="skeleton h-1.5 w-full rounded-full" />
      </div>
      <ScenarioSkeleton label={label} />
    </div>
  )
}

/**
 * The round being played, kept mounted while a later read of it failed: the error and its retry
 * show instead, and the player waits out of sight (hidden, inert, its recording paused), so the
 * recording it loaded and the place in it survive the retry. Focus that was in the player goes
 * to the error; after the retry it goes back to the message, unless the learner moved it.
 */
function RoundStage({ failure, claim, children }: { failure: ReactNode; claim: FocusClaim; children: ReactNode }) {
  const stage = useRef<HTMLDivElement>(null)
  const notice = useRef<HTMLDivElement>(null)
  const failed = failure !== null
  const wasFailed = useRef(failed)
  /** The message's heading, when it could not take focus back after the retry; said for that retry's claim only, never again after the next press. */
  const [back, setBack] = useState<{ claim: FocusClaim; heading: string } | null>(null)
  // After the retry (its press is `claim`), back to the message's heading; the player itself focuses it when it first shows.
  const handBack = useEffectEvent((region: HTMLElement) => {
    const heading = region.querySelector<HTMLElement>('h1')
    setBack(document.activeElement === heading || handOffFocus(heading, claim) ? null : { claim, heading: heading?.textContent ?? '' })
  })
  useAnnouncement(`back:${String(back?.claim.presses ?? 0)}:${String(back?.claim.moves ?? 0)}`, !failed && back?.claim === claim ? back.heading : '')
  useLayoutEffect(() => {
    const region = stage.current
    const recovered = wasFailed.current && !failed
    wasFailed.current = failed
    if (!region) return
    if (failed) {
      for (const audio of region.querySelectorAll('audio')) audio.pause()
      const heading = notice.current?.querySelector<HTMLElement>('h1')
      if (heading && region.contains(document.activeElement)) placeFocus(heading)
    } else if (recovered) {
      handBack(region)
    }
  }, [failed])
  return (
    <>
      {failed && <div ref={notice}>{failure}</div>}
      <div ref={stage} hidden={failed} inert={failed}>
        {children}
      </div>
    </>
  )
}

/**
 * A practice round: 8 items one at a time, graded by the server, then the summary. The
 * open round lives on the server, so it survives a reload and another device: this page
 * always asks for it first and resumes at its first unanswered item. Every start (asked for
 * by Home, the Start buttons, Next round, preparing) waits for that read to succeed
 * (roundEntry.ts), then reads the round again right before it is sent.
 */
export function RoundPage() {
  return (
    <Announcer>
      <MomentLedger>
        <RoundScreens />
      </MomentLedger>
    </Announcer>
  )
}

/** The round's screens, which replace each other below the page's one announcer. */
function RoundScreens() {
  const api = useApi()
  const { userId } = useSignedInUser()
  const queryClient = useQueryClient()
  const changed = useProgressionChanged()
  const location = useLocation()
  const navigate = useNavigate()
  const wantsStart = (location.state as RoundIntent)?.start === true
  const roundKey = queryKeys.currentRound(userId)

  const sameSession = useSessionGuard()
  const current = useCurrentRound()
  const [now, setNow] = useState(() => Date.now())
  // What the server said during this visit, never the cache of an earlier one, nor a cached
  // value standing in for a read that failed: another device may have started or answered a
  // round since, and a decision (resume, start) made on old data would abandon it.
  const entry = roundEntry(useVisitRead(current, roundKey), roundFacts, now)
  const round = entry.kind === 'open' || entry.kind === 'finished' || entry.kind === 'expired' ? entry.round : undefined

  const [position, setPosition] = useState<number | null>(null)
  /**
   * The summary on screen, and whether it celebrates. Only what this page knows for itself, at
   * once, and nothing kept anywhere: a summary celebrates when this page's own answer finished
   * the round (`finishedHere`) and its own completion request returned. An answer finished the
   * round when, as this page sent it, the round the server had last shown this page (its reads,
   * and its answers' own responses) had that item as its only unanswered one, and the server
   * recorded a verdict this page sent for it (a repeat returns the verdict recorded first, so a
   * retry after a lost response may return this page's earlier verdict: `sentLast`). Never
   * judged from the cache at the time the answer returns: a read since may hold answers other
   * pages gave. When in doubt, still. Any other is
   * shown still, complete from its first frame: one drawn again after a reload (also while the
   * completion was on its way), one reached by coming back to a completed round, one asked for
   * with See your results on a round found already answered, and a round a start closed. The
   * moment ledger (MomentLedger) plays each at most once on this page.
   *
   * What the page cannot know: whether its own request closed the round, because the API answers
   * a repeated completion exactly like the first (completeRound is idempotent), and an answer
   * that repeats the verdict recorded first exactly like a first answer. So a second tab or
   * device that also saw the last message as the only one left, answered it with the same
   * verdict and sent the completion celebrates too (the amounts are the same). Telling them apart needs the completion to say whether this request
   * closed the round, a contract change (tracked follow-up); RoundPage.test.tsx pins today's
   * behaviour.
   */
  const [shown, setShown] = useState<{ summary: Summary; itemCount: number; celebrate: boolean } | null>(null)
  /** The round this page's own answer finished (see above): its completion from here celebrates. One id, never more. */
  const finishedHere = useRef<string | null>(null)
  /**
   * The verdicts of this page's failed tries at the round's last open message, while it was the
   * only one left, whose outcome may still have been recorded (requestMayHaveActed: the response
   * was lost, unreadable or a 5xx the operation does not name as a refusal). The learner may then
   * try again with the other verdict, and the server returns the one it kept. That one is still
   * this page's own answer when one of these tries sent it, so the round finished here. A try the
   * server or the gateway definitely refused (a quota, a throttle, invalid input, a closed round),
   * or one never sent, is not kept: a verdict returned after it was another page's.
   */
  const sentLast = useRef<{ roundId: string; itemId: string; verdicts: Set<Verdict> } | null>(null)
  const [prepares, setPrepares] = useState(0)
  // Set when preparing found no practice left, with what the API said (when practice returns).
  const [outOfPractice, setOutOfPractice] = useState<{ practice: Practice | null } | null>(null)
  // One id per start the learner asked for, kept until the start has a definite outcome
  // (startIdOutlives): a retry (after preparing, or after a failure that may have started the
  // round) sends the same id, so the API returns that round instead of abandoning it for another.
  const startId = useRef<string | null>(null)
  /**
   * The claim of what led to the screen shown now, or to the one on its way, kept across the
   * wait for it (focusHandoff.ts): the press that asked for it (Start, See your results, Next,
   * an answer, Try again), or an arrival nothing here pressed for (this page loading, Home's
   * start, the round's timer). Every screen below hands focus on with it, never with a claim
   * taken when it arrives, so a press elsewhere meanwhile keeps focus where it was.
   */
  const [led, setLed] = useState<FocusClaim>(claimArrival)
  /** In a press handler: what it leads to takes focus for this press. */
  const pressed = () => {
    setLed(claimFocus())
  }

  const start = useSessionMutation({
    mutationFn: async (roundId: string, session) => {
      // A start is decided on a read made now, never on what this screen read before: a read
      // since may have failed, or another device opened a round. An older read still on its way
      // is dropped and the server asked again; a failure, or a read cancelled on its way (a sign
      // out, another account), stops the start with nothing sent, and an open or finished round
      // is gone to instead. Both steps are bound to the session the start began under.
      // What it does not close: a round another device opens after this read answered and
      // before the start arrives is still closed by the API, which closes an open round when a
      // start with another id arrives. The server-side precondition on the start (contract
      // 1.7.0, a tracked follow-up) closes that; RoundPage.test.tsx pins today's behaviour.
      const fresh = await session.read(currentRoundQuery(session.api, queryClient, userId))
      const found = settleRound(fresh, roundFacts, Date.now())
      if (found.kind === 'open' || found.kind === 'finished') return null
      return session.api.startRound(roundId, browserTimeZone())
    },
    onSuccess: (result) => {
      startId.current = null
      if (result === null) {
        // Nothing was started: the round the server has open (resumed, or completed first) is shown.
        forgetCompletedRound(userId)
        setShown(null)
        setPosition(null)
        setPrepares(0)
        setNow(Date.now())
        return
      }
      const { round: started, closedRound } = result
      forgetCompletedRound(userId)
      queryClient.setQueryData(roundKey, started)
      // Starting closed a round that had been finished (answered on another device after this page read it): its rewards come first, then Next round goes to the round now open.
      setShown(closedRound?.status === 'counts' ? { summary: closedRound, itemCount: itemsAnswered(closedRound), celebrate: false } : null)
      setPosition(null)
      setPrepares(0)
      setNow(Date.now())
      changed({ reviews: true })
    },
    onError: (error) => {
      if (!startIdOutlives(error)) startId.current = null
      if (error instanceof ApiError && error.code === 'pool_exhausted') setPrepares((count) => count + 1)
    },
  })

  function startNow() {
    if (start.isPending) return
    startId.current ??= newRoundId()
    start.mutate(startId.current)
  }
  function beginStart() {
    setOutOfPractice(null)
    startNow()
  }

  // Home's start button: begin a round unless one is still open to resume. Once only, and the intent is cleared so a reload resumes instead.
  const autoStarted = useRef(false)
  const startAsked = useEffectEvent(() => {
    forgetCompletedRound(userId)
    startNow()
  })
  useEffect(() => {
    // It waits for this visit's read to succeed: a cached or failed "no round" would start one over a round another device opened.
    if (!wantsStart || !isSettled(entry) || autoStarted.current) return
    autoStarted.current = true
    void navigate('.', { replace: true, state: null })
    // An open round is resumed; a finished one (every item answered, expired or not) is completed first, so its rewards are seen before another round starts.
    if (entry.kind === 'open' || entry.kind === 'finished') return
    startAsked()
  }, [wantsStart, entry, navigate])

  // Answers are refused once the round expires: switch to the expired state at that moment, not on the next press.
  const expiresAt = round ? Date.parse(round.expiresAt) : null
  useEffect(() => {
    if (expiresAt === null) return
    const wait = expiresAt - Date.now()
    if (wait <= 0) return
    const timer = setTimeout(
      () => {
        // Nothing was pressed: the timed out screen arrives on its own.
        setLed(claimArrival())
        setNow(Date.now())
      },
      Math.min(wait + 50, 2_147_000_000),
    )
    return () => {
      clearTimeout(timer)
    }
  }, [expiresAt])

  // After a reload nothing is open and no round was asked for: the round completed in this tab is read back (completion is safe to repeat) and its summary drawn again.
  const remembered = entry.kind === 'none' && !wantsStart && shown === null ? recallCompletedRound(userId) : null
  const restored = useQuery({
    queryKey: [...queryKeys.currentRound(userId), 'completed', remembered],
    queryFn: () => api.completeRound(remembered ?? ''),
    enabled: remembered !== null,
    retry: false,
    staleTime: Infinity,
  })
  // Forgotten only when the API says there is no such completion (another account's, or long gone). A busy or failed read keeps it, to try again.
  const restoreError = remembered !== null && restored.isError ? restored.error : null
  const missing = restoreError !== null && provesNothingRecorded(restoreError, COMPLETION_MISSING)
  useEffect(() => {
    if (missing) forgetCompletedRound(userId)
  }, [missing, userId])
  const restoring = missing ? null : remembered
  // Drawn again after a reload (also one that came while the completion was on its way): at its final state, still. The round's own items are not known any more, and every one was answered, so its answers are its count.
  const summary = shown ?? (restoring !== null && restored.data ? { summary: restored.data, itemCount: itemsAnswered(restored.data), celebrate: false } : null)
  const view = roundView({ entry, summary, position, now })
  const item = view.kind === 'item' ? view.round.items[view.index] : undefined

  const answer = useScopedMutation({
    scope: item ? `${view.kind === 'item' ? view.round.id : ''}:${item.scenario.id}` : '',
    mutationFn: async ({ roundId, itemId, verdict, last }: { roundId: string; itemId: string; verdict: Verdict; last: boolean }, session) => {
      try {
        return await session.api.answerRoundItem(roundId, itemId, verdict)
      } catch (error) {
        // A try at the round's last open message whose outcome leaves open that the server kept it
        // (its answer lost, unreadable, or a 5xx): kept, so a retry's recorded verdict can be
        // recognised as this page's own (sentLast). A definite refusal is not: a verdict the
        // server returns later was then recorded by another page.
        if (last && requestMayHaveActed(error, ANSWER_REFUSALS)) {
          const sent = sentLast.current
          if (sent?.roundId === roundId && sent.itemId === itemId) sent.verdicts.add(verdict)
          else sentLast.current = { roundId, itemId, verdicts: new Set([verdict]) }
        }
        // Closed or expired, or gone: the server's view of the round decides what to show next.
        if (error instanceof ApiError && (error.status === 409 || error.status === 404) && sameSession()) {
          setNow(Date.now())
          void queryClient.invalidateQueries({ queryKey: roundKey })
        }
        throw error
      }
    },
    // Recorded on the server whatever the screen shows now, so the cache takes it either way.
    onRecorded: (result, { roundId, itemId, verdict, last }) => {
      queryClient.setQueryData<Round | null>(roundKey, (value) => (value && value.id === roundId ? withResult(value, itemId, result) : value))
      changed({ reviews: !result.correct })
      // The round's only unanswered message when this page sent its answer, and the verdict recorded is one this page sent for it then (this one, or an earlier try that may have been recorded before its response was lost): the round finished here.
      const sent = sentLast.current
      const ownVerdict = result.verdict === verdict || (sent?.roundId === roundId && sent.itemId === itemId && sent.verdicts.has(result.verdict))
      if (last && ownVerdict) finishedHere.current = roundId
    },
  })

  const complete = useSessionMutation({
    mutationFn: (value: Round, session) => {
      // Before it is sent: a reload while the request is on its way, or after the server closed the
      // round and before its answer arrived, still redraws the summary from the recorded
      // completion (shown still). A failure keeps it too: it does not prove the server did not
      // close the round.
      rememberCompletedRound(userId, value.id)
      return session.api.completeRound(value.id)
    },
    onSuccess: (result, value) => {
      // The next start is a new one: it needs an id of its own.
      startId.current = null
      // This page's own request returned: it celebrates if this page also finished the round with its own answer.
      setShown({ summary: result, itemCount: value.items.length, celebrate: finishedHere.current === value.id })
      finishedHere.current = null
      sentLast.current = null
      queryClient.setQueryData(roundKey, null)
      changed({ reviews: true })
    },
  })

  function next(from: Round, index: number) {
    const target = nextPosition(from, index)
    if (target === 'finish') {
      if (!complete.isPending) complete.mutate(from)
      return
    }
    answer.reset()
    setPosition(target)
  }

  const startError = start.isError ? start.error : null
  const practice: Practice | null = startError instanceof ApiError && startError.code === 'pool_exhausted' ? startError.practice : null
  const roundOpen = view.kind === 'item' || view.kind === 'finish'
  // From the start's own error (one state with it, so no render shows anything in between), or from preparing.
  const startOutOfPractice = startError instanceof ApiError && startError.code === 'out_of_practice'
  const noPracticeLeft = outOfPractice !== null || startOutOfPractice
  const practiceLeftNone = startOutOfPractice ? startError.practice : (outOfPractice?.practice ?? null)
  const retryRead = () => {
    pressed()
    void current.refetch()
  }

  /** The player for an item, shown, or held out of sight under `failure` (RoundStage). */
  function player(at: Extract<RoundView, { kind: 'item' }>, failure: ReactNode) {
    const playing = at.round
    const itemId = playing.items[at.index]?.scenario.id ?? ''
    return (
      <RoundStage failure={failure} claim={led}>
        {failure === null && <title>{`Message ${String(at.index + 1)} of ${String(playing.items.length)} · PhishAI`}</title>}
        <RoundPlayer
          round={playing}
          index={at.index}
          last={at.last}
          pending={answer.isPending ? (answer.input?.verdict ?? null) : null}
          submitted={answer.data ? answer.input?.verdict : undefined}
          answerError={answer.isError ? answer.error : null}
          completing={complete.isPending}
          completeError={complete.isError ? complete.error : null}
          claim={led}
          onAnswer={(verdict, claim) => {
            // One answer at a time; the API also keeps only the first per item.
            if (answer.isPending) return
            // A refusal that closes the round replaces the message: that screen follows this press.
            setLed(claim)
            // Hold this item on screen: once graded, its feedback stays until the learner moves on.
            setPosition(at.index)
            // Whether this is the round's only unanswered message, in the round the server last showed this page, decided as it is sent.
            const last = playing.items.every((entry) => (entry.scenario.id === itemId ? entry.result === undefined : entry.result !== undefined))
            answer.mutate({ roundId: playing.id, itemId, verdict, last })
          }}
          onNext={() => {
            pressed()
            next(round ?? playing, at.index)
          }}
        />
      </RoundStage>
    )
  }

  if (start.isPending) return <RoundSkeleton label="Starting your round" claim={led} />

  if (!roundOpen && noPracticeLeft) {
    return (
      <Panel title="There is no new round to start right now" claim={led}>
        <p className="body-3 max-w-[680px] text-ink-muted">
          A round needs messages you have not met, and not enough are left to make one. {practiceReturnsLine(practiceLeftNone?.nextRevisitAt)}
        </p>
        <OtherWays />
      </Panel>
    )
  }

  if (!roundOpen && practice) {
    if (prepares > MAX_PREPARES) {
      return (
        <Panel title="Your round is not ready yet" claim={led}>
          <ErrorMessage
            error={{ message: 'New messages were written, but a round still could not be put together. Try again in a few minutes.', reference: null }}
            action={
              <button type="button" className="btn btn-secondary btn-sm" onClick={() => { pressed(); setPrepares(0); beginStart() }}>
                Try again
              </button>
            }
          />
        </Panel>
      )
    }
    return (
      <PreparingRound
        // One preparing screen per start that found the pool short. Keyed by that start (its
        // submission, which comes with its error in one state), never by a counter set in
        // onError: that lands in a render of its own, and the screen would mount twice and
        // send a second fill.
        key={start.submittedAt}
        practice={practice}
        claim={led}
        onReady={() => {
          beginStart()
        }}
        onOutOfPractice={(said) => {
          setOutOfPractice({ practice: said })
        }}
      />
    )
  }

  if (view.kind === 'none' && restoring !== null) {
    // The summary of the round completed before the reload is on its way, or could not be read: nothing is offered over it until it is.
    if (restoreError === null) return <RoundSkeleton label="Loading your results" claim={led} />
    return (
      <Panel title="Your results did not load" claim={led}>
        <ErrorMessage
          error={describeError(restoreError, RESTORE_ERRORS)}
          action={
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={() => {
                pressed()
                void restored.refetch()
              }}
            >
              Try again
            </button>
          }
        />
        <Link to="/app" className="btn btn-ghost btn-lg">
          Home
        </Link>
      </Panel>
    )
  }

  // The round being played when a later read of it failed, also while the retry is on its way:
  // it stays mounted out of sight (RoundStage) and offers nothing while hidden; only a read
  // that succeeds decides what is shown next.
  const heldView = current.isError && current.data && (view.kind === 'failed' || view.kind === 'loading') ? roundView({ entry: settleRound(current.data, roundFacts, now), summary, position, now }) : null
  const held = heldView?.kind === 'item' ? heldView : null

  switch (view.kind) {
    case 'loading':
      return held ? player(held, <RoundSkeleton label="Loading your round" claim={led} />) : <RoundSkeleton label="Loading your round" claim={led} />
    case 'failed': {
      const failure = (
        <Panel title="Your round did not load" claim={led}>
          <ErrorMessage
            error={describeError(view.error, LOAD_ERRORS)}
            action={
              <button type="button" className="btn btn-secondary btn-sm" onClick={retryRead}>
                Try again
              </button>
            }
          />
        </Panel>
      )
      return held ? player(held, failure) : failure
    }
    case 'summary':
      return (
        <RoundSummary
          summary={view.summary}
          itemCount={view.itemCount}
          celebrate={summary?.celebrate ?? false}
          claim={led}
          next={
            entry.kind === 'failed'
              ? { kind: 'failed', error: describeError(entry.error, LOAD_ERRORS), onRetry: retryRead }
              : isSettled(entry)
                ? { kind: 'ready' }
                : { kind: 'busy', label: 'Checking your round' }
          }
          startError={startError === null ? null : describeError(startError, START_ERRORS)}
          onNextRound={() => {
            pressed()
            // A round is open already (a start closed a finished one and opened it, or another device did): go to it. Otherwise start one.
            if (entry.kind === 'open' || entry.kind === 'finished') {
              forgetCompletedRound(userId)
              setShown(null)
              setPosition(null)
            } else if (isSettled(entry)) {
              beginStart()
            }
          }}
          onLeave={() => {
            forgetCompletedRound(userId)
          }}
        />
      )
    case 'none':
      return (
        <Panel title="No round in progress" claim={led}>
          <p className="body-3 max-w-[680px] text-ink-muted">A round is {roundLengthLine(false)} Your answers are saved as you go.</p>
          {startError && <ErrorMessage error={describeError(startError, START_ERRORS)} />}
          <div className="flex flex-wrap gap-3">
            <button type="button" className="btn btn-primary btn-lg" onClick={() => { pressed(); beginStart() }}>
              {startError ? 'Try again' : 'Start a round'}
              <ArrowRightIcon aria-hidden size={18} weight="bold" />
            </button>
            <Link to="/app" className="btn btn-ghost btn-lg">
              Home
            </Link>
          </div>
        </Panel>
      )
    case 'expired':
      return (
        <Panel title="This round timed out" claim={led} icon={<TimerIcon aria-hidden size={32} weight="duotone" className="text-accent-ink" />}>
          <p className="body-3 max-w-[680px] text-ink-muted">
            {roundClosesLine()} You answered {answeredCount(view.round)} of {view.round.items.length}, and those answers kept their XP. A new round starts fresh.
          </p>
          {startError && <ErrorMessage error={describeError(startError, START_ERRORS)} />}
          <div className="flex flex-wrap gap-3">
            <button type="button" className="btn btn-primary btn-lg" onClick={() => { pressed(); beginStart() }}>
              Start a new round
              <ArrowRightIcon aria-hidden size={18} weight="bold" />
            </button>
            <Link to="/app" className="btn btn-ghost btn-lg">
              Home
            </Link>
          </div>
        </Panel>
      )
    case 'finish':
      return (
        <Panel title={`All ${String(view.round.items.length)} answered`} claim={led}>
          <p className="body-3 max-w-[680px] text-ink-muted">Your answers are saved. See what the round earned.</p>
          {complete.isError && <ErrorMessage error={describeError(complete.error, COMPLETE_ERRORS)} />}
          <button
            type="button"
            className="btn btn-primary btn-lg"
            aria-disabled={complete.isPending}
            aria-busy={complete.isPending}
            onClick={() => {
              if (complete.isPending) return
              pressed()
              complete.mutate(view.round)
            }}
          >
            {complete.isPending ? 'Adding it up' : 'See your results'}
            <ArrowRightIcon aria-hidden size={18} weight="bold" />
          </button>
        </Panel>
      )
    case 'item':
      return player(view, null)
  }
}
