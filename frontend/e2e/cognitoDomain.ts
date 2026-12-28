// The Cognito domain a Google or Apple sign-in goes through, mocked at the network boundary: its
// authorize endpoint answers with the redirect Cognito would send after the provider (a code, or an
// error), its token endpoint with tokens, and its logout endpoint with the redirect home. The code
// that talks to it is the real Amplify in the built site. Nothing reaches AWS, Google or Apple.
import type { Page, Route } from '@playwright/test'
import { E2E_COGNITO, E2E_OAUTH_DOMAIN } from './env.ts'
import { json } from './support.ts'

export const GOOGLE_USER = { sub: 'e2e-google-sub', username: 'Google_110169484474386276334', email: 'dana@gmail.com' }

/** What Cognito says when the trigger refused (backend/src/phishai/signin_link.py) or linked the identity. */
export const REFUSED = {
  passwordAccount: 'PreSignUp failed with error PHISHAI_PASSWORD_ACCOUNT_EXISTS: This email already has a PhishAI account that signs in with a password. Sign in with your email and password.',
  signUpClosed: 'PreSignUp failed with error PHISHAI_SIGN_UP_CLOSED: PhishAI is not taking new accounts right now.',
  notVerified: 'PreSignUp failed with error PHISHAI_EMAIL_NOT_VERIFIED: The provider did not confirm this email address.',
  linked: `Already found an entry for username ${GOOGLE_USER.username}`,
}

function base64Url(value: object): string {
  return Buffer.from(JSON.stringify(value)).toString('base64url')
}

function fakeJwt(payload: object): string {
  return `${base64Url({ alg: 'none', typ: 'JWT' })}.${base64Url(payload)}.signature`
}

/** The tokens Cognito's token endpoint returns for a federated sign-in: the access token carries the authorizer's scope. */
function tokens(at: number) {
  const now = Math.floor(at / 1000)
  const claims = { sub: GOOGLE_USER.sub, iat: now, exp: now + 3600, iss: `https://cognito-idp.${E2E_COGNITO.region}.amazonaws.com/${E2E_COGNITO.userPoolId}` }
  return {
    access_token: fakeJwt({
      ...claims,
      token_use: 'access',
      client_id: E2E_COGNITO.clientId,
      username: GOOGLE_USER.username,
      scope: 'openid email aws.cognito.signin.user.admin',
    }),
    id_token: fakeJwt({ ...claims, token_use: 'id', aud: E2E_COGNITO.clientId, email: GOOGLE_USER.email, 'cognito:username': GOOGLE_USER.username }),
    refresh_token: 'e2e-refresh-token',
    token_type: 'Bearer',
    expires_in: 3600,
  }
}

export type DomainAnswer = { code: string } | { error: string; description?: string }

/**
 * `answer` decides what each authorize request comes back with; every request to the domain is
 * recorded. `at` is the time the tokens are issued, for a page whose clock is set.
 */
export async function mockCognitoDomain(page: Page, answer: (attempt: number) => DomainAnswer = () => ({ code: 'e2e-code' }), at = Date.now()) {
  const authorize: URL[] = []
  const tokenBodies: URLSearchParams[] = []
  const logouts: URL[] = []
  await page.route(`https://${E2E_OAUTH_DOMAIN}/**`, async (route: Route) => {
    const url = new URL(route.request().url())
    if (url.pathname === '/oauth2/authorize') {
      authorize.push(url)
      const back = new URL(url.searchParams.get('redirect_uri') ?? '')
      const reply = answer(authorize.length)
      if ('code' in reply) back.searchParams.set('code', reply.code)
      else {
        back.searchParams.set('error', reply.error)
        if (reply.description) back.searchParams.set('error_description', reply.description)
      }
      back.searchParams.set('state', url.searchParams.get('state') ?? '')
      // A page that moves on to the callback (as Cognito's redirect does), so the callback
      // is a request of its own and gets the site's headers, Content-Security-Policy included.
      const target = back.toString().replaceAll('&', '&amp;').replaceAll('"', '&quot;')
      return route.fulfill({ status: 200, contentType: 'text/html', body: `<meta http-equiv="refresh" content="0;url=${target}">` })
    }
    if (url.pathname === '/oauth2/token') {
      tokenBodies.push(new URLSearchParams(route.request().postData() ?? ''))
      return json(route, tokens(at))
    }
    if (url.pathname === '/logout') {
      logouts.push(url)
      return route.fulfill({ status: 302, headers: { location: url.searchParams.get('logout_uri') ?? '/' } })
    }
    return route.fulfill({ status: 404 })
  })
  return { authorize, tokenBodies, logouts }
}

/** The access tokens this browser keeps: none when nobody is signed in. */
export const storedSessions = (page: Page) => page.evaluate(() => Object.keys(window.localStorage).filter((key) => key.endsWith('.accessToken')))
