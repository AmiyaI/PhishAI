import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { claimPhaseEnd, focusKeys, readLengths, readTimer, writeLengths, writeTimer } from './storage.ts'
import {
  DEFAULT_LENGTHS,
  PHASE_NAME,
  clampLengths,
  initialTimer,
  newer,
  pause,
  remaining,
  reset,
  settle,
  shiftEnd,
  skip,
  start,
  statusOf,
  withLengths,
  type Lengths,
  type Status,
  type Timer,
} from './timer.ts'

/** A phase that ended longer ago than this (a laptop that woke up, a tab that was throttled) is told, not rung. */
export const CHIME_WINDOW_MS = 15_000
/** Makes a repeat of the region's words a change, so a screen reader reads them again. */
const NO_BREAK_SPACE = ' '

export type FocusTimer = {
  timer: Timer
  status: Status
  /** Milliseconds left in the phase as of the last tick. */
  left: number
  lengths: Lengths
  /** False when this browser would not keep the timer or its lengths: it then lives in this tab only. */
  persisted: boolean
  /** What the polite live region says: a phase change, or what a press did. */
  said: string
  startTimer: () => void
  pauseTimer: () => void
  skipPhase: () => void
  resetTimer: () => void
  setLengths: (next: Lengths) => void
}

function minutes(ms: number): string {
  const value = Math.round(ms / 60_000)
  return `${String(value)} ${value === 1 ? 'minute' : 'minutes'}`
}

/** What a learner hears when a phase follows on by itself, naming only the phase now current and its own length. */
function handoverText(timer: Timer): string {
  if (timer.phase === 'focus') return `Break over. Focus is ready, ${minutes(timer.total)}. Press Start when you are.`
  const prior = timer.phase === 'long' ? 'Focus block done.' : 'Focus done.'
  return `${prior} ${PHASE_NAME[timer.phase]} started, ${minutes(timer.total)}.`
}

function same(a: Timer, b: Timer): boolean {
  return a.seq === b.seq && a.rev === b.rev && a.phase === b.phase && a.block === b.block && a.total === b.total && a.left === b.left && a.endsAt === b.endsAt
}

/**
 * The focus timer of one learner on this device, kept in step with the clock and with every other
 * tab of the same learner.
 *
 * One rule holds all of it: a timer only moves forward (timer.ts `newer`: a later phase, or a
 * later change within one). This tab's own state is the truth for this page and is replaced only
 * by a later state, from its own press, from the clock (a phase that ran out is settled into the
 * state at once, and stays settled), or from another tab's stored state that is later. So:
 *
 * - A clock set back can never bring back a phase that is over: the break the timer is in is the
 *   state, and a copy of the focus phase before it is older.
 * - A write that fails (storage full or blocked) cannot undo a press: what this page holds is
 *   later than the older copy in storage, and is stored again as soon as storage takes it.
 * - A press acts on the freshest state and the lengths in storage now, never on what this tab last
 *   drew, and the last press anywhere wins (a tie between two presses in the same instant goes to
 *   the one written last, which every tab then reads).
 *
 * Every tab derives a phase that ran out in the same way from the same state (nothing is counted,
 * so nothing is counted twice) and stores it only if storage has nothing later. Only the chime has
 * one owner: the first tab to claim the phase's end rings it (storage.ts `claimPhaseEnd`, under a
 * Web Lock), and only if the end was just now. Without storage the timer works in this tab alone
 * and says so (`persisted`).
 */
