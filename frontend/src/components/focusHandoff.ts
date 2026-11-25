/**
 * Focus that moves after a wait (a request, a delayed round, a page still loading) belongs to
 * the learner in the meantime. The one rule, for every caller: a programmatic move after an
 * await happens only if the learner made no focus change since the action began, so a learner
 * who moved on (to the header, to another control, to the main region with Skip to content),
 * even one who came back to where they started, is never pulled away.
 *
 * Every focus change the app did not make itself (a click, Tab, a skip link) is counted. An
 * action that knows when it began (a pressed button) takes `claimFocus()` then and passes it to
 * `handOffFocus`. One that does not (a screen that replaces what was pressed, a route change)
 * hands focus on only from where focus is no one's: the page itself (`body`), an element that is
 * gone, or exactly where the app last placed it (`placeFocus`) with no learner change since.
 */
let learnerMoves = 0
let placing: Element | null = null
let placed: { element: Element; at: number } | null = null

if (typeof document !== 'undefined') {
  document.addEventListener(
    'focusin',
    (event) => {
      if (event.target !== placing) learnerMoves += 1
    },
    true,
  )
}

/** When an action begins (the learner pressed something): what a handoff for it is measured against. */
export type FocusClaim = { readonly moves: number }

/** Taken when an action begins, so its handoff later moves focus only if the learner made no focus change since. */
export function claimFocus(): FocusClaim {
  return { moves: learnerMoves }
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
  if (moved) placed = { element: target, at: learnerMoves }
  return moved
}

/** Whether focus is still the app's to move (see above): since `claim`, or with none, from where it is now. */
export function focusIsUnclaimed(claim?: FocusClaim): boolean {
  if (claim) return learnerMoves === claim.moves
  const active = document.activeElement
  if (active === null || active === document.body || !active.isConnected) return true
  return placed !== null && active === placed.element && placed.at === learnerMoves
}

/** Moves focus to `target`, unless the learner moved it since the action began; true when it moved. */
export function handOffFocus(target: HTMLElement | null | undefined, claim?: FocusClaim): boolean {
  if (!target?.isConnected || !focusIsUnclaimed(claim)) return false
  return placeFocus(target)
}
