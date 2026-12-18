import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { onLearnerStorageCleanup } from '../reward/sound/soundStore.ts'
import { focusKeys, readLengths, readSnapshot, tabStorage, writeLength, writeSnapshot } from './storage.ts'
import {
  LENGTH_NAMES,
  PHASE_NAME,
  clampLength,
  elapse,
  initialTimer,
  pause,
  reset,
  skip,
  start,
  statusOf,
  withLengths,
  type Ended,
  type Lengths,
  type Status,
  type Timer,
} from './timer.ts'

/** A phase that ended longer ago than this (a throttled tab, a laptop that woke up) is told, not rung. */
export const CHIME_WINDOW_MS = 15_000
/** How often a running timer is checkpointed (ms), besides when the page is hidden or leaves: a reload can give back at most what passed since. */
export const CHECKPOINT_MS = 20_000
/** Makes a repeat of the region's words a change, so a screen reader reads them again. */
const NO_BREAK_SPACE = ' '

/** The two clocks time is read from: tests replace them. */
export type Clocks = { mono: () => number; wall: () => number }
export const browserClocks: Clocks = { mono: () => performance.now(), wall: () => Date.now() }

type Options = { clocks?: Clocks; storage?: Parameters<typeof readSnapshot>[1] & Parameters<typeof writeSnapshot>[2] }

