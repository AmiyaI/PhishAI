// The sign up form checks the user pool's password policy before calling
// Cognito. This keeps the two in step: it reads password_policy from the
// Terraform that creates the pool and compares it with the app's copy.
import { existsSync, readFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'
import { PASSWORD_POLICY } from '../src/features/auth/validation.ts'

const COGNITO_TF = new URL('../../infra/cognito.tf', import.meta.url)

/** The attributes of the password_policy block, as raw strings. */
function terraformPasswordPolicy(source: string): Record<string, string> {
  const block = /password_policy\s*\{([^}]*)\}/.exec(source)?.[1]
  if (block === undefined) throw new Error('infra/cognito.tf has no password_policy block.')
  return Object.fromEntries([...block.matchAll(/^\s*(\w+)\s*=\s*(\S+)\s*$/gm)].map(([, key = '', value = '']) => [key, value]))
}

// infra/cognito.tf arrives with the infrastructure change; until both are on
// the same branch this suite reports as skipped rather than passing.
describe.skipIf(!existsSync(COGNITO_TF))('password policy', () => {
  it('matches the user pool in infra/cognito.tf', () => {
    const policy = terraformPasswordPolicy(readFileSync(COGNITO_TF, 'utf8'))
    expect({
      minLength: Number(policy.minimum_length),
      requireLowercase: policy.require_lowercase === 'true',
      requireUppercase: policy.require_uppercase === 'true',
      requireNumbers: policy.require_numbers === 'true',
      requireSymbols: policy.require_symbols === 'true',
    }).toEqual(PASSWORD_POLICY)
  })
})
