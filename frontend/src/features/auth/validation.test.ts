import { describe, expect, it } from 'vitest'
import { PASSWORD_HINT, PASSWORD_POLICY, newPasswordError } from './validation.ts'

describe('newPasswordError', () => {
  it('accepts a password that meets the Cognito policy', () => {
    expect(newPasswordError('Correct horse 1!')).toBeNull()
    expect(newPasswordError('Abcdefghij1-')).toBeNull()
  })

  it('asks for a password when there is none', () => {
    expect(newPasswordError('')).toBe('Choose a password.')
  })

  it('rejects what Cognito would reject, before the round trip', () => {
    expect(newPasswordError('Passw0rds')).toBe(`Use at least ${PASSWORD_POLICY.minLength} characters.`)
    expect(newPasswordError('Passw0rdsxyz')).toBe('Add a symbol.')
    expect(newPasswordError('passw0rd-xyz')).toBe('Add an uppercase letter.')
    expect(newPasswordError('PASSW0RD-XYZ')).toBe('Add a lowercase letter.')
    expect(newPasswordError('password-xyz')).toBe('Add an uppercase letter and a number.')
    expect(newPasswordError('passwordsxyz')).toBe('Add an uppercase letter, a number and a symbol.')
  })

  it('counts every symbol Cognito accepts, and a space inside the password', () => {
    for (const symbol of '^$*.[]{}()?"!@#%&/\\,><\':;|_~`=+- ') {
      expect(newPasswordError(`Abcdefghij1${symbol}x`), symbol).toBeNull()
    }
  })

  it('rejects a space at the start or end, as Cognito does', () => {
    expect(newPasswordError(' Correct horse 1!')).toBe('Remove the space at the start or end.')
    expect(newPasswordError('Correct horse 1! ')).toBe('Remove the space at the start or end.')
  })

  it('describes the same policy in the hint', () => {
    expect(PASSWORD_HINT).toBe(
      `Use at least ${PASSWORD_POLICY.minLength} characters, with upper and lower case letters, a number and a symbol.`,
    )
  })
})
