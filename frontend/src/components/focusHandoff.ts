/**
 * Focus that moves after a wait (a request, a delayed round, a page still loading) belongs to
 * the learner in the meantime. The one rule, for every caller: a programmatic move after an
 * await happens only for the newest action, and only if the page saw no focus change by the
 * learner since that action began.
 *
 * - An action that knows when it began (a pressed button) takes `claimFocus()` then and passes
 *   it to `handOffFocus`. The claim is valid only while it is the newest: a newer claim, a
 *   newer action starting (`supersedeFocusClaims`), or the app placing focus somewhere else
 *   for a newer action (`placeFocus`) supersedes it, so an older request that answers late
 *   (a recording) never takes focus from a newer one's result (an answer's feedback).
 * - One that does not (a screen that replaces what was pressed, a route change) hands focus on
 *   only from where focus is no one's: the page itself (`body`), an element that is gone, or
 *   exactly where the app last placed it with no learner change since.
 *
 * What counts as a learner change is what the page can observe: every `focusin` the app did
 * not cause (a click, Tab, a skip link, a screen reader moving system focus), and the window
 * losing focus (the learner went to another window or app; the browser's `focusin` on return
 * counts again). What it cannot observe: a screen reader's virtual cursor or touch exploration
 * that reads the page without moving DOM focus, and anything the learner does in another
 * window before it loses focus. So the rule errs to one side: when the page cannot tell
 * whether the learner moved, it does not move focus, and the caller announces what arrived
 * through its polite live region instead (the recording ready, the answer's outcome), so a
 * declined handoff loses nothing for assistive technology. A virtual cursor that moved without
 * any of these signals can still be overtaken by the handoff of the newest action.
 */
let learnerMoves = 0
/** Bumped by every claim, every newer action and every app placement: only a claim that holds the latest value is valid. */
let latest = 0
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
  window.addEventListener('blur', (event) => {
    // The window itself lost focus: an element's blur does not bubble, and is not a Node's here only when it is the window's.
    if (!(event.target instanceof Node)) learnerMoves += 1
  })
}

/** When an action begins (the learner pressed something): what a handoff for it is measured against. */
export type FocusClaim = { readonly moves: number; readonly at: number }

/** Taken when an action begins, so its handoff later moves focus only if it is still the newest and the learner made no focus change since. */
export function claimFocus(): FocusClaim {
  latest += 1
  return { moves: learnerMoves, at: latest }
}

/** A newer action began that hands no focus on itself (an answer, whose feedback takes focus on its own): every older claim is void. */
export function supersedeFocusClaims(): void {
  latest += 1
}

/** Focuses `target` as the app (not the learner), so a later handoff may move it on; true when it moved. A move supersedes every older claim. */
export function placeFocus(target: HTMLElement): boolean {
  const before = document.activeElement
  placing = target
  try {
    target.focus()
  } finally {
    placing = null
  }
  const moved = document.activeElement === target
  if (moved) {
    placed = { element: target, at: learnerMoves }
    if (before !== target) latest += 1
  }
  return moved
}

/** Whether focus is still the app's to move (see above): for `claim`, or with none, from where it is now. */
export function focusIsUnclaimed(claim?: FocusClaim): boolean {
  if (claim) return claim.at === latest && learnerMoves === claim.moves
  const active = document.activeElement
  if (active === null || active === document.body || !active.isConnected) return true
  return placed !== null && active === placed.element && placed.at === learnerMoves
}

/** Moves focus to `target`, unless the rule above gives it to the learner; true when it moved, false when the caller should announce instead. */
export function handOffFocus(target: HTMLElement | null | undefined, claim?: FocusClaim): boolean {
  if (!target?.isConnected || !focusIsUnclaimed(claim)) return false
  return placeFocus(target)
}
