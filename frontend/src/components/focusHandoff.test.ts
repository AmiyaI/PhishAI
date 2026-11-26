// The focus ownership rule (focusHandoff.ts): a move after a wait happens only for the newest
// action, and only if the learner made no focus change the page can see since it began.
import { afterEach, beforeEach, describe, expect, it } from 'vitest'
import { claimArrival, claimFocus, focusIsUnclaimed, handOffFocus, placeFocus } from './focusHandoff.ts'

function button(name: string): HTMLButtonElement {
  const element = document.createElement('button')
  element.textContent = name
  document.body.append(element)
  return element
}

/** What the browser does when the learner switches to another window or app, and comes back to the same element. */
function leaveWindow() {
  window.dispatchEvent(new FocusEvent('blur'))
}
function returnToWindow(element: HTMLElement) {
  window.dispatchEvent(new FocusEvent('focus'))
  element.dispatchEvent(new FocusEvent('focus'))
  element.dispatchEvent(new FocusEvent('focusin', { bubbles: true }))
}

describe('focus handoff', () => {
  let pressed: HTMLButtonElement
  let target: HTMLButtonElement
  let newer: HTMLButtonElement
  beforeEach(() => {
    pressed = button('Pressed')
    target = button('Target')
    newer = button('Newer')
    pressed.focus()
  })
  afterEach(() => {
    document.body.replaceChildren()
  })

  it('hands focus on for an action whose learner made no focus change', () => {
    const claim = claimFocus()
    expect(handOffFocus(target, claim)).toBe(true)
    expect(target).toHaveFocus()
  })

  it('keeps focus where the learner moved it, even back to where it was', () => {
    const claim = claimFocus()
    newer.focus()
    pressed.focus()
    expect(handOffFocus(target, claim)).toBe(false)
    expect(pressed).toHaveFocus()
  })

  it('a newer claim supersedes an older one', () => {
    const older = claimFocus()
    const latest = claimFocus()
    expect(focusIsUnclaimed(older)).toBe(false)
    expect(handOffFocus(target, older)).toBe(false)
    expect(pressed).toHaveFocus()
    expect(handOffFocus(target, latest)).toBe(true)
  })

  it('the app placing focus for a newer action supersedes older claims, with no learner focus change at all', () => {
    const older = claimFocus()
    placeFocus(newer)
    expect(handOffFocus(target, older)).toBe(false)
    expect(newer).toHaveFocus()
  })

  it('placing focus where it already is moves nothing, so it supersedes nothing', () => {
    const claim = claimFocus()
    placeFocus(pressed)
    expect(handOffFocus(target, claim)).toBe(true)
  })

  it('leaving the window counts as a change: focus is not moved while the learner may be elsewhere', () => {
    const claim = claimFocus()
    leaveWindow()
    expect(handOffFocus(target, claim)).toBe(false)
    expect(pressed).toHaveFocus()
  })

  it('leaving the window and coming back to the same element counts too', () => {
    const claim = claimFocus()
    leaveWindow()
    returnToWindow(pressed)
    expect(handOffFocus(target, claim)).toBe(false)
    expect(pressed).toHaveFocus()
  })

  it('an arrival moves focus only from the page, a gone element, or where the app placed it, and never after a learner change since it was taken', () => {
    placeFocus(target)
    const arrival = claimArrival()
    expect(focusIsUnclaimed(arrival)).toBe(true)
    // The pressed control replaced by what it led to: focus falls to the page, nobody's.
    target.remove()
    expect(focusIsUnclaimed(arrival)).toBe(true)
    // But not once the learner left the window meanwhile, nor after they came back.
    leaveWindow()
    expect(focusIsUnclaimed(arrival)).toBe(false)
    returnToWindow(document.body)
    expect(focusIsUnclaimed(arrival)).toBe(false)
  })

  it('an arrival never moves focus from where the learner has it', () => {
    const arrival = claimArrival()
    expect(handOffFocus(target, arrival)).toBe(false)
    expect(pressed).toHaveFocus()
  })

  it('an arrival takes nothing from an older press, and the app placing focus does not void it', () => {
    const claim = claimFocus()
    const arrival = claimArrival()
    expect(focusIsUnclaimed(claim)).toBe(true)
    placeFocus(target)
    expect(focusIsUnclaimed(claim)).toBe(false)
    expect(handOffFocus(newer, arrival)).toBe(true)
  })

  it('a press of any other control voids an older claim, even one that moves no focus (a switch, a screen reader)', () => {
    const claim = claimFocus()
    pressed.remove()
    const arrival = claimArrival()
    newer.click()
    expect(document.activeElement).toBe(document.body)
    expect(handOffFocus(target, claim)).toBe(false)
    expect(handOffFocus(target, arrival)).toBe(false)
    expect(document.activeElement).toBe(document.body)
  })

  it('a handoff keeps its claim, so the next screen the same action leads to may take focus too', () => {
    const claim = claimFocus()
    expect(handOffFocus(target, claim)).toBe(true)
    expect(handOffFocus(newer, claim)).toBe(true)
    expect(newer).toHaveFocus()
  })

  it('there is no handoff without a claim', () => {
    // @ts-expect-error null is not a claim: every handoff names the action it follows.
    expect(() => handOffFocus(target, null)).toThrow()
    expect(pressed).toHaveFocus()
  })

  it('a press of a control starts the newest action: an older claim is void', () => {
    const older = claimFocus()
    pressed.click()
    expect(focusIsUnclaimed(older)).toBe(false)
  })

  it('a press of a locked control starts nothing', () => {
    const claim = claimFocus()
    pressed.setAttribute('aria-disabled', 'true')
    pressed.click()
    expect(handOffFocus(target, claim)).toBe(true)
  })

  it('a pointer press counts as a learner change, even one that moves focus to the page with no focusin', () => {
    const claim = claimFocus()
    const arrival = claimArrival()
    document.body.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true }))
    pressed.blur()
    expect(handOffFocus(target, claim)).toBe(false)
    expect(handOffFocus(target, arrival)).toBe(false)
  })
})
