/**
 * Focus that moves after a wait (a request, a delayed round, a page still loading) belongs to
 * the learner in the meantime. The one rule: a programmatic move after an await happens only
 * if focus is still where the action left it, so a learner who moved on (to the header, to
 * another control, to the main region with Skip to content) is never pulled back.
 *
 * "Where the action left it" is any of:
 * - nowhere: the page itself (`body`), or an element that is gone (the pressed button, replaced),
 * - the control the action started from (`origin`, recorded when it was pressed),
 * - exactly where the app last put focus itself (`placeFocus`: the main region on a route
 *   change, a loading stage, a heading), as long as the learner has not moved it since.
 *
 * Which element the app placed focus on is recorded at the moment it does so, and any focus
 * move the app did not make (a click, Tab, a skip link) clears it, even one back to the same
 * element: the learner's choice is never mistaken for the app's.
 */
let placed: Element | null = null
let placing: Element | null = null

if (typeof document !== 'undefined') {
  document.addEventListener(
    'focusin',
    (event) => {
      if (event.target !== placing) placed = null
    },
    true,
  )
}

/** Focuses `target` as the app (not the learner), so a later handoff may move it on; true when it moved. */
export function placeFocus(target: HTMLElement): boolean {
  placing = target
  try {
    target.focus()
  } finally {
    placing = null
  }
  const moved = document.activeElement === target
  if (moved) placed = target
  return moved
}

/** Whether focus is still where the app or the action left it (see above). */
export function focusIsUnclaimed(origin?: Element | null): boolean {
  const active = document.activeElement
  if (active === null || active === document.body || !active.isConnected) return true
  if (origin && active === origin) return true
  return active === placed
}

/** Moves focus to `target`, unless the learner moved it since the action began; true when it moved. */
export function handOffFocus(target: HTMLElement | null | undefined, origin?: Element | null): boolean {
  if (!target?.isConnected || !focusIsUnclaimed(origin)) return false
  return placeFocus(target)
}
