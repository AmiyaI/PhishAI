import { useCallback, useRef, useState, type ReactNode } from 'react'
import { AnnouncerContext, type Announce } from './announce.ts'
import { RecentKeys } from './recentKeys.ts'

/** Makes a repeat of the region's words a change, so a screen reader reads them again. */
const NO_BREAK_SPACE = ' '

/**
 * One polite live region for a page whose screens replace each other (the round): every screen
 * and every reward moment on it speaks through this one region instead of a region of its own
 * (useAnnouncement and useAnnouncer, in announce.ts), so each moment is heard once, in order, in
 * the same words as the screen. It stays mounted while the screens change, which is also when
 * screen readers announce a region most reliably.
 *
 * It works with the focus handoff (focusHandoff.ts, useFocusHandoff.ts), never against it: a
 * screen whose heading took focus is read out by the heading itself, and passes only what the
 * heading does not say; a screen whose handoff was declined passes its heading's words too.
 * Focus never moves into the region (role status, polite).
 *
 * Each key is said once, with the first words given for it: a re-render or a refreshed copy of
 * the same result never repeats it. A new moment whose words match what the region already
 * holds still changes it (by a no-break space), so it is read again. The keys heard are bounded
 * (HEARD_LIMIT, the newest kept), so a page open round after round never grows without end.
 */
/** How many keys the region remembers as said: far more than one screen and its moments use. */
const HEARD_LIMIT = 64

export function Announcer({ children }: { children: ReactNode }) {
  const [said, setSaid] = useState('')
  const heard = useRef(new RecentKeys(HEARD_LIMIT))
  const announce = useCallback<Announce>((key, text) => {
    if (text === '' || heard.current.has(key)) return
    heard.current.add(key)
    setSaid((previous) => (previous === text ? `${text}${NO_BREAK_SPACE}` : text))
  }, [])
  return (
    <AnnouncerContext value={announce}>
      {children}
      <p className="sr-only" role="status" aria-live="polite" data-announcer="">
        {said}
      </p>
    </AnnouncerContext>
  )
}
