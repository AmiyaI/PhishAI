// The deployed Content-Security-Policy (customHttp.yml) with the test only additions, served with every document of the
// site under test, and a record of every violation from the first byte (e2e/csp.spec.ts, e2e/public-pages.spec.ts).
//
// The policy is the deployed one with two test only additions: the e2e API host joins connect-src and the e2e audio host
// joins media-src (production lists api.phishai.co and S3 instead). upgrade-insecure-requests is dropped because vite
// preview serves plain http on localhost. The page's own media policy (a meta element the build writes from
// VITE_AUDIO_MEDIA_ORIGINS) is left exactly as built.
import type { Page } from '@playwright/test'
import { parseCsp, readSiteHeaders, serializeCsp, siteAppRoot } from '../scripts/hosting.ts'
import { E2E_API_URL, E2E_AUDIO_ORIGIN } from './env.ts'

/** `extraConnect`: what infra/hosting/render-custom-http.sh adds to connect-src for the environment (the Cognito domain of a Google sign-in). */
export function testPolicy(extraConnect: readonly string[] = []): string {
  const deployed = readSiteHeaders(siteAppRoot()).get('content-security-policy')
  if (!deployed) throw new Error('customHttp.yml has no Content-Security-Policy.')
  const csp = parseCsp(deployed)
  csp.set('connect-src', [...(csp.get('connect-src') ?? []), ...extraConnect, new URL(E2E_API_URL).origin])
  csp.set('media-src', [...(csp.get('media-src') ?? []), E2E_AUDIO_ORIGIN])
  csp.delete('upgrade-insecure-requests')
  return serializeCsp(csp)
}

export const POLICY = testPolicy()

export type Violation = { directive: string; blocked: string; sample: string }

declare global {
  // Filled by the init script below.
  var cspViolations: Violation[] | undefined
}

/** Serves every page of the site with the policy and records violations from the first byte. */
export async function enforcePolicy(page: Page, baseURL: string, policy = POLICY) {
  await page.addInitScript(() => {
    globalThis.cspViolations = []
    document.addEventListener('securitypolicyviolation', (event) => {
      globalThis.cspViolations?.push({ directive: event.effectiveDirective, blocked: event.blockedURI, sample: event.sample })
    })
  })
  await page.route(
    (url) => url.origin === new URL(baseURL).origin,
    async (route) => {
      if (route.request().resourceType() !== 'document') return route.fallback()
      const response = await route.fetch()
      await route.fulfill({ response, headers: { ...response.headers(), 'content-security-policy': policy } })
    },
  )
}

export async function violations(page: Page): Promise<Violation[]> {
  return page.evaluate(() => globalThis.cspViolations ?? [])
}

