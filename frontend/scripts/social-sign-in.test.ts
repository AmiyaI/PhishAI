// Social sign-in is configured in three places that must agree: the site
// (src/auth/redirect.ts), the Cognito app client and providers
// (infra/cognito.tf) and the pre sign-up trigger
// (backend/src/phishai/signin_link.py). Cognito accepts only the exact callback
// and sign-out URLs and the scopes the client allows, and the site recognises
// the trigger's refusal by its code, so a drift here fails a sign-in in
// production. This reads the other two files and fails on any difference.
import { readFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'
import { CALLBACK_PATH, OAUTH_SCOPES, PASSWORD_ACCOUNT_CODE, SIGNED_OUT_PATH, SOCIAL_PROVIDERS } from '../src/auth/redirect.ts'

const read = (path: string) => readFileSync(new URL(path, import.meta.url), 'utf8')
const COGNITO_TF = read('../../infra/cognito.tf')
const MAIN_TF = read('../../infra/main.tf')
const TRIGGER = read('../../backend/src/phishai/signin_link.py')

function one(text: string, pattern: RegExp): string {
  const matches = [...text.matchAll(pattern)]
  expect(matches, `exactly one match of ${String(pattern)}`).toHaveLength(1)
  return matches[0]?.[1] ?? ''
}

describe('social sign-in agrees across the site, the infrastructure and the trigger', () => {
  it('redirects to the callback route and signs out to the path the app client allows', () => {
    expect(one(COGNITO_TF, /oauth_callback_urls\s*=\s*\[for o in local\.oauth_site_origins : "\$\{o\}([^"]*)"\]/g)).toBe(CALLBACK_PATH)
    expect(one(COGNITO_TF, /oauth_logout_urls\s*=\s*\[for o in local\.oauth_site_origins : "\$\{o\}([^"]*)"\]/g)).toBe(SIGNED_OUT_PATH)
  })

  it('asks for exactly the scopes the app client allows, including the one the authorizer requires', () => {
    const scopes = one(COGNITO_TF, /oauth_scopes\s*=\s*\[([^\]]*)\]/g)
      .split(',')
      .map((entry) => entry.trim())
    const accessTokenScope = one(MAIN_TF, /access_token_scope\s*=\s*"([^"]+)"/g)
    const resolved = scopes.map((entry) => (entry === 'local.access_token_scope' ? accessTokenScope : JSON.parse(entry) as string))
    expect(resolved).toEqual([...OAUTH_SCOPES])
    expect(OAUTH_SCOPES).toContain(accessTokenScope)
  })

  it('names the same providers', () => {
    const site = [...COGNITO_TF.matchAll(/\? \{ (\w+) = "(\w+)" \}/g)].map((match) => [match[1], match[2]])
    expect(site).toEqual([
      ['google', 'Google'],
      ['apple', 'SignInWithApple'],
    ])
    expect(site.map(([name]) => name)).toEqual([...SOCIAL_PROVIDERS])
    // The trigger knows each Cognito provider by its user name prefix, in lower case.
    expect(one(TRIGGER, /^PROVIDERS: Final = (\{.*\})$/gm)).toBe('{"google": "Google", "signinwithapple": "SignInWithApple"}')
  })

  it('recognises the trigger\'s refusal by its code', () => {
    expect(one(TRIGGER, /^REFUSED_CODE: Final = "([A-Z_]+)"$/gm)).toBe(PASSWORD_ACCOUNT_CODE)
  })
})
