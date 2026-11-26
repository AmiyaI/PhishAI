import { afterEach, describe, expect, it } from 'vitest'
import { lockScroll } from './scrollLock.ts'

afterEach(() => {
  document.body.style.overflow = ''
})

describe('scroll lock', () => {
  it('holds the page while any holder is open, and restores it exactly when the last lets go', () => {
    document.body.style.overflow = 'clip'
    const menu = lockScroll()
    expect(document.body.style.overflow).toBe('hidden')
    const dialog = lockScroll()
    menu()
    // The dialog still holds it.
    expect(document.body.style.overflow).toBe('hidden')
    dialog()
    expect(document.body.style.overflow).toBe('clip')
  })

  it('ignores a release called twice, so it never frees another holder’s lock', () => {
    const first = lockScroll()
    const second = lockScroll()
    first()
    first()
    expect(document.body.style.overflow).toBe('hidden')
    second()
    expect(document.body.style.overflow).toBe('')
  })
})
