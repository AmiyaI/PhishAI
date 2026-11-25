import { SOCIAL_PROVIDERS, type SocialProvider } from '../auth/redirect.ts'

/**
 * "Continue with Google" and "Continue with Apple" (VITE_COGNITO_OAUTH_DOMAIN and
 * VITE_SOCIAL_SIGN_IN). It fails closed without taking password sign in down: a value the
 * app cannot trust turns social sign-in off and says why ('invalid'), and the email and
 * password pages keep working. A production build refuses an invalid value (vite.config.ts).
 */
export type SocialSignInConfig =
  | { status: 'off' }
  | { status: 'on'; domain: string; providers: readonly SocialProvider[] }
  | { status: 'invalid'; reason: string }

export type AuthConfig = {
  userPoolId: string
  userPoolClientId: string
  region: string
  social: SocialSignInConfig
}

export type EnvironmentConfig = {
  /** The environment name Terraform gives the build (`dev`, `prod`). */
  name: string
  /** True only for `prod`. Every other environment is a preview that must say so. */
  production: boolean
}

export type AppConfig = {
  apiUrl: string
  /** Public origin of the site, used for canonical and social sharing URLs. */
  siteUrl: string
  /**
   * Origins the presigned call audio URLs can have (Terraform output
   * audio_media_origins). The build pins the page's media-src to exactly these.
   */
  audioMediaOrigins: string[]
  environment: EnvironmentConfig
  /** Null when Cognito is not configured: the public demo works, sign in does not. */
  auth: AuthConfig | null
  /**
   * How this environment takes new accounts (Terraform's signup_mode). In waitlist mode the
   * user pool refuses sign up, so every sign up entry point leads to the waitlist instead.
   */
  signupMode: SignupMode
  /**
   * Whether this environment has teams (Terraform's team_mode_enabled). Off unless the build
   * says `on`: the API then has no team routes, and the site has no team pages.
   */
  teamMode: boolean
}

export type SignupMode = 'open' | 'waitlist'

export type RawEnv = {
  VITE_API_URL?: string | undefined
  VITE_SITE_URL?: string | undefined
  VITE_AUDIO_MEDIA_ORIGINS?: string | undefined
  VITE_ENVIRONMENT?: string | undefined
  VITE_COGNITO_USER_POOL_ID?: string | undefined
  VITE_COGNITO_CLIENT_ID?: string | undefined
  VITE_AWS_REGION?: string | undefined
  VITE_SIGNUP_MODE?: string | undefined
  VITE_TEAM_MODE?: string | undefined
  VITE_COGNITO_OAUTH_DOMAIN?: string | undefined
  VITE_SOCIAL_SIGN_IN?: string | undefined
}

export class ConfigError extends Error {
  override name = 'ConfigError'
}

const LOCAL_HOSTS = new Set(['localhost', '127.0.0.1', '[::1]'])
const DNS_NAME = /^[a-z0-9-]+(?:\.[a-z0-9-]+)*$/
const USER_POOL_ID = /^([a-z]{2}(?:-[a-z]+)+-\d)_[A-Za-z0-9]+$/
/** The infrastructure's environment name rule (infra/variables.tf). */
const ENVIRONMENT_NAME = /^[a-z][a-z0-9-]{1,10}$/
const COGNITO_KEYS = ['VITE_COGNITO_USER_POOL_ID', 'VITE_COGNITO_CLIENT_ID', 'VITE_AWS_REGION'] as const

function clean(value: string | undefined): string | undefined {
  const trimmed = value?.trim()
  return trimmed === '' ? undefined : trimmed
}

/** An absolute https URL (http only for localhost). `name` labels the value in error messages. */
function parseHttpUrl(name: string, raw: string | undefined): { value: string; url: URL } {
  const value = clean(raw)
  if (!value) throw new ConfigError(`${name} is required.`)
  let url: URL
  try {
    url = new URL(value)
  } catch {
    throw new ConfigError(`${name} must be an absolute URL.`)
  }
  if (!DNS_NAME.test(url.hostname) && !LOCAL_HOSTS.has(url.hostname)) {
    throw new ConfigError(`${name} must name one host, without wildcards.`)
  }
  if (url.protocol !== 'https:' && url.protocol !== 'http:') {
    throw new ConfigError(`${name} must be an http or https URL.`)
  }
  if (url.protocol === 'http:' && !LOCAL_HOSTS.has(url.hostname)) {
    throw new ConfigError(`${name} must use https unless it points at localhost.`)
  }
  return { value, url }
}

function parseApiUrl(raw: string | undefined): string {
  return parseHttpUrl('VITE_API_URL', raw).value.replace(/\/+$/, '')
}

/** The site's origin: absolute links in index.html and canonical URLs are built from it. */
function parseSiteUrl(raw: string | undefined): string {
  const { url } = parseHttpUrl('VITE_SITE_URL', raw)
  if (url.pathname !== '/' || url.search || url.hash || url.username || url.password) {
    throw new ConfigError('VITE_SITE_URL must be an origin only, such as https://phishai.co, with no path.')
  }
  return url.origin
}

/**
 * The origins presigned audio URLs can have, separated by spaces, commas or
 * new lines. Each must be an exact origin: they become CSP sources.
 */
function parseAudioMediaOrigins(raw: string | undefined): string[] {
  const entries = (raw ?? '').split(/[\s,]+/).filter(Boolean)
  if (entries.length === 0) throw new ConfigError('VITE_AUDIO_MEDIA_ORIGINS is required.')
  const origins = entries.map((entry) => {
    const label = `VITE_AUDIO_MEDIA_ORIGINS entry ${entry}`
    const { url } = parseHttpUrl(label, entry)
    if (url.pathname !== '/' || url.search || url.hash || url.username || url.password) {
      throw new ConfigError(`${label} must be an origin only, such as https://bucket.s3.us-east-1.amazonaws.com, with no path.`)
    }
    return url.origin
  })
  return [...new Set(origins)]
}

