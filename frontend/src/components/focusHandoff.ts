/**
 * Focus that moves after a wait (a request, a delayed round, a page still loading) belongs to
 * the learner in the meantime. The one rule, for every caller: a programmatic move after a
 * wait happens only for the claim of the action that started the wait, taken when that action
 * happened and kept across the wait, and only while nothing newer happened since and the page
 * saw no focus change by the learner since. There is no handoff without a claim.
 *
 * Two kinds of claim, so every caller says which it holds:
 * - `claimFocus()`, a press: taken in the handler of the control the learner pressed (Start,
 *   See your results, an answer, a recording). Every click on a control (by mouse, touch,
 *   keyboard, switch or screen reader, which all send `click`) is also recorded as the newest
 *   action, before the control's own handler runs, so a press of any other control, even one
 *   that moves no focus (a switch activating the theme toggle), voids every older claim.
 * - `claimArrival()`, an arrival: taken at the moment something arrives that no press here
 *   asked for (a page load, a route change, a round's timer running out). It supersedes
 *   nothing, and any newer press or learner change voids it. As the learner's focus was never
 *   handed to the app, it moves focus only from where focus is no one's: the page itself
 *   (`body`), an element that is gone, or exactly where the app last placed it.
 * A handoff that moves focus keeps its claim, so the screens one action leads to (the page
 * held while a round starts, then the round) may each take focus in turn. The app placing
 * focus on its own (`placeFocus`: a route change, an error over the round) voids every press
 * claim; an arrival needs no such rule, as where the app placed focus is already no one's.
 *
 * What counts as a learner change is what the page can observe: every `focusin` the app did
 * not cause (a click, Tab, a skip link, a screen reader moving system focus), every pointer
 * press (which may move focus, even to `body`, with no `focusin`), and the window losing focus
 * (the learner went to another window or app; the browser's `focusin` on return counts again). What it cannot observe: a screen reader's virtual cursor or touch exploration
 * that reads the page without moving DOM focus, and anything the learner does in another
 * window before it loses focus. So the rule errs to one side: when the page cannot tell
 * whether the learner moved, it does not move focus, and the caller announces what arrived
 * through its polite live region instead (`useFocusHandoff`), so a declined handoff loses
 * nothing for assistive technology. A virtual cursor that moved without any of these signals
 * can still be overtaken by the handoff of the newest action.
 */
let learnerMoves = 0
/** Bumped by every action a control starts and every press claim. */
let presses = 0
/** Bumped by every app placement that moved focus. */
let placements = 0
let placing: Element | null = null
let placed: Element | null = null

/** What activating counts as an action on: the controls a learner presses. */
const CONTROLS = 'button, a[href], input, select, textarea, summary, [role="button"], [role="link"], [role="tab"], [role="menuitem"], [role="radio"], [role="checkbox"]'

function press(): number {
  presses += 1
  return presses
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
      if (control && control.getAttribute('aria-disabled') !== 'true' && !control.matches(':disabled')) press()
    },
    true,
  )
  window.addEventListener('blur', (event) => {
    // The window itself lost focus: an element's blur does not bubble, and is not a Node's here only when it is the window's.
    if (!(event.target instanceof Node)) learnerMoves += 1
  })
}

/**
 * Which action a later handoff belongs to, taken when that action happened: a learner's press
 * (`claimFocus`) or an arrival no press asked for (`claimArrival`). There is no unclaimed handoff.
 */
export type FocusClaim =
  | { readonly kind: 'press'; readonly presses: number; readonly placements: number; readonly moves: number }
  | { readonly kind: 'arrival'; readonly presses: number; readonly moves: number }

/** In the handler of the control the learner pressed: its handoff later moves focus only if nothing newer happened and the learner made no focus change since. */
export function claimFocus(): FocusClaim {
  return { kind: 'press', presses: press(), placements, moves: learnerMoves }
}

/** At the moment something arrives that no press asked for (a page load, a route change, a timer): voided by any newer press or learner change, and it moves focus only from where focus is no one's. */
export function claimArrival(): FocusClaim {
  return { kind: 'arrival', presses, moves: learnerMoves }
}

/** Focuses `target` without counting it as the learner's; true when focus is on it. */
function move(target: HTMLElement, options?: FocusOptions): boolean {
  placing = target
  try {
    target.focus(options)
  } finally {
    placing = null
  }
  const moved = document.activeElement === target
  if (moved) placed = target
  return moved
}

/** Focuses `target` as the app (not the learner), so a later handoff may move it on; true when it moved. A move supersedes every press claim. `options` are the browser's (`preventScroll` where the scroll is someone else's). */
export function placeFocus(target: HTMLElement, options?: FocusOptions): boolean {
  const before = document.activeElement
  const moved = move(target, options)
  if (moved && before !== target) placements += 1
  return moved
}

/** Whether focus is still the app's to move for `claim` (see above). */
export function focusIsUnclaimed(claim: FocusClaim): boolean {
  if (claim.presses !== presses || claim.moves !== learnerMoves) return false
  if (claim.kind === 'press') return claim.placements === placements
  const active = document.activeElement
  return active === null || active === document.body || !active.isConnected || active === placed
}

/**
 * Moves focus to `target` for `claim`, the claim of the action this handoff follows, unless
 * the rule above gives focus to the learner; true when it moved, false when the caller should
 * announce instead. The claim stays valid, for the next screen the same action leads to.
 */
export function handOffFocus(target: HTMLElement | null | undefined, claim: FocusClaim, options?: FocusOptions): boolean {
  if (!target?.isConnected || !focusIsUnclaimed(claim)) return false
  return move(target, options)
}
