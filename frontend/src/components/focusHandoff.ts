/**
 * Focus that moves after a wait (a request, a delayed round, a page still loading) belongs to
 * the learner in the meantime. The one rule: a programmatic move after an await happens only
 * if focus is still where the action left it, so a learner who moved on (to the header, to
 * another control) is never pulled back.
 *
 * "Where the action left it" is any of:
 * - nowhere: the page itself (`body`), or an element that is gone (the pressed button, replaced),
 * - the control the action started from (`origin`, recorded when it was pressed),
 * - an element that holds focus for the app while something loads (FOCUS_HOLDER: the main
 *   region on a route change, a loading stage).
 */
export const FOCUS_HOLDER = 'data-focus-holder'

/** Spread on an element that holds focus while something loads: focus there is still the app's to move. */
export const focusHolder = { [FOCUS_HOLDER]: '' } as const

/** Whether focus is still where the app or the action left it (see above). */
export function focusIsUnclaimed(origin?: Element | null): boolean {
  const active = document.activeElement
  if (active === null || active === document.body || !active.isConnected) return true
  if (origin && active === origin) return true
  return active.hasAttribute(FOCUS_HOLDER)
}

/** Moves focus to `target`, unless the learner moved it since the action began; true when it moved. */
export function handOffFocus(target: HTMLElement | null | undefined, origin?: Element | null): boolean {
  if (!target?.isConnected || !focusIsUnclaimed(origin)) return false
  target.focus()
  return document.activeElement === target
}