export function useFocusTimer(owner: string, chime: () => void): FocusTimer {
  const keys = useMemo(() => focusKeys(owner), [owner])
  const [initial] = useState(() => {
    const lengths = readLengths(keys) ?? DEFAULT_LENGTHS
    const at = Date.now()
    const stored = readTimer(keys)
    return { lengths, at, timer: stored ? settle(stored, at, lengths).timer : initialTimer(lengths, 1, at) }
  })
  const [timer, setTimer] = useState(initial.timer)
  const [lengths, setLengthsState] = useState(initial.lengths)
  const [now, setNow] = useState(() => Date.now())
  const [persisted, setPersisted] = useState(true)
  const [said, setSaid] = useState('')
  /** The authoritative state of this page, and the lengths in force, for the handlers that run later than the render that made them. */
  const latest = useRef(initial.timer)
  const lengthsNow = useRef(initial.lengths)
  /** The lengths this page chose and storage refused: they hold here, whatever storage still says. */
  const lengthsUnsaved = useRef(false)
  /** The newest phase this tab has told: a phase is told once, however often it is derived or read again. */
  const dealt = useRef(initial.timer.seq)
  /** What this page's clock last read: a clock that reads earlier than that was set back, and the phase's end moves with it. */
  const lastAt = useRef(initial.at)
  const chimeNow = useRef(chime)
  useEffect(() => {
    chimeNow.current = chime
  }, [chime])

  const say = useCallback((text: string) => {
    setSaid((previous) => (previous === text ? `${text}${NO_BREAK_SPACE}` : text))
  }, [])

  /** The lengths as they are now: what storage holds (another tab may have changed them), unless this page's own choice could not be saved. */
  const currentLengths = useCallback((): Lengths => {
    const stored = readLengths(keys)
    if (stored !== null && !lengthsUnsaved.current && JSON.stringify(stored) !== JSON.stringify(lengthsNow.current)) {
      lengthsNow.current = stored
      setLengthsState(stored)
    }
    return lengthsNow.current
  }, [keys])

  /** This page's state, replaced by what storage holds only when that is later (or a tie, which goes to the write that came last). */
  const adopt = useCallback((): Timer => {
    const stored = readTimer(keys)
    if (stored && (newer(stored, latest.current) || (!newer(latest.current, stored) && !same(stored, latest.current)))) latest.current = stored
    return latest.current
  }, [keys])

  /** The page's state at the clock now. A clock that was set back moves the running phase's end by as much, so time left never grows by itself. */
  const follow = useCallback(
    (at: number): Timer => {
      let base = adopt()
      if (at < lastAt.current) base = shiftEnd(base, at - lastAt.current)
      lastAt.current = at
      return base
    },
    [adopt],
  )

  /** Tells a phase that followed on by itself, once: in words, and with a chime if it was just now and this tab wins the claim. */
  const observe = useCallback(
    (state: Timer, at: number) => {
      if (state.seq <= dealt.current) return
      dealt.current = state.seq
      if (!state.auto) return
      say(handoverText(state))
      if (at - state.since <= CHIME_WINDOW_MS) {
        void claimPhaseEnd(keys, state.seq).then((won) => {
          if (won) chimeNow.current()
        })
      }
    },
    [keys, say],
  )

  /** Reads the freshest state and settles it at the clock now: what every tab does on every tick and every change. */
  const refresh = useCallback(() => {
    const at = Date.now()
    const { timer: settled } = settle(follow(at), at, currentLengths())
    latest.current = settled
    setTimer(settled)
    setNow(at)
    observe(settled, at)
    // Storage is kept as new as this page: a phase that ran out, a moved end time, or a copy a failed write left behind. Never over a later one.
    const stored = readTimer(keys)
    if (!stored || newer(settled, stored)) setPersisted(writeTimer(keys, settled))
  }, [follow, currentLengths, keys, observe])

  /** A press: settles, tells a boundary it crossed, applies the change to the freshest state, stores the whole result. */
  const act = useCallback(
    (change: (timer: Timer, at: number, lengths: Lengths) => Timer, words?: (next: Timer) => string) => {
      const at = Date.now()
      const inForce = currentLengths()
      const base = settle(follow(at), at, inForce).timer
      observe(base, at)
      const next = change(base, at, inForce)
      latest.current = next
      dealt.current = Math.max(dealt.current, next.seq)
      setPersisted(writeTimer(keys, next))
      setTimer(next)
      setNow(at)
      if (words) say(words(next))
    },
    [follow, currentLengths, keys, observe, say],
  )

  // Followed in step: the next whole second while it runs; at once when another tab writes, or this one is shown again.
  const running = statusOf(timer) === 'running'
  useEffect(() => {
    if (!running) return
    const delay = remaining(timer, Date.now()) % 1000 || 1000
    const id = window.setTimeout(refresh, delay + 15)
    return () => {
      window.clearTimeout(id)
    }
  }, [running, timer, now, refresh])

  useEffect(() => {
    const changed = (event: StorageEvent) => {
      if (event.key === keys.timer || event.key === keys.lengths || event.key === null) refresh()
    }
    const returned = () => {
      if (document.visibilityState !== 'hidden') refresh()
    }
    window.addEventListener('storage', changed)
    window.addEventListener('pageshow', returned)
    window.addEventListener('focus', returned)
    document.addEventListener('visibilitychange', returned)
    return () => {
      window.removeEventListener('storage', changed)
      window.removeEventListener('pageshow', returned)
      window.removeEventListener('focus', returned)
      document.removeEventListener('visibilitychange', returned)
    }
  }, [keys, refresh])

  const startTimer = useCallback(() => {
    act((current, at) => start(current, at))
  }, [act])
  const pauseTimer = useCallback(() => {
    act((current, at) => pause(current, at))
  }, [act])
  const skipPhase = useCallback(() => {
    act(
      (current, at, inForce) => skip(current, inForce, at),
      (next) => `${PHASE_NAME[next.phase]} is ready, ${minutes(next.total)}.`,
    )
  }, [act])
  const resetTimer = useCallback(() => {
    act(
      (current, at, inForce) => reset(current, inForce, at),
      (next) => `Timer reset. ${PHASE_NAME[next.phase]} is ready, ${minutes(next.total)}.`,
    )
  }, [act])
  const setLengths = useCallback(
    (next: Lengths) => {
      const clamped = clampLengths(next)
      // Settled and applied under the lengths in force; the new ones then reach only a phase still waiting, and the next ones to begin.
      act((current) => withLengths(current, clamped))
      lengthsNow.current = clamped
      setLengthsState(clamped)
      const saved = writeLengths(keys, clamped)
      lengthsUnsaved.current = !saved
      if (!saved) setPersisted(false)
    },
    [keys, act],
  )

  return { timer, status: statusOf(timer), left: remaining(timer, now), lengths, persisted, said, startTimer, pauseTimer, skipPhase, resetTimer, setLengths }
}
