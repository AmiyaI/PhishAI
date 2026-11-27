import { afterEach, describe, expect, it, vi } from 'vitest'
import { setStrictForTests, styleClass } from './styleClass.ts'

afterEach(() => {
  setStrictForTests(true)
  vi.restoreAllMocks()
})

describe('a style that is refused', () => {
  it('throws in tests and in the build, so it is found at once', () => {
    expect(() => styleClass({ color: 'red; background:url(/x)' })).toThrow(/styleClass/)
  })

  it("is reported and skipped in a visitor's browser, so a bad value cannot take a page down", () => {
    setStrictForTests(false)
    const reported = vi.spyOn(console, 'error').mockImplementation(() => undefined)
    expect(styleClass({ color: 'red; background:url(/x)' })).toBe('')
    expect(styleClass({ transitionDelay: 'expression(1)' })).toBe('')
    expect(reported).toHaveBeenCalledTimes(2)
    // A good style is unaffected.
    expect(styleClass({ transitionDelay: '80ms' })).toMatch(/^s-[0-9a-f]{14}$/)
  })
})
