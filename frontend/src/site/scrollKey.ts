import type { Location } from 'react-router'

// The router keeps a scroll position for each history entry by the entry's key, in the tab's session storage, and puts it back when
// the entry is shown again. The entry a document was loaded at has no key of its own: every load calls it "default". So the
// position saved under that name by one document was put back by the next one loaded in the tab, whatever its address: Terms read
// to its end, then Privacy opened by its address, opened part way down (found on the dev site, 2026-12-10).
//
// The first entry is named for this document instead. Nothing was saved under that name before this load, so the router scrolls a
// freshly loaded page to its top (or to the place its address names). A reload, or going back to a page that was left, is the
// browser's to restore, which it does to the static page before the app takes over, and KeepScroll keeps that place across the
// swap (docs/discoverability.md). Entries made by navigating inside the app have keys of their own and are kept as before.
const thisDocument = `document:${String(performance.timeOrigin)}`

/** The name the router keeps a history entry's scroll position under. */
export function scrollKey(location: Location): string {
  return location.key === 'default' ? thisDocument : location.key
}
