import { describe, expect, it } from 'vitest'
import { splitByEvidence } from './highlight.ts'

describe('splitByEvidence', () => {
  it('returns the whole text when there is no evidence', () => {
    expect(splitByEvidence('Hello there', [])).toEqual([{ text: 'Hello there', flag: null }])
  })

  it('marks each occurrence with the index of its red flag', () => {
    expect(splitByEvidence('Act within 24 hours at bank-login.test', ['bank-login.test', 'within 24 hours'])).toEqual([
      { text: 'Act ', flag: null },
      { text: 'within 24 hours', flag: 1 },
      { text: ' at ', flag: null },
      { text: 'bank-login.test', flag: 0 },
    ])
  })

  it('falls back to a case insensitive match and keeps the original casing', () => {
    expect(splitByEvidence('URGENT: verify now', ['urgent'])).toEqual([
      { text: 'URGENT', flag: 0 },
      { text: ': verify now', flag: null },
    ])
  })

  it('keeps case insensitive matches on the right characters when lowercasing changes the length', () => {
    // 'İ' lowercases to two UTF-16 units, which would shift every later offset.
    expect(splitByEvidence('İstanbul office: URGENT wire', ['urgent'])).toEqual([
      { text: 'İstanbul office: ', flag: null },
      { text: 'URGENT', flag: 0 },
      { text: ' wire', flag: null },
    ])
  })

  it('marks repeated occurrences', () => {
    expect(splitByEvidence('code, code', ['code'])).toEqual([
      { text: 'code', flag: 0 },
      { text: ', ', flag: null },
      { text: 'code', flag: 0 },
    ])
  })

  it('prefers the longer match when two pieces of evidence overlap', () => {
    expect(splitByEvidence('your account will be suspended', ['account', 'account will be suspended'])).toEqual([
      { text: 'your ', flag: null },
      { text: 'account will be suspended', flag: 1 },
    ])
  })

  it('ignores blank evidence', () => {
    expect(splitByEvidence('abc', ['', '   '])).toEqual([{ text: 'abc', flag: null }])
  })

  it('treats evidence as plain text, not a pattern', () => {
    expect(splitByEvidence('Pay $5.00 (now)', ['$5.00 (now)'])).toEqual([
      { text: 'Pay ', flag: null },
      { text: '$5.00 (now)', flag: 0 },
    ])
  })
})

