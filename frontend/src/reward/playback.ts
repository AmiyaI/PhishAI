import { createContext, use, useEffect, useLayoutEffect, useState } from 'react'
import { RecentKeys } from '../components/recentKeys.ts'
import type { SectionMotion } from '../motion/motionStore.ts'

/**
 * How a reward moment plays, shared by every part of it (the answer's panel and the round bar's
 * counter; the summary's stage and its count up), so they start, skip and settle together:
 *
 * - Once per earned event. A moment celebrates the first time this page shows its event (an
 *   answer just graded, a round just completed), and counts as played once it starts (or is
 *   skipped), not when it mounts: one the learner left before it ran plays when shown again. Shown again (a screen mounted again, a refreshed
 *   copy of the same result, a total that moved because another device earned XP), it shows its
 *   final state at once. A caller that knows the event was not earned here (a summary drawn
 *   again after a reload) passes `celebrate: false`.
 * - After the page settles. A moment arrives with a focus handoff, which may scroll the page; it
 *   holds at its first frame until the page has stopped scrolling (a short quiet, or the scroll's
 *   end), so nothing is spent mid scroll.
 * - Skippable at any time. Any key or press anywhere shows the final state at once, for as long
 *   as the moment is on screen: the listener is never taken off by the clock, so a moment that
 *   was held (off screen, tab hidden, still scrolling) can still be skipped.
 */
export type Playback = {
  /** This event's first showing on this page, and earned here. */
  fresh: boolean
  /** A key or press showed the final state. */
  skipped: boolean
  /** The page stopped scrolling since the event arrived: the moment may run. */
  ready: boolean
}

/**
 * The page counts as settled after this long with no scroll. A focus handoff's smooth scroll
 * starts a frame or two after the focus moves, so the moment waits at least this long for one to
 * begin; a scroll that ends (`scrollend`) settles it at once.
 */
const QUIET_MS = 120
/** A scroll still going after this long is the learner's own, not the handoff's: the moment plays. */
const SETTLE_LIMIT_MS = 1000

/**
 * How many earned events a page remembers as played: far more than a round shows at once (its
 * answers and its summary), so nothing that can be shown again is forgotten, while the memory
 * stays bounded however long the page is open.
 */
export const LEDGER_LIMIT = 64

/** The earned events that have played on this page (MomentLedger.tsx), or null on a page without one. */
export const LedgerContext = createContext<RecentKeys | null>(null)

/** A page's played events (MomentLedger.tsx), or a single moment's own. */
export function playedEvents(): RecentKeys {
  return new RecentKeys(LEDGER_LIMIT)
}

/** The moment's motion: still when it is not fresh or was skipped, held until the page settles, otherwise its section's own. */
export function momentMotion(section: SectionMotion, playback: Playback): SectionMotion {
  if (!playback.fresh || playback.skipped) return 'still'
  if (!playback.ready) return 'paused'
  return section
}

export type PlaybackOptions = {
  /** False when the event was not earned here (a summary drawn again after a reload): it shows its final state at once. */
  celebrate?: boolean
}

/**
 * Decided at once, from what the caller knows, and waiting on nothing but the page settling (a
 * bounded wait, SETTLE_LIMIT_MS): no moment is ever held at its first frame for anything else, so
 * its final content always arrives.
 */
export function useMomentPlayback(event: string | null, { celebrate = true }: PlaybackOptions = {}): Playback {
  const shared = use(LedgerContext)
  const [own] = useState(playedEvents)
  const ledger = shared ?? own
  /** What this component decided for the event it shows, so its own later renders keep playing it. Forgotten when the event goes. */
  const [decided, setDecided] = useState<{ event: string; fresh: boolean } | null>(null)
  const first = event !== null && celebrate && !ledger.has(event)
  if (event === null ? decided !== null : decided?.event !== event) setDecided(event === null ? null : { event, fresh: first })
  const fresh = event !== null && (decided?.event === event ? decided.fresh : first)
  const [settled, setSettled] = useState<string | null>(null)
  const [skipped, setSkipped] = useState<string | null>(null)
  const ready = event !== null && (!fresh || settled === event)
  const wasSkipped = event !== null && skipped === event

  // Played once it was seen: a moment shown at its final state at once (not fresh) is seen as it
  // mounts; a fresh one only when it starts, or is skipped. One that leaves before either (the
  // learner navigated away while the page settled) has not played, and plays when shown again.
  useLayoutEffect(() => {
    if (event === null || ledger.has(event)) return
    if (!fresh) {
      ledger.add(event)
      return
    }
    if (!ready && !wasSkipped) return
    ledger.add(event)
  }, [event, ledger, fresh, ready, wasSkipped])
  // Held until the page stops scrolling (the focus handoff's scroll into view).
  useEffect(() => {
    if (event === null || !fresh) return
    const settle = () => {
      setSettled(event)
    }
    let quiet = setTimeout(settle, QUIET_MS)
    const limit = setTimeout(settle, SETTLE_LIMIT_MS)
    const scrolled = () => {
      clearTimeout(quiet)
      quiet = setTimeout(settle, QUIET_MS)
    }
    window.addEventListener('scroll', scrolled, { passive: true })
    window.addEventListener('scrollend', settle)
    return () => {
      clearTimeout(quiet)
      clearTimeout(limit)
      window.removeEventListener('scroll', scrolled)
      window.removeEventListener('scrollend', settle)
    }
  }, [event, fresh])

  // Any key or press skips, for as long as the moment is shown.
  useEffect(() => {
    if (event === null || !fresh) return
    const skip = () => {
      setSkipped(event)
    }
    window.addEventListener('keydown', skip, { once: true })
    window.addEventListener('pointerdown', skip, { once: true })
    return () => {
      window.removeEventListener('keydown', skip)
      window.removeEventListener('pointerdown', skip)
    }
  }, [event, fresh])

  return { fresh, skipped: wasSkipped, ready }
}
