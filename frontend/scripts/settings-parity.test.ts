import { readFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'
import { SIGNUP_MODES } from '../src/config/env.ts'

// infra/function-contract.json states once which sign up modes exist; Terraform's
// signup_mode, the function's SIGNUP_MODE and this build's VITE_SIGNUP_MODE all take
// exactly those, so none accepts a value another would refuse.
const contract = JSON.parse(readFileSync(new URL('../../infra/function-contract.json', import.meta.url), 'utf8')) as {
  settings: { choices: Record<string, string[]> }
}

describe('the build settings the stack states', () => {
  it('accept exactly the sign up modes of function-contract.json', () => {
    expect([...SIGNUP_MODES].sort()).toEqual([...(contract.settings.choices.SIGNUP_MODE ?? [])].sort())
  })
})
