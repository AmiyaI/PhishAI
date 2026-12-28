import { defineConfig, devices } from '@playwright/test'
import { BADGE_SHEET_PORT, BADGE_SHEET_URL, E2E_API_URL, E2E_AUDIO_ORIGIN, E2E_COGNITO, E2E_OAUTH_DOMAIN } from './e2e/env.ts'
import { parseShard } from './e2e/shard.ts'

const AUTH_PORT = 4173
const PUBLIC_PORT = 4174
const WAITLIST_PORT = 4175
const TEAM_PORT = 4176
const SOCIAL_PORT = 4177
const SOCIAL_WAITLIST_PORT = 4178
/** The policy tests that are about styles and markup, which the other engines run; the sound and media tests rely on Chromium's audio behaviour. */
const ENGINE_CSP_TESTS = /the public site runs under the deployed policy|per element styles added at run time|company logos and brand colours/
/** The specs the policy projects of the other two engines run: the policy tests above, and every public page of each build variant. */
const ENGINE_CSP_SPECS = /csp\.spec\.ts|public-pages\.spec\.ts/

/** Builds the app with the given environment into its own folder and serves it with vite preview. */
function server(port: number, outDir: string, env: Record<string, string>) {
  const origin = `http://localhost:${port}`
  return {
    command: `pnpm exec vite build --outDir ${outDir} --emptyOutDir && pnpm exec vite preview --outDir ${outDir} --port ${port} --strictPort`,
    url: origin,
    reuseExistingServer: false,
    timeout: 120_000,
    env: { VITE_API_URL: E2E_API_URL, VITE_SITE_URL: origin, VITE_AUDIO_MEDIA_ORIGINS: E2E_AUDIO_ORIGIN, VITE_ENVIRONMENT: 'prod', VITE_SIGNUP_MODE: 'open', ...env },
  }
}

const desktop = { ...devices['Desktop Chrome'], viewport: { width: 1280, height: 800 } }
const phone = { ...devices['Desktop Chrome'], viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true }

// In CI each shard writes a blob report, and the frontend-e2e-report job merges them into
// one HTML report (.github/workflows/ci.yml); unsharded CI writes the HTML report itself.
const shard = parseShard(process.env.E2E_SHARD)

const looks = [
  { name: 'desktop-dark', use: { ...desktop, colorScheme: 'dark' as const } },
  { name: 'desktop-light', use: { ...desktop, colorScheme: 'light' as const } },
  { name: 'phone-dark', use: { ...phone, colorScheme: 'dark' as const } },
  { name: 'phone-light', use: { ...phone, colorScheme: 'light' as const } },
]

