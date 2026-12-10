import type { Location } from 'react-router'

// The router keeps a scroll position for each history entry by the entry's key, in the tab's session storage, and puts it back when
// the entry is shown again. The entry a document was loaded at has no key of its own: every load calls it "default". So the
// position saved under that name by one document was put back by the next one loaded in the tab, whatever its address: Terms read
// to its end, then Privacy opened by its address, opened part way down (found on the dev site, 2026-12-10).
//
// The entry is given a name of its own instead, kept in the entry's own history state, which the browser keeps with the entry: a
// reload, or going back to the entry from another document, finds the same name and so its own position (the signed in pages are
// drawn by the app alone, so nothing else would put a reload back), and a page opened by its address is a new entry with a new
// name and nothing saved, which the router scrolls to its top or to the place its address names. Entries made by navigating inside
// the app have keys of their own and are kept as before.

/** The field of the entry's history state that holds its name. The router keeps the fields it does not know when it starts (it adds its own beside them). */
export const ENTRY_NAME = 'phishaiEntry'

let named: string | undefined

/** This document's first entry's name: the one its history state already holds (a reload, a return), or a new one, written there. */
function entryName(): string {
  if (named !== undefined) return named
  const fresh = `entry:${String(performance.timeOrigin)}`
  try {
    const state: unknown = window.history.state
    const held = typeof state === 'object' && state !== null ? (state as Record<string, unknown>)[ENTRY_NAME] : undefined
    if (typeof held === 'string') {
      named = held
    } else {
      window.history.replaceState({ ...(typeof state === 'object' && state !== null ? state : {}), [ENTRY_NAME]: fresh }, '')
      named = fresh
    }
  } catch {
    // A history that cannot be read or written: the entry is named for this document only, so a reload starts at the top.
    named = fresh
  }
  return named
}

/** The name the router keeps a history entry's scroll position under. */
export function scrollKey(location: Location): string {
  return location.key === 'default' ? entryName() : location.key
}

/** For tests: forget the name, as a new document does. */
export function forgetEntryName(): void {
  named = undefined
}
