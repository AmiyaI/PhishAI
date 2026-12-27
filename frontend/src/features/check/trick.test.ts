import { describe, expect, it } from 'vitest'
import { check, type Result } from './check.ts'

function resultOf(text: string): Result {
  const checked = check(text)
  if (checked.kind !== 'result') throw new Error(`${text} has no result`)
  return checked.result
}

/** The borrowed name as it is written, and the letters in it that are not what they seem. */
function marked(text: string) {
  const { trick, shown } = resultOf(text)
  if (!trick) return null
  const written = shown[trick.part]
  return { part: trick.part, name: written.slice(trick.start, trick.end), letters: trick.letters.map((at) => written[at]).join('') }
}

describe('where the borrowed name stands in the address', () => {
  it.each([
    ['https://www.paypal.com.account-check.example/signin', { part: 'before', name: 'paypal.com', letters: '' }],
    ['https://paypal.account-check.example/signin', { part: 'before', name: 'paypal', letters: '' }],
    ['https://www.paypa1.example/', { part: 'domain', name: 'paypa1', letters: '1' }],
    ['https://paypa1-secure.com/login', { part: 'domain', name: 'paypa1', letters: '1' }],
    ['https://paypal-security-verify.com/', { part: 'domain', name: 'paypal', letters: '' }],
    ['https://bank-of-america-alert.com/', { part: 'domain', name: 'bank-of-america', letters: '' }],
    ['https://micros0ftonline-login.com/', { part: 'domain', name: 'micros0ft', letters: '0' }],
    ['service@paypal.com.account-check.example', { part: 'before', name: 'paypal.com', letters: '' }],
    ['https://paypal.vercel.app/login', { part: 'domain', name: 'paypal', letters: '' }],
    // The mailbox is the scammer's to name; the domain behind it is Google's.
    ['PayPal Support <paypal.support@gmail.com>', { part: 'before', name: 'paypal', letters: '' }],
    ['paypa1.support@gmail.com', { part: 'before', name: 'paypa1', letters: '1' }],
    ['bank-of-america-alerts@gmail.com', { part: 'before', name: 'bank-of-america', letters: '' }],
  ])('%s', (text, expected) => {
    expect(marked(text)).toEqual(expected)
  })

  it.each([
    'https://www.chase.com/',
    'https://unknown-shop.example/',
    'https://192.0.2.7/paypal',
    'someone@gmail.com',
    'https://www.amazon.co.uk/',
    // Another alphabet is written in code here, so there is no letter to point at.
    'https://xn--pypal-4ve.com/',
  ])('%s has none', (text) => {
    expect(marked(text)).toBeNull()
  })
})