export default defineConfig({
  testDir: './e2e',
  fullyParallel: true,
  forbidOnly: Boolean(process.env.CI),
  retries: process.env.CI ? 1 : 0,
  shard,
  reporter: process.env.CI ? [['github'], shard ? ['blob'] : ['html', { open: 'never' }]] : [['list']],
  use: {
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
  projects: [
    // The site as deployed with accounts enabled.
    ...looks.map((look) => ({
      ...look,
      testIgnore: /public-only(-seo)?\.spec\.ts|scroll-fallback\.spec\.ts|waitlist(-seo|-screenshots)?\.spec\.ts|team(-screenshots)?\.spec\.ts|social-(sign-in|signup-closed)\.spec\.ts/,
      use: { ...look.use, baseURL: `http://localhost:${AUTH_PORT}` },
    })),
    // A real browser without scroll driven animations (Firefox with them switched off), for the
    // path where the envelope scene plays once as it scrolls into view instead.
    {
      name: 'firefox-no-scroll-timeline',
      testMatch: /scroll-fallback\.spec\.ts/,
      use: {
        ...devices['Desktop Firefox'],
        viewport: { width: 1280, height: 800 },
        colorScheme: 'dark' as const,
        baseURL: `http://localhost:${AUTH_PORT}`,
        launchOptions: { firefoxUserPrefs: { 'layout.css.scroll-driven-animations.enabled': false } },
      },
    },
    // The focus timer in Firefox as well as Chromium (the four looks above run it in Chromium): its clock, storage events between tabs and live regions are the browser's own.
    {
      name: 'firefox-focus-timer',
      testMatch: /focus-timer\.spec\.ts/,
      use: { ...devices['Desktop Firefox'], viewport: { width: 1280, height: 800 }, colorScheme: 'dark' as const, baseURL: `http://localhost:${AUTH_PORT}` },
    },
    // The policy and the per element styles in the other two engines: the page adds rules through the
    // stylesheet object model, which each engine must allow under style-src 'self' (src/site/styleClass.ts).
    {
      name: 'csp-firefox',
      testMatch: ENGINE_CSP_SPECS,
      grep: ENGINE_CSP_TESTS,
      use: { ...devices['Desktop Firefox'], viewport: { width: 1280, height: 800 }, colorScheme: 'dark' as const, baseURL: `http://localhost:${String(AUTH_PORT)}` },
    },
    {
      name: 'csp-webkit',
      testMatch: ENGINE_CSP_SPECS,
      grep: ENGINE_CSP_TESTS,
      use: { ...devices['Desktop Safari'], viewport: { width: 1280, height: 800 }, colorScheme: 'dark' as const, baseURL: `http://localhost:${String(AUTH_PORT)}` },
    },
    // Every public page of the other two builds in the other two engines, under the policy.
    ...[
      { name: 'no-accounts', port: PUBLIC_PORT },
      { name: 'waitlist', port: WAITLIST_PORT },
    ].flatMap(({ name, port }) =>
      [
        { engine: 'firefox', device: devices['Desktop Firefox'] },
        { engine: 'webkit', device: devices['Desktop Safari'] },
      ].map(({ engine, device }) => ({
        name: `csp-${engine}-${name}`,
        testMatch: /public-pages\.spec\.ts/,
        use: { ...device, viewport: { width: 1280, height: 800 }, colorScheme: 'dark' as const, baseURL: `http://localhost:${String(port)}` },
      })),
    ),
    // The same site built without Cognito: the demo must work and sign in must say it is unavailable.
    ...looks.map((look) => ({
      ...look,
      name: `${look.name}-no-accounts`,
      testMatch: /public-only(-seo)?\.spec\.ts|public-pages\.spec\.ts/,
      use: { ...look.use, baseURL: `http://localhost:${PUBLIC_PORT}` },
    })),
    // The site as deployed in waitlist mode (VITE_SIGNUP_MODE=waitlist): sign up leads to the
    // waitlist form, existing accounts still sign in, the demo works.
    ...looks.map((look) => ({
      ...look,
      name: `${look.name}-waitlist`,
      testMatch: /waitlist(-seo|-screenshots)?\.spec\.ts|public-pages\.spec\.ts/,
      use: { ...look.use, baseURL: `http://localhost:${WAITLIST_PORT}` },
    })),
    // The site as built for an environment with teams (VITE_TEAM_MODE=on). The builds above are the site
    // without them, which team-off.spec.ts holds to having none of it.
    ...looks.map((look) => ({
      ...look,
      name: `${look.name}-team`,
      testMatch: /team(-screenshots)?\.spec\.ts/,
      use: { ...look.use, baseURL: `http://localhost:${TEAM_PORT}` },
    })),
    // The site as built for an environment with Google and Apple sign-in (VITE_SOCIAL_SIGN_IN), with teams, whose invitations
    // it has to carry, and in waitlist mode, where it makes no account. The builds above have neither, which
    // social-off.spec.ts holds them to.
    ...looks.map((look) => ({
      ...look,
      name: `${look.name}-social`,
      testMatch: /social-sign-in\.spec\.ts/,
      use: { ...look.use, baseURL: `http://localhost:${SOCIAL_PORT}` },
    })),
    ...looks.map((look) => ({
      ...look,
      name: `${look.name}-social-waitlist`,
      testMatch: /social-signup-closed\.spec\.ts/,
      use: { ...look.use, baseURL: `http://localhost:${SOCIAL_WAITLIST_PORT}` },
    })),
  ],
  webServer: [
    server(AUTH_PORT, '.e2e/accounts', {
      VITE_COGNITO_USER_POOL_ID: E2E_COGNITO.userPoolId,
      VITE_COGNITO_CLIENT_ID: E2E_COGNITO.clientId,
      VITE_AWS_REGION: E2E_COGNITO.region,
    }),
    server(PUBLIC_PORT, '.e2e/public', {}),
    server(WAITLIST_PORT, '.e2e/waitlist', {
      VITE_COGNITO_USER_POOL_ID: E2E_COGNITO.userPoolId,
      VITE_COGNITO_CLIENT_ID: E2E_COGNITO.clientId,
      VITE_AWS_REGION: E2E_COGNITO.region,
      VITE_SIGNUP_MODE: 'waitlist',
    }),
    server(TEAM_PORT, '.e2e/team', {
      VITE_COGNITO_USER_POOL_ID: E2E_COGNITO.userPoolId,
      VITE_COGNITO_CLIENT_ID: E2E_COGNITO.clientId,
      VITE_AWS_REGION: E2E_COGNITO.region,
      VITE_TEAM_MODE: 'on',
    }),
    server(SOCIAL_PORT, '.e2e/social', {
      VITE_COGNITO_USER_POOL_ID: E2E_COGNITO.userPoolId,
      VITE_COGNITO_CLIENT_ID: E2E_COGNITO.clientId,
      VITE_AWS_REGION: E2E_COGNITO.region,
      VITE_TEAM_MODE: 'on',
      VITE_COGNITO_OAUTH_DOMAIN: E2E_OAUTH_DOMAIN,
      VITE_SOCIAL_SIGN_IN: 'google apple',
    }),
    server(SOCIAL_WAITLIST_PORT, '.e2e/social-waitlist', {
      VITE_COGNITO_USER_POOL_ID: E2E_COGNITO.userPoolId,
      VITE_COGNITO_CLIENT_ID: E2E_COGNITO.clientId,
      VITE_AWS_REGION: E2E_COGNITO.region,
      VITE_SIGNUP_MODE: 'waitlist',
      VITE_COGNITO_OAUTH_DOMAIN: E2E_OAUTH_DOMAIN,
      VITE_SOCIAL_SIGN_IN: 'google',
    }),
    // The badge art's review sheet, from the dev server, only while the review screenshots are captured.
    ...(process.env.SCREENSHOTS
      ? [{ command: `pnpm exec vite --port ${String(BADGE_SHEET_PORT)} --strictPort`, url: BADGE_SHEET_URL, reuseExistingServer: false, timeout: 120_000 }]
      : []),
  ],
})
