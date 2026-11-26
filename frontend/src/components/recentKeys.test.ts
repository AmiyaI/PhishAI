import { describe, expect, it } from 'vitest'
import { RecentKeys } from './recentKeys.ts'

describe('recent keys', () => {
  it('holds at most its limit: the newest stay, the oldest go first, and a key added again is the newest', () => {
    const keys = new RecentKeys(4)
    for (const key of ['a', 'b', 'c', 'd', 'e', 'f']) keys.add(key)
    expect(keys.size).toBe(4)
    expect(['a', 'b', 'c', 'd', 'e', 'f'].filter((key) => keys.has(key))).toEqual(['c', 'd', 'e', 'f'])
    keys.add('c')
    keys.add('g')
    expect(['c', 'd', 'e', 'f', 'g'].filter((key) => keys.has(key))).toEqual(['c', 'e', 'f', 'g'])
  })
})
