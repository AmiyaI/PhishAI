export type AuthConfig = {
  userPoolId: string
  userPoolClientId: string
  region: string
}

export type AppConfig = {
  apiUrl: string
  /** Null when Cognito is not configured: the public demo works, sign in does not. */
  auth: AuthConfig | null
}

export type RawEnv = {
  VITE_API_URL?: string | undefined
  VITE_COGNITO_USER_POOL_ID?: string | undefined
  VITE_COGNITO_CLIENT_ID?: string | undefined
  VITE_AWS_REGION?: string | undefined
}

export class ConfigError extends Error {
  override name = 'ConfigError'
}

const LOCAL_HOSTS = new Set(['localhost', '127.0.0.1', '[::1]'])
const USER_POOL_ID = /^([a-z]{2}(?:-[a-z]+)+-\d)_[A-Za-z0-9]+$/
const COGNITO_KEYS = ['VITE_COGNITO_USER_POOL_ID', 'VITE_COGNITO_CLIENT_ID', 'VITE_AWS_REGION'] as const

function clean(value: string | undefined): string | undefined {
  const trimmed = value?.trim()
  return trimmed === '' ? undefined : trimmed
}

function parseApiUrl(raw: string | undefined): string {
  const value = clean(raw)
  if (!value) throw new ConfigError('VITE_API_URL is required.')
  let url: URL
  try {
    url = new URL(value)
  } catch {
    throw new ConfigError('VITE_API_URL must be an absolute URL.')
  }
  if (url.protocol !== 'https:' && url.protocol !== 'http:') {
    throw new ConfigError('VITE_API_URL must be an http or https URL.')
  }
  if (url.protocol === 'http:' && !LOCAL_HOSTS.has(url.hostname)) {
    throw new ConfigError('VITE_API_URL must use https unless it points at localhost.')
  }
  return value.replace(/\/+$/, '')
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
  return { userPoolId, userPoolClientId, region }
}

/** Validates the build time environment. Throws ConfigError rather than guessing. */
export function parseEnv(env: RawEnv): AppConfig {
  return { apiUrl: parseApiUrl(env.VITE_API_URL), auth: parseAuth(env) }
}
