/**
 * Focus that moves after a wait (a request, a delayed round, a page still loading) belongs to
 * the learner in the meantime. The one rule, for every caller: a programmatic move after an
 * await happens only for the newest action, and only if the page saw no focus change by the
 * learner since that action began.
 *
 * - An action begins when the learner activates a control: every click on a control (by
 *   mouse, touch, keyboard, switch or screen reader, which all send `click`) is recorded as the
 *   newest action, before the control's own handler runs. A handler that hands focus on later
 *   takes `claimFocus()` and passes it to `handOffFocus`. The claim is valid only while it is
 *   the newest: a newer claim, a newer action, or the app placing focus somewhere else
 *   (`placeFocus`) supersedes it, so an older request that answers late (a recording) never
 *   takes focus from a newer one's result (an answer's feedback), nor the other way round.
 * - `handOffFocus` takes the claim as a required argument. A caller with none (`null`: a screen
 *   that replaces what was pressed, such as the round after Start, or a page reached by a
 *   route) is measured against the newest action instead: it hands focus on only if the page
 *   saw no learner change since that action began (or since the app last placed focus), and
 *   only from where focus is no one's: the page itself (`body`), an element that is gone, or
 *   exactly where the app last placed it. A pressed control that was replaced leaves focus on
 *   `body`, so without that first condition a learner who left meanwhile would be pulled back.
 *
 * What counts as a learner change is what the page can observe: every `focusin` the app did
 * not cause (a click, Tab, a skip link, a screen reader moving system focus), every pointer
 * press (which may move focus, even to `body`, with no `focusin`), and the window losing focus
 * (the learner went to another window or app; the browser's `focusin` on return counts again). What it cannot observe: a screen reader's virtual cursor or touch exploration
 * that reads the page without moving DOM focus, and anything the learner does in another
 * window before it loses focus. So the rule errs to one side: when the page cannot tell
 * whether the learner moved, it does not move focus, and the caller announces what arrived
 * through its polite live region instead (the recording ready, the answer's outcome), so a
 * declined handoff loses nothing for assistive technology. A virtual cursor that moved without
 * any of these signals can still be overtaken by the handoff of the newest action.
 */
let learnerMoves = 0
/** Bumped by every claim, every action a control starts and every app placement that moved focus. */
let latest = 0
/** The newest action (or app placement): its sequence number and the learner changes seen when it began. */
let newest: FocusClaim = { moves: 0, at: 0 }
let placing: Element | null = null
let placed: Element | null = null

/** What activating counts as an action on: the controls a learner presses. */
const CONTROLS = 'button, a[href], input, select, textarea, summary, [role="button"], [role="link"], [role="tab"], [role="menuitem"], [role="radio"], [role="checkbox"]'

function begin(): FocusClaim {
  latest += 1
  newest = { moves: learnerMoves, at: latest }
  return newest
}

if (typeof document !== 'undefined') {
  document.addEventListener(
    'focusin',
    (event) => {
      if (event.target !== placing) learnerMoves += 1
    },
    true,
  )
  document.addEventListener(
    'pointerdown',
    () => {
      learnerMoves += 1
    },
    true,
  )
  // Captured, so the action is recorded before the control's own handler takes its claim.
  document.addEventListener(
    'click',
    (event) => {
      const control = event.target instanceof Element ? event.target.closest(CONTROLS) : null
      // A press of a locked control (aria-disabled while its action is on the way) starts nothing.
      if (control && control.getAttribute('aria-disabled') !== 'true' && !control.matches(':disabled')) begin()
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
  return begin()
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
    placed = target
    if (before !== target) begin()
  }
  return moved
}

/** Whether focus is still the app's to move (see above): for `claim`, or with none, against the newest action and from where focus is now. */
export function focusIsUnclaimed(claim: FocusClaim | null): boolean {
  if (claim) return claim.at === latest && learnerMoves === claim.moves
  if (learnerMoves !== newest.moves) return false
  const active = document.activeElement
  return active === null || active === document.body || !active.isConnected || active === placed
}

/**
 * Moves focus to `target`, unless the rule above gives it to the learner; true when it moved,
 * false when the caller should announce instead. `claim` is required: the claim of the action
 * this handoff follows, or null only where no claim exists (see above).
 */
export function handOffFocus(target: HTMLElement | null | undefined, claim: FocusClaim | null): boolean {
  if (!target?.isConnected || !focusIsUnclaimed(claim)) return false
  return placeFocus(target)
}
