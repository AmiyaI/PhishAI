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

  it('without a claim, moves only from the page, a gone element, or where the app placed it, and never after a learner change since the newest action', () => {
    placeFocus(target)
    expect(focusIsUnclaimed(null)).toBe(true)
    // The pressed control replaced by what it led to: focus falls to the page, nobody's.
    target.remove()
    expect(focusIsUnclaimed(null)).toBe(true)
    // But not once the learner left the window meanwhile, nor after they came back.
    leaveWindow()
    expect(focusIsUnclaimed(null)).toBe(false)
    returnToWindow(document.body)
    expect(focusIsUnclaimed(null)).toBe(false)
  })

  it('a press of a control starts the newest action: an older claim is void, and a handoff with none is measured from the press', () => {
    const older = claimFocus()
    pressed.click()
    expect(focusIsUnclaimed(older)).toBe(false)
    pressed.remove()
    expect(handOffFocus(target, null)).toBe(true)
  })

  it('a press of a locked control starts nothing', () => {
    const claim = claimFocus()
    pressed.setAttribute('aria-disabled', 'true')
    pressed.click()
    expect(handOffFocus(target, claim)).toBe(true)
  })

  it('a pointer press counts as a learner change, even one that moves focus to the page with no focusin', () => {
    const claim = claimFocus()
    document.body.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true }))
    pressed.blur()
    expect(handOffFocus(target, claim)).toBe(false)
    expect(handOffFocus(target, null)).toBe(false)
  })
})
