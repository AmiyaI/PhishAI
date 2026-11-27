import { useCallback, useEffect, useRef, useState } from 'react'
import { lengthsShared, pressShared, settleShared, type Outcome, type Shared } from './shared.ts'
import type { FocusStore } from './store.ts'
import { PHASE_NAME, pause, remaining, reset, skip, start, statusOf, type Lengths, type Status, type Timer } from './timer.ts'

/** Makes a repeat of the region's words a change, so a screen reader reads them again. */
const NO_BREAK_SPACE = ' '

export type FocusTimer = {
  timer: Timer
  status: Status
  /** Milliseconds left in the phase as of the last tick. */
  left: number
  lengths: Lengths
  /** Whether the timer is shared with the learner's other tabs (it needs Web Locks; otherwise each tab keeps its own). */
  shared: boolean
  /** False while this browser refuses to store the timer (it then lives in this tab only, until storage takes it again). */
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

/**
 * The focus timer of one learner on this device, as the store holds it (store.ts, shared.ts).
 *
 * Every change (a press, a phase that ran out, a clock set back, the lengths, the owner of the
 * sound) is a transition applied inside the store's one Web Lock to the stored value, so it is
 * applied once, to the value the last change left, whichever tab made it. This hook only asks for
 * transitions and shows the outcome. The tick is cheap: it reads the stored value, works out what
 * a transition would do, and takes the lock only when something has to change (a phase ended, the
 * clock moved back, a value is waiting to be stored).
 *
 * A phase that follows on by itself is told once in this tab's live region, whichever tab ended it;
 * only the tab whose transition ended it, within a few seconds, rings the chime (shared.ts `rang`,
 * set in the same critical section as the end). A request still waiting when the hook goes
 * (unmount, signing out, another account) is cancelled and its result is dropped: nothing is shown,
 * told or rung for a learner who has gone.
 */
export function useFocusTimer(store: FocusStore, chime: () => void): FocusTimer {
  // What is stored, as it stands at the clock now (shown, not stored: the first refresh stores a phase that ran out).
  const [initial] = useState(() => {
    const at = store.now()
    return { at, plan: settleShared(store.read(), at) }
  })
  const [view, setView] = useState<Shared>(initial.plan.state)
  const [now, setNow] = useState(initial.at)
  const [persisted, setPersisted] = useState(true)
  const [said, setSaid] = useState('')
  /** The newest phase this tab has told: a phase is told once, however often it is read again. */
  const dealt = useRef(initial.plan.settled.seq)
  const chimeNow = useRef(chime)
  const wanted = useRef(true)
  useEffect(() => {
    chimeNow.current = chime
  }, [chime])
  useEffect(() => {
    store.open()
    wanted.current = true
    return () => {
      wanted.current = false
      store.dispose()
    }
  }, [store])

  const say = useCallback((text: string) => {
    setSaid((previous) => (previous === text ? `${text}${NO_BREAK_SPACE}` : text))
  }, [])

  /** Shows a value, and tells a phase that followed on by itself that this tab has not told. */
  const show = useCallback(
    (state: Shared, settled: Timer, rang: boolean) => {
      setView(state)
      setNow(store.now())
      setPersisted(store.saved())
      if (settled.seq > dealt.current) {
        dealt.current = settled.seq
        if (settled.auto) say(handoverText(settled))
      }
      dealt.current = Math.max(dealt.current, state.timer.seq)
      if (rang) chimeNow.current()
    },
    [say, store],
  )

  /** Reads the stored value at the clock now; takes the lock only if something has to change. */
  const refresh = useCallback(() => {
    const at = store.now()
    const base = store.read()
    const plan = settleShared(base, at)
    if (plan.state === base && !store.unsaved()) {
      show(base, base.timer, false)
      return
    }
    void store.transact((state, clock) => settleShared(state, clock)).then((out) => {
      if (out && wanted.current) show(out.state, out.settled, out.rang)
    })
  }, [show, store])

  /** A press: the transition runs inside the lock on the stored value; its outcome is shown when it is granted. */
  const act = useCallback(
    (transition: (state: Shared, at: number, tab: string) => Outcome, words?: (next: Timer) => string) => {
      void store.transact((state, at) => transition(state, at, store.tab)).then((out) => {
        if (!out || !wanted.current) return
        show(out.state, out.settled, out.rang)
        if (words) say(words(out.state.timer))
      })
    },
    [say, show, store],
  )

  // Followed in step: the next whole second while it runs; at once when another tab writes, or this one is shown again.
  const timer = view.timer
  const running = statusOf(timer) === 'running'
  useEffect(() => {
    if (!running) return
    const delay = remaining(timer, store.now()) % 1000 || 1000
    const id = window.setTimeout(refresh, delay + 15)
    return () => {
      window.clearTimeout(id)
    }
  }, [running, timer, now, refresh, store])

  useEffect(() => {
    const changed = (event: StorageEvent) => {
      if (event.key === null || event.key.endsWith(':focus-state')) refresh()
    }
    const returned = () => {
      if (document.visibilityState !== 'hidden') refresh()
    }
    window.addEventListener('storage', changed)
    window.addEventListener('pageshow', returned)
    window.addEventListener('focus', returned)
    document.addEventListener('visibilitychange', returned)
    // A value waiting to be stored, and the state as it is now, are looked at once on arriving.
    const first = window.setTimeout(refresh, 0)
    return () => {
      window.clearTimeout(first)
      window.removeEventListener('storage', changed)
      window.removeEventListener('pageshow', returned)
      window.removeEventListener('focus', returned)
      document.removeEventListener('visibilitychange', returned)
    }
  }, [refresh])

  const startTimer = useCallback(() => {
    act((state, at, tab) => pressShared(state, at, tab, (current, clock) => start(current, clock)))
  }, [act])
  const pauseTimer = useCallback(() => {
    act((state, at, tab) => pressShared(state, at, tab, (current, clock) => pause(current, clock)))
  }, [act])
  const skipPhase = useCallback(() => {
    act(
      (state, at, tab) => pressShared(state, at, tab, (current, clock, lengths) => skip(current, lengths, clock)),
      (next) => `${PHASE_NAME[next.phase]} is ready, ${minutes(next.total)}.`,
    )
  }, [act])
  const resetTimer = useCallback(() => {
    act(
      (state, at, tab) => pressShared(state, at, tab, (current, clock, lengths) => reset(current, lengths, clock)),
      (next) => `Timer reset. ${PHASE_NAME[next.phase]} is ready, ${minutes(next.total)}.`,
    )
  }, [act])
  const setLengths = useCallback(
    (next: Lengths) => {
      act((state, at, tab) => lengthsShared(state, at, tab, next))
    },
    [act],
  )

  return { timer, status: statusOf(timer), left: remaining(timer, now), lengths: view.lengths, shared: store.shared, persisted, said, startTimer, pauseTimer, skipPhase, resetTimer, setLengths }
}
