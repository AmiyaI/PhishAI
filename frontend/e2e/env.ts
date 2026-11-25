// Values baked into the e2e builds. Nothing here is real: the API host uses the
// reserved .test TLD and every request to it, and to Cognito, is intercepted.
export const E2E_API_URL = 'https://api.phishai.test'

export const E2E_COGNITO = {
  userPoolId: 'us-east-1_E2Etest00',
  clientId: 'e2etestclient0000000000000',
  region: 'us-east-1',
}

/** Host of the presigned audio URLs the e2e API mock returns (src/test/fixtures.ts). */
export const E2E_AUDIO_ORIGIN = 'https://audio.phishai.test'

/**
 * The badge art's review sheet (src/test/badgeSheet), served by the dev server on this port only
 * while the review screenshots are captured (SCREENSHOTS=1): it is never part of a build.
 */
export const BADGE_SHEET_PORT = 4179
export const BADGE_SHEET_URL = `http://localhost:${String(BADGE_SHEET_PORT)}/src/test/badgeSheet/index.html`

/**
 * The Cognito domain the accounts build signs in with Google and Apple through. Every
 * request to it (the authorize redirect, the token exchange, the logout) is intercepted
 * (e2e/social-sign-in.spec.ts); nothing reaches AWS, Google or Apple.
 */
export const E2E_OAUTH_DOMAIN = 'phishai-e2e-signin.auth.us-east-1.amazoncognito.com'
