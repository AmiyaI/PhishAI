import { describe, expect, it } from 'vitest'
import { fragmentId } from './settledScroll.ts'

describe('fragmentId', () => {
  it('decodes the id an address fragment names', () => {
    expect(fragmentId('#demo')).toBe('demo')
    expect(fragmentId('#how-it-works')).toBe('how-it-works')
    expect(fragmentId('#caf%C3%A9')).toBe('café')
  })

  it('names nothing for an empty fragment', () => {
    expect(fragmentId('')).toBeNull()
    expect(fragmentId('#')).toBeNull()
  })

  it('looks up a malformed fragment as written instead of throwing', () => {
    expect(fragmentId('#%')).toBe('%')
    expect(fragmentId('#%E0%A4%A')).toBe('%E0%A4%A')
  })
})
