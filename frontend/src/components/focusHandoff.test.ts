// The focus ownership rule (focusHandoff.ts): a move after a wait happens only for the newest
// action, and only if the learner made no focus change the page can see since it began.
import { afterEach, beforeEach, describe, expect, it } from 'vitest'
import { claimFocus, focusIsUnclaimed, handOffFocus, placeFocus } from './focusHandoff.ts'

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

  it('without a claim, moves only from the page, a gone element, or where the app placed it with no change since', () => {
    placeFocus(target)
    expect(focusIsUnclaimed()).toBe(true)
    leaveWindow()
    expect(focusIsUnclaimed()).toBe(false)
    target.remove()
    expect(focusIsUnclaimed()).toBe(true)
  })
})
