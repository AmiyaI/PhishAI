// The E2E_SHARD value CI sets on each end to end machine (e2e/shard.ts).
import { describe, expect, it } from 'vitest'
import { parseShard } from '../e2e/shard.ts'

describe('the end to end shard', () => {
  it('runs the whole suite when unset', () => {
    expect(parseShard(undefined)).toBeNull()
    expect(parseShard('')).toBeNull()
  })

  it('reads this shard of that many', () => {
    expect(parseShard('1/4')).toEqual({ current: 1, total: 4 })
    expect(parseShard('4/4')).toEqual({ current: 4, total: 4 })
    expect(parseShard('1/1')).toEqual({ current: 1, total: 1 })
  })

  it.each(['0/4', '5/4', '1/0', '1', '1/', '/4', ' 1/4', '1/4 ', '1 / 4', 'a/b', '-1/4', '1.5/4', '01/4', 'Infinity/4', '1/Infinity'])('refuses %j', (value) => {
    expect(() => parseShard(value)).toThrow(/E2E_SHARD/)
  })

  it.each([
    // Past Number.MAX_SAFE_INTEGER the two round to the same number, so "current <= total" would pass.
    '9007199254740993/9007199254740992',
    `1/${'9'.repeat(309)}`, // Number() makes this Infinity
    `${'9'.repeat(309)}/${'9'.repeat(309)}`,
  ])('refuses a number too large to hold exactly (%s)', (value) => {
    expect(() => parseShard(value)).toThrow(/E2E_SHARD/)
  })

  it('accepts the largest exact number', () => {
    expect(parseShard('9007199254740991/9007199254740991')).toEqual({ current: Number.MAX_SAFE_INTEGER, total: Number.MAX_SAFE_INTEGER })
  })
})