export type FocusTimer = {
  timer: Timer
  status: Status
  /** Milliseconds left in the phase as of the last tick. */
  left: number
  lengths: Lengths
  /** False while this browser refuses to keep the timer across a reload (it still runs). */
  timerSaved: boolean
  /** False while a length could not be saved: it holds in this tab only, and is tried again with the next change. */
  lengthsSaved: boolean
  /** What the polite live region says: a phase change, or what a press did. */
  said: string
  startTimer: () => void
  pauseTimer: () => void
  skipPhase: () => void
  resetTimer: () => void
  /** Says something through the live region (the panel uses it for a length it did not keep). */
  announce: (text: string) => void
  /** Sets ONE length: only that entry is written, and the others are read from storage as they are now. */
  setLength: (name: keyof Lengths, value: number) => void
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

/** What is true after a press landed on a phase that had just followed on by itself, whether it then runs or waits: the end is kept, and the state is what it now is. */
function stateAfterHandover(timer: Timer): string {
  if (timer.phase === 'focus') return timer.running ? `Break over. Focus started, ${minutes(timer.left)}.` : handoverText(timer)
  const prior = timer.phase === 'long' ? 'Focus block finished.' : 'Focus finished.'
  return timer.running ? `${prior} ${PHASE_NAME[timer.phase]} started, ${minutes(timer.left)}.` : `${prior} ${PHASE_NAME[timer.phase]} paused, ${minutes(timer.left)} left.`
}

/**
 * The focus timer of this tab. It belongs to the tab: the state is in memory, mirrored to this
 * tab's sessionStorage (so a reload finds its place), and nothing is shared with another tab. A
 * press applies at once and in this call, and there is nothing to wait on.
 *
 * Time is moved on by what has passed since the last look, taken from two clocks: the monotonic
 * clock (performance.now), which a change of the wall clock cannot move, and the wall clock, which
 * keeps counting while a laptop sleeps and the monotonic clock may not. The larger of the two
 * passed, and never less than nothing: so a throttled background tab and a sleep find the right
 * time, a wall clock set back adds nothing, and one set forward (indistinguishable from a sleep)
 * ends the phase early. What is left never grows without a press.
 *
 * After a reload only the wall clock is left to go by: the timer is found again as it was at its
 * last checkpoint, less the wall clock time since. A checkpoint is written at every press and phase
 * change, when the page is hidden or leaves, and every CHECKPOINT_MS while it runs. THE ONE LIMIT: a
 * wall clock changed while the page was closed shifts the phase by that amount (a clock set back
 * counts as no time having passed), and a page that dies without being hidden first gives back at
 * most CHECKPOINT_MS of time that had passed.
 *
 * The lengths are preferences, shared between tabs as plain values (storage.ts): read when a phase
 * begins or a press needs them, each written alone. A length that could not be saved holds in this
 * tab, and is written again with the next change.
 */
export function useFocusTimer(owner: string, chime: () => void, options: Options = {}): FocusTimer {
  const keys = useMemo(() => focusKeys(owner), [owner])
  const clocks = options.clocks ?? browserClocks
  const storage = options.storage ?? tabStorage()
  const [initial] = useState(() => {
    const lengths = readLengths(keys)
    const snapshot = readSnapshot(keys, storage)
    const at = { mono: clocks.mono(), wall: clocks.wall() }
    return { at, lengths, timer: snapshot ? withLengths(elapse(snapshot.timer, at.wall - snapshot.savedAt, lengths).timer, lengths) : initialTimer(lengths) }
  })
  const [timer, setTimer] = useState(initial.timer)
  const [lengths, setLengthsState] = useState(initial.lengths)
  const [timerSaved, setTimerSaved] = useState(true)
  const [lengthsSaved, setLengthsSaved] = useState(true)
  const [said, setSaid] = useState('')
  /** The timer as it is now, for the handlers that run later than the render that made them. */
  const latest = useRef(initial.timer)
  /** What the clocks read at the last look. */
  const last = useRef(initial.at)
  /** The newest phase this tab has told. */
  const dealt = useRef(initial.timer.seq)
  /** Lengths this page chose and storage refused: they hold here until written. */
  const pending = useRef(new Map<keyof Lengths, number>())
  /** Cleared when the learner goes (unmount, signing out, another account): nothing is written for them after. */
  const alive = useRef(true)
  const chimeNow = useRef(chime)
  useEffect(() => {
    chimeNow.current = chime
  }, [chime])
  useEffect(() => {
    alive.current = true
    const off = onLearnerStorageCleanup((kept) => {
      if (kept !== owner) alive.current = false
    })
    return () => {
      off()
      alive.current = false
    }
  }, [owner])

  const say = useCallback((text: string) => {
    setSaid((previous) => (previous === text ? `${text}${NO_BREAK_SPACE}` : text))
  }, [])

  /** The lengths now: what storage holds (another tab may have changed them), with this page's own unsaved choices over it. */
  const currentLengths = useCallback((): Lengths => {
    const stored = readLengths(keys)
    const own = pending.current
    return { focus: own.get('focus') ?? stored.focus, short: own.get('short') ?? stored.short, long: own.get('long') ?? stored.long, every: own.get('every') ?? stored.every }
  }, [keys])

  const commit = useCallback((next: Timer) => {
    latest.current = next
    setTimer(next)
  }, [])

  const persist = useCallback(
    (next: Timer) => {
      if (!alive.current) return
      setTimerSaved(writeSnapshot(keys, { timer: next, savedAt: clocks.wall() }, storage))
    },
    [clocks, keys, storage],
  )

  /** Tells a phase that followed on by itself, once: in words, and with a chime if it ended just now. */
  const observe = useCallback(
    (next: Timer, ended: Ended | undefined) => {
      if (next.seq === dealt.current) return
      dealt.current = next.seq
      if (!next.auto || ended === undefined) return
      say(handoverText(next))
      if (ended.ago <= CHIME_WINDOW_MS) chimeNow.current()
    },
    [say],
  )

  /** Moves the timer on by what has passed (the larger of the two clocks' time, never less than none), and tells what ran out. */
  const advance = useCallback((): Timer => {
    const mono = clocks.mono()
    const wall = clocks.wall()
    const passed = Math.max(0, mono - last.current.mono, wall - last.current.wall)
    last.current = { mono, wall }
    const now = currentLengths()
    const elapsed = elapse(latest.current, passed, now)
    // A phase still waiting takes the lengths as they are now (another tab may have changed them).
    const next = withLengths(elapsed.timer, now)
    const { ended } = elapsed
    commit(next)
    setLengthsState((current) => (LENGTH_NAMES.every((name) => current[name] === now[name]) ? current : now))
    if (ended.length > 0) {
      observe(next, ended.at(-1))
      persist(next)
    }
    return next
  }, [clocks, commit, currentLengths, observe, persist])

  /** A press: the time is moved on first (a boundary just crossed is told), then the change is applied, here and now. */
  const act = useCallback(
    (change: (timer: Timer, lengths: Lengths) => Timer, words?: (next: Timer, crossed: boolean) => string | null) => {
      const before = dealt.current
      const base = advance()
      // A boundary this very press crossed (before any tick found it).
      const crossed = base.seq !== before && base.auto
      const next = change(base, currentLengths())
      dealt.current = next.seq
      commit(next)
      persist(next)
      const said = words?.(next, crossed)
      if (said) say(said)
    },
    [advance, commit, currentLengths, persist, say],
  )

  // Followed in step: the next whole second while it runs; at once when this tab is shown again.
  const running = timer.running
  useEffect(() => {
    if (!running) return
    const id = window.setTimeout(advance, (timer.left % 1000 || 1000) + 15)
    return () => {
      window.clearTimeout(id)
    }
  }, [running, timer, advance])

  // A checkpoint of what the tab has seen, so a reload never gives back time already used (a wall clock set back in the page, say): when the page is hidden or leaves, and now and then while it runs.
  const checkpoint = useCallback(() => {
    advance()
    persist(latest.current)
  }, [advance, persist])
  useEffect(() => {
    const leaving = () => {
      checkpoint()
    }
    const hidden = () => {
      if (document.visibilityState === 'hidden') checkpoint()
    }
    window.addEventListener('pagehide', leaving)
    document.addEventListener('visibilitychange', hidden)
    const every = running ? window.setInterval(checkpoint, CHECKPOINT_MS) : null
    return () => {
      window.removeEventListener('pagehide', leaving)
      document.removeEventListener('visibilitychange', hidden)
      if (every !== null) window.clearInterval(every)
    }
  }, [checkpoint, running])

  // The preferences are the one thing another tab changes under this one: read them as they change (the timer is not shared, and is not read here).
  useEffect(() => {
    const preferences = new Set(Object.values(keys.length))
    const changed = (event: StorageEvent) => {
      // Not for a learner who has gone (the cleanup closed this with the writers).
      if (!alive.current) return
      if (event.key !== null && !preferences.has(event.key)) return
      const now = currentLengths()
      setLengthsState((current) => (LENGTH_NAMES.every((name) => current[name] === now[name]) ? current : now))
      // A phase still waiting takes them, as it does on every look.
      const adjusted = withLengths(latest.current, now)
      if (adjusted !== latest.current) commit(adjusted)
    }
    window.addEventListener('storage', changed)
    return () => {
      window.removeEventListener('storage', changed)
    }
  }, [commit, currentLengths, keys])

  useEffect(() => {
    const returned = () => {
      if (document.visibilityState !== 'hidden') advance()
    }
    window.addEventListener('pageshow', returned)
    window.addEventListener('focus', returned)
    document.addEventListener('visibilitychange', returned)
    return () => {
      window.removeEventListener('pageshow', returned)
      window.removeEventListener('focus', returned)
      document.removeEventListener('visibilitychange', returned)
    }
  }, [advance])

  const startTimer = useCallback(() => {
    // A phase still waiting starts with the lengths as they are now.
    act(
      (current, now) => start(withLengths(current, now)),
      (next, crossed) => (crossed ? stateAfterHandover(next) : null),
    )
  }, [act])
  const pauseTimer = useCallback(() => {
    act(
      (current) => pause(current),
      (next, crossed) => (crossed ? stateAfterHandover(next) : null),
    )
  }, [act])
  const skipPhase = useCallback(() => {
    act(
      (current, now) => skip(current, now),
      (next) => `${PHASE_NAME[next.phase]} is ready, ${minutes(next.total)}.`,
    )
  }, [act])
  const resetTimer = useCallback(() => {
    act(
      (current, now) => reset(current, now),
      (next) => `Timer reset. ${PHASE_NAME[next.phase]} is ready, ${minutes(next.total)}.`,
    )
  }, [act])
  const setLength = useCallback(
    (name: keyof Lengths, value: number) => {
      // Nothing is written for a learner who has gone (the cleanup closed this).
      if (!alive.current) return
      const clamped = clampLength(name, value)
      // Only this one entry is written, then any this page could not write before; every other length is read from storage as it is.
      pending.current.set(name, clamped)
      for (const [field, wanted] of [...pending.current]) if (writeLength(keys, field, wanted)) pending.current.delete(field)
      setLengthsSaved(pending.current.size === 0)
      setLengthsState(currentLengths())
      act((current, now) => withLengths(current, now))
    },
    [act, currentLengths, keys],
  )

  return { timer, status: statusOf(timer), left: timer.left, lengths, timerSaved, lengthsSaved, said, startTimer, pauseTimer, skipPhase, resetTimer, announce: say, setLength }
}
