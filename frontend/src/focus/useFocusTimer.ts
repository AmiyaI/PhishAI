import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { claimPhaseEnd, focusKeys, readLengths, readTimer, writeLengths, writeTimer } from './storage.ts'
import { PHASE_NAME, clampLengths, initialTimer, pause, remaining, reset, settle, skip, start, statusOf, withLengths, type Lengths, type Status, type Timer } from './timer.ts'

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
  /** False when this browser would not keep the timer: it then lives in this tab only. */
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

/** What a learner hears when a phase hands over by itself, naming only the phase now current. */
function handoverText(timer: Timer): string {
  if (timer.phase === 'focus') return `Break over. Focus is ready, ${minutes(timer.total)}. Press Start when you are.`
  const prior = timer.phase === 'long' ? 'Focus block done.' : 'Focus done.'
  return `${prior} ${PHASE_NAME[timer.phase]} started, ${minutes(timer.total)}.`
}

/**
 * The focus timer of one learner on this device, kept in step with the clock and with every other
 * tab of the same learner.
 *
 * The two tab rule: the stored state is the one timer. A tab holds no timer of its own: it reads
 * the stored state before it acts and again whenever storage changes, and it acts by writing a
 * whole new state, so the last press anywhere wins and every tab then shows it. A phase that ends
 * by itself is never written by anyone: every tab derives it from the same stored state and the
 * clock (timer.ts `settle`), and gets the same answer, so there is nothing to double count and
 * nothing to fight over. Only the chime needs one owner: the first tab to claim a phase's end
 * rings it (storage.ts `claimPhaseEnd`), and only if the end was just now.
 *
 * Without storage the timer works in this tab alone and says so (`persisted`).
 */
export function useFocusTimer(owner: string, chime: () => void): FocusTimer {
  const keys = useMemo(() => focusKeys(owner), [owner])
  const [initial] = useState(() => {
    const lengths = readLengths(keys)
    const stored = readTimer(keys)
    return { lengths, timer: stored ? settle(stored, Date.now(), lengths).timer : initialTimer(lengths) }
  })
  const [timer, setTimer] = useState(initial.timer)
  const [lengths, setLengthsState] = useState(initial.lengths)
  const [now, setNow] = useState(() => Date.now())
  const [persisted, setPersisted] = useState(true)
  const [said, setSaid] = useState('')
  /** The timer and lengths as last read, for the handlers that run later than the render that made them. */
  const latest = useRef(initial.timer)
  const lengthsNow = useRef(initial.lengths)
  /** The newest phase this tab has dealt with: a phase is told once, however often it is derived again. */
  const dealt = useRef(initial.timer.seq)
  const chimeNow = useRef(chime)
  useEffect(() => {
    chimeNow.current = chime
  }, [chime])

  const say = useCallback((text: string) => {
    setSaid((previous) => (previous === text ? `${text}${NO_BREAK_SPACE}` : text))
  }, [])

  /** Reads the stored timer and settles it at the clock now: what every tab does on every tick and every change. */
  const refresh = useCallback(() => {
    const at = Date.now()
    const base = readTimer(keys) ?? latest.current
    const { timer: settled, ended } = settle(base, at, lengthsNow.current)
    // A clock set back moved the end of the phase (timer.ts `settle`): stored, so the next read starts from it and the phase never stalls. Every tab computes the same new end within a tick, and the last write stays.
    if (settled.seq === base.seq && settled.endsAt !== base.endsAt) writeTimer(keys, settled)
    latest.current = settled
    setTimer(settled)
    setNow(at)
    if (settled.seq <= dealt.current) return
    dealt.current = settled.seq
    const last = ended.at(-1)
    // A phase that changed with nothing ending here was changed by a press in another tab: it said so there.
    if (last === undefined) return
    say(handoverText(settled))
    if (at - last.at <= CHIME_WINDOW_MS && claimPhaseEnd(keys, settled.seq)) chimeNow.current()
  }, [keys, say])

  /** A press: settles, applies the change to the freshest stored state, stores the whole result. */
  const act = useCallback(
    (change: (timer: Timer, at: number, lengths: Lengths) => Timer, words?: (next: Timer) => string) => {
      const at = Date.now()
      const base = settle(readTimer(keys) ?? latest.current, at, lengthsNow.current).timer
      const next = change(base, at, lengthsNow.current)
      setPersisted(writeTimer(keys, next))
      latest.current = next
      dealt.current = Math.max(dealt.current, next.seq)
      setTimer(next)
      setNow(at)
      if (words) say(words(next))
    },
    [keys, say],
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
      if (event.key === keys.lengths || event.key === null) {
        const next = readLengths(keys)
        lengthsNow.current = next
        setLengthsState(next)
      }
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
      (current, _at, lengths) => skip(current, lengths),
      (next) => `${PHASE_NAME[next.phase]} is ready, ${minutes(next.total)}.`,
    )
  }, [act])
  const resetTimer = useCallback(() => {
    act(
      (current, _at, lengths) => reset(current, lengths),
      (next) => `Timer reset. ${PHASE_NAME[next.phase]} is ready, ${minutes(next.total)}.`,
    )
  }, [act])
  const setLengths = useCallback(
    (next: Lengths) => {
      const clamped = clampLengths(next)
      lengthsNow.current = clamped
      setLengthsState(clamped)
      const saved = writeLengths(keys, clamped)
      act((current) => withLengths(current, clamped))
      if (!saved) setPersisted(false)
    },
    [keys, act],
  )

  return { timer, status: statusOf(timer), left: remaining(timer, now), lengths, persisted, said, startTimer, pauseTimer, skipPhase, resetTimer, setLengths }
}