/** Which environment this build is: `prod` is the real site, anything else is marked as not real. */
function parseEnvironment(raw: string | undefined): EnvironmentConfig {
  const name = clean(raw)
  if (!name) throw new ConfigError('VITE_ENVIRONMENT is required.')
  if (!ENVIRONMENT_NAME.test(name)) {
    throw new ConfigError('VITE_ENVIRONMENT must be an environment name: lower case letters, digits and hyphens, 2 to 11 characters, starting with a letter.')
  }
  return { name, production: name === 'prod' }
}

function parseAuth(env: RawEnv): AuthConfig | null {
  const values = COGNITO_KEYS.map((key) => clean(env[key]))
  if (values.every((value) => value === undefined)) return null

  const missing = COGNITO_KEYS.filter((_, index) => values[index] === undefined)
  if (missing.length > 0) {
    throw new ConfigError(
      `Set all of ${COGNITO_KEYS.slice(0, -1).join(', ')} and ${COGNITO_KEYS.at(-1)}, or none of them. Missing: ${missing.join(', ')}.`,
    )
  }

  const [userPoolId, userPoolClientId, region] = values as [string, string, string]
  const poolRegion = USER_POOL_ID.exec(userPoolId)?.[1]
  if (!poolRegion) throw new ConfigError('VITE_COGNITO_USER_POOL_ID is not a Cognito user pool id.')
  if (poolRegion !== region) {
    throw new ConfigError(`VITE_COGNITO_USER_POOL_ID belongs to ${poolRegion} but VITE_AWS_REGION is ${region}.`)
  }
  return { userPoolId, userPoolClientId, region, social: parseSocialSignIn(env, region) }
}

/** The modes the build accepts: the same list infra/function-contract.json states (settings.choices), checked by scripts/settings-parity.test.ts. */
export const SIGNUP_MODES: readonly SignupMode[] = ['open', 'waitlist']

/** Required, never defaulted: a site that cannot tell whether sign up is closed does not run. */
function parseSignupMode(raw: string | undefined): SignupMode {
  const value = clean(raw)
  const mode = SIGNUP_MODES.find((known) => known === value)
  if (!mode) throw new ConfigError('VITE_SIGNUP_MODE must be open or waitlist.')
  return mode
}

/**
 * Optional, unlike the sign up mode: the variable does not exist where the feature is off, so
 * nothing changes there. Exactly `on` or unset, since the build leaves the team pages' code
 * out by comparing the value as written (src/main.tsx).
 */
function parseTeamMode(raw: string | undefined): boolean {
  if (raw === undefined || raw === '') return false
  if (raw !== 'on') throw new ConfigError('VITE_TEAM_MODE must be on, or not set.')
  return true
}

/** The Cognito prefix domain of the pool's Region, the only kind infra/cognito.tf creates. */
function isCognitoPrefixDomain(domain: string, region: string): boolean {
  const suffix = `.auth.${region}.amazoncognito.com`
  if (!domain.endsWith(suffix)) return false
  return /^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/.test(domain.slice(0, -suffix.length))
}

function parseSocialSignIn(env: RawEnv, region: string): SocialSignInConfig {
  const domain = clean(env.VITE_COGNITO_OAUTH_DOMAIN)
  const names = (env.VITE_SOCIAL_SIGN_IN ?? '').split(/[\s,]+/).filter(Boolean)
  if (!domain && names.length === 0) return { status: 'off' }
  if (!domain) return { status: 'invalid', reason: 'VITE_SOCIAL_SIGN_IN is set but VITE_COGNITO_OAUTH_DOMAIN is not.' }
  if (names.length === 0) return { status: 'invalid', reason: 'VITE_COGNITO_OAUTH_DOMAIN is set but VITE_SOCIAL_SIGN_IN names no provider.' }
  if (!isCognitoPrefixDomain(domain, region)) {
    return { status: 'invalid', reason: `VITE_COGNITO_OAUTH_DOMAIN must be a Cognito domain such as example.auth.${region}.amazoncognito.com, with no scheme or path.` }
  }
  const unknown = names.filter((name) => !(SOCIAL_PROVIDERS as readonly string[]).includes(name))
  if (unknown.length > 0) {
    return { status: 'invalid', reason: `VITE_SOCIAL_SIGN_IN may name only ${SOCIAL_PROVIDERS.join(' and ')}, got ${unknown.join(', ')}.` }
  }
  return { status: 'on', domain, providers: SOCIAL_PROVIDERS.filter((provider) => names.includes(provider)) }
}

/** The providers to offer: none unless social sign-in is configured and valid. */
export function socialProviders(auth: AuthConfig | null): readonly SocialProvider[] {
  return auth?.social.status === 'on' ? auth.social.providers : []
}

/**
 * Validates the build time environment. Throws ConfigError rather than guessing, except for
 * social sign-in, which is reported in auth.social so that it can never stop password sign in.
 */
export function parseEnv(env: RawEnv): AppConfig {
  return {
    apiUrl: parseApiUrl(env.VITE_API_URL),
    siteUrl: parseSiteUrl(env.VITE_SITE_URL),
    audioMediaOrigins: parseAudioMediaOrigins(env.VITE_AUDIO_MEDIA_ORIGINS),
    environment: parseEnvironment(env.VITE_ENVIRONMENT),
    auth: parseAuth(env),
    signupMode: parseSignupMode(env.VITE_SIGNUP_MODE),
    teamMode: parseTeamMode(env.VITE_TEAM_MODE),
  }
}
