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

  it.each(['0/4', '5/4', '1/0', '1', '1/', '/4', ' 1/4', '1/4 ', '1 / 4', 'a/b', '-1/4', '1.5/4', '01/4'])('refuses %j', (value) => {
    expect(() => parseShard(value)).toThrow(/E2E_SHARD/)
  })
})
