import { describe, expect, it } from 'vitest'
import { ConfigError, parseEnv, socialProviders, type RawEnv } from './env.ts'

const AUDIO_ORIGINS = 'https://phishai-prod-audio-1.s3.amazonaws.com https://phishai-prod-audio-1.s3.us-east-1.amazonaws.com'
const site = { VITE_SITE_URL: 'https://phishai.example', VITE_AUDIO_MEDIA_ORIGINS: AUDIO_ORIGINS, VITE_ENVIRONMENT: 'prod', VITE_SIGNUP_MODE: 'open' }

const cognito = {
  VITE_COGNITO_USER_POOL_ID: 'us-east-1_AbC123xyz',
  VITE_COGNITO_CLIENT_ID: '1example23456789abcdefghij',
  VITE_AWS_REGION: 'us-east-1',
}

describe('parseEnv', () => {
  it('reads the API URL and the Cognito settings', () => {
    const config = parseEnv({ ...site, VITE_API_URL: 'https://api.example.test', ...cognito })
    expect(config).toEqual({
      apiUrl: 'https://api.example.test',
      siteUrl: 'https://phishai.example',
      audioMediaOrigins: [
        'https://phishai-prod-audio-1.s3.amazonaws.com',
        'https://phishai-prod-audio-1.s3.us-east-1.amazonaws.com',
      ],
      environment: { name: 'prod', production: true },
      auth: {
        userPoolId: 'us-east-1_AbC123xyz',
        userPoolClientId: '1example23456789abcdefghij',
        region: 'us-east-1',
        social: { status: 'off' },
      },
      signupMode: 'open',
      teamMode: false,
    })
  })

  it('has no teams unless the build says so exactly', () => {
    const mode = (value: string | undefined) => parseEnv({ ...site, VITE_API_URL: 'https://api.example.test', VITE_TEAM_MODE: value }).teamMode
    expect(mode(undefined)).toBe(false)
    expect(mode('')).toBe(false)
    expect(mode('on')).toBe(true)
    // main.tsx compares the value as it is written, so nothing near it may pass here.
    for (const value of ['On', ' on ', 'true', 'off', '1']) expect(() => mode(value)).toThrow(new ConfigError('VITE_TEAM_MODE must be on, or not set.'))
  })

  it.each(['open', 'waitlist'] as const)('reads the sign up mode %s', (mode) => {
    expect(parseEnv({ ...site, VITE_API_URL: 'https://api.example.test', VITE_SIGNUP_MODE: mode }).signupMode).toBe(mode)
    expect(parseEnv({ ...site, VITE_API_URL: 'https://api.example.test', VITE_SIGNUP_MODE: ` ${mode} ` }).signupMode).toBe(mode)
  })

  it('fails instead of guessing when the sign up mode is missing or unknown', () => {
    for (const value of [undefined, '', '  ', 'closed', 'Open', 'true']) {
      expect(() => parseEnv({ ...site, VITE_API_URL: 'https://api.example.test', VITE_SIGNUP_MODE: value })).toThrow(
        new ConfigError('VITE_SIGNUP_MODE must be open or waitlist.'),
      )
    }
  })

  it('treats any environment but prod as not production', () => {
    const config = parseEnv({ ...site, VITE_API_URL: 'https://api.example.test', VITE_ENVIRONMENT: 'dev' })
    expect(config.environment).toEqual({ name: 'dev', production: false })
  })

  it('requires an environment name', () => {
    expect(() =>
      parseEnv({ VITE_SITE_URL: site.VITE_SITE_URL, VITE_AUDIO_MEDIA_ORIGINS: AUDIO_ORIGINS, VITE_SIGNUP_MODE: 'open', VITE_API_URL: 'https://api.example.test' }),
    ).toThrow(new ConfigError('VITE_ENVIRONMENT is required.'))
    expect(() => parseEnv({ ...site, VITE_ENVIRONMENT: ' ', VITE_API_URL: 'https://api.example.test' })).toThrow(ConfigError)
  })

  it.each(['Prod', 'p', '1dev', 'dev_1', 'a-very-long-name', 'dev.site'])('rejects the environment name %s', (name) => {
    expect(() => parseEnv({ ...site, VITE_ENVIRONMENT: name, VITE_API_URL: 'https://api.example.test' })).toThrow(ConfigError)
  })

  it.each(['local', 'dev', 'prod', 'pre-prod'])('accepts the environment name %s', (name) => {
    expect(parseEnv({ ...site, VITE_ENVIRONMENT: name, VITE_API_URL: 'https://api.example.test' }).environment.name).toBe(name)
  })

  it('removes a trailing slash from the API URL', () => {
    expect(parseEnv({ ...site, VITE_API_URL: 'https://api.example.test/' }).apiUrl).toBe('https://api.example.test')
  })

  it('leaves auth disabled when no Cognito value is set', () => {
    expect(parseEnv({ ...site, VITE_API_URL: 'https://api.example.test' }).auth).toBeNull()
  })

  it('treats blank Cognito values as unset', () => {
    const config = parseEnv({
      ...site,
      VITE_API_URL: 'https://api.example.test',
      VITE_COGNITO_USER_POOL_ID: ' ',
      VITE_COGNITO_CLIENT_ID: '',
      VITE_AWS_REGION: '',
    })
    expect(config.auth).toBeNull()
  })

  it('fails when the API URL is missing', () => {
    expect(() => parseEnv({ ...site, ...cognito })).toThrow(new ConfigError('VITE_API_URL is required.'))
  })

  it('fails when the API URL is not an absolute http(s) URL', () => {
    expect(() => parseEnv({ ...site, VITE_API_URL: '/v1' })).toThrow(ConfigError)
    expect(() => parseEnv({ ...site, VITE_API_URL: 'ftp://api.example.test' })).toThrow(ConfigError)
  })

  it('requires https for the API outside localhost', () => {
    expect(() => parseEnv({ ...site, VITE_API_URL: 'http://api.example.test' })).toThrow(
      new ConfigError('VITE_API_URL must use https unless it points at localhost.'),
    )
    expect(parseEnv({ ...site, VITE_API_URL: 'http://localhost:3000' }).apiUrl).toBe('http://localhost:3000')
  })

  it('fails when only some Cognito values are set', () => {
    expect(() =>
      parseEnv({ ...site, VITE_API_URL: 'https://api.example.test', VITE_COGNITO_USER_POOL_ID: cognito.VITE_COGNITO_USER_POOL_ID }),
    ).toThrow(new ConfigError('Set all of VITE_COGNITO_USER_POOL_ID, VITE_COGNITO_CLIENT_ID and VITE_AWS_REGION, or none of them. Missing: VITE_COGNITO_CLIENT_ID, VITE_AWS_REGION.'))
  })

  it('fails when the region does not match the user pool', () => {
    expect(() =>
      parseEnv({ ...site, VITE_API_URL: 'https://api.example.test', ...cognito, VITE_AWS_REGION: 'eu-west-1' }),
    ).toThrow(new ConfigError('VITE_COGNITO_USER_POOL_ID belongs to us-east-1 but VITE_AWS_REGION is eu-west-1.'))
  })

  it('fails when the user pool id is malformed', () => {
    expect(() =>
      parseEnv({ ...site, VITE_API_URL: 'https://api.example.test', ...cognito, VITE_COGNITO_USER_POOL_ID: 'not-a-pool' }),
    ).toThrow(ConfigError)
  })

  it('requires the site URL', () => {
    expect(() => parseEnv({ VITE_API_URL: 'https://api.example.test' })).toThrow(new ConfigError('VITE_SITE_URL is required.'))
  })

  it('reads the site URL as an origin', () => {
    const env = { VITE_API_URL: 'https://api.example.test', VITE_AUDIO_MEDIA_ORIGINS: AUDIO_ORIGINS, VITE_ENVIRONMENT: 'prod', VITE_SIGNUP_MODE: 'open' }
    expect(parseEnv({ ...env, VITE_SITE_URL: 'https://phishai.example/' }).siteUrl).toBe('https://phishai.example')
    expect(parseEnv({ ...env, VITE_SITE_URL: 'http://localhost:4173' }).siteUrl).toBe('http://localhost:4173')
  })

  it.each(['https://phishai.example/app', 'https://phishai.example/?a=1', 'https://phishai.example/#top'])(
    'rejects a site URL with more than an origin: %s',
    (value) => {
      expect(() => parseEnv({ VITE_API_URL: 'https://api.example.test', VITE_SITE_URL: value })).toThrow(
        new ConfigError('VITE_SITE_URL must be an origin only, such as https://phishai.co, with no path.'),
      )
    },
  )

  it('rejects a plain http site URL that is not localhost', () => {
    expect(() => parseEnv({ VITE_API_URL: 'https://api.example.test', VITE_SITE_URL: 'http://phishai.example' })).toThrow(
      new ConfigError('VITE_SITE_URL must use https unless it points at localhost.'),
    )
  })

  describe('audio media origins', () => {
    const base = { VITE_API_URL: 'https://api.example.test', VITE_SITE_URL: 'https://phishai.example', VITE_ENVIRONMENT: 'prod', VITE_SIGNUP_MODE: 'open' }

    it('are required: the Content-Security-Policy is built from them', () => {
      expect(() => parseEnv(base)).toThrow(new ConfigError('VITE_AUDIO_MEDIA_ORIGINS is required.'))
      expect(() => parseEnv({ ...base, VITE_AUDIO_MEDIA_ORIGINS: '  ' })).toThrow(
        new ConfigError('VITE_AUDIO_MEDIA_ORIGINS is required.'),
      )
    })

    it('read a list separated by spaces, commas or new lines, without repeats', () => {
      const config = parseEnv({
        ...base,
        VITE_AUDIO_MEDIA_ORIGINS: 'https://a.s3.amazonaws.com,https://a.s3.us-east-1.amazonaws.com\nhttps://a.s3.amazonaws.com/',
      })
      expect(config.audioMediaOrigins).toEqual(['https://a.s3.amazonaws.com', 'https://a.s3.us-east-1.amazonaws.com'])
    })

    it.each([
      ['https://a.s3.amazonaws.com/audio/', 'must be an origin only, such as https://bucket.s3.us-east-1.amazonaws.com, with no path.'],
      ['https://*.s3.amazonaws.com', 'must name one host, without wildcards.'],
      ['http://a.s3.amazonaws.com', 'must use https unless it points at localhost.'],
      ["'self'", 'must be an absolute URL.'],
    ])('reject %s', (value, problem) => {
      expect(() => parseEnv({ ...base, VITE_AUDIO_MEDIA_ORIGINS: value })).toThrow(
        new ConfigError(`VITE_AUDIO_MEDIA_ORIGINS entry ${value} ${problem}`),
      )
    })
  })
})

describe('social sign-in', () => {
  const base = { ...site, VITE_API_URL: 'https://api.example.test', ...cognito }
  const DOMAIN = 'phishai-dev-signin.auth.us-east-1.amazoncognito.com'
  const social = (env: RawEnv) => parseEnv({ ...base, ...env }).auth?.social

  it('is off when neither value is set, or both are blank', () => {
    expect(social({})).toEqual({ status: 'off' })
    expect(social({ VITE_COGNITO_OAUTH_DOMAIN: ' ', VITE_SOCIAL_SIGN_IN: '' })).toEqual({ status: 'off' })
  })

  it('offers the named providers through the Cognito domain, Google first', () => {
    expect(social({ VITE_COGNITO_OAUTH_DOMAIN: DOMAIN, VITE_SOCIAL_SIGN_IN: 'apple google' })).toEqual({
      status: 'on',
      domain: DOMAIN,
      providers: ['google', 'apple'],
    })
    expect(social({ VITE_COGNITO_OAUTH_DOMAIN: DOMAIN, VITE_SOCIAL_SIGN_IN: 'apple' })).toEqual({ status: 'on', domain: DOMAIN, providers: ['apple'] })
    expect(social({ VITE_COGNITO_OAUTH_DOMAIN: DOMAIN, VITE_SOCIAL_SIGN_IN: 'google,google' })).toEqual({ status: 'on', domain: DOMAIN, providers: ['google'] })
  })

  it.each([
    [{ VITE_SOCIAL_SIGN_IN: 'google' }, 'VITE_COGNITO_OAUTH_DOMAIN is not'],
    [{ VITE_COGNITO_OAUTH_DOMAIN: DOMAIN }, 'names no provider'],
    [{ VITE_COGNITO_OAUTH_DOMAIN: DOMAIN, VITE_SOCIAL_SIGN_IN: 'google facebook' }, 'got facebook'],
    [{ VITE_COGNITO_OAUTH_DOMAIN: `https://${DOMAIN}`, VITE_SOCIAL_SIGN_IN: 'google' }, 'must be a Cognito domain'],
    [{ VITE_COGNITO_OAUTH_DOMAIN: 'phishai.auth.us-west-2.amazoncognito.com', VITE_SOCIAL_SIGN_IN: 'google' }, 'must be a Cognito domain'],
    [{ VITE_COGNITO_OAUTH_DOMAIN: 'evil.example/.auth.us-east-1.amazoncognito.com', VITE_SOCIAL_SIGN_IN: 'google' }, 'must be a Cognito domain'],
    [{ VITE_COGNITO_OAUTH_DOMAIN: 'auth.example.com', VITE_SOCIAL_SIGN_IN: 'google' }, 'must be a Cognito domain'],
  ])('turns itself off, saying why, instead of breaking password sign in: %o', (env, reason) => {
    const config = parseEnv({ ...base, ...env })
    expect(config.auth?.social).toEqual({ status: 'invalid', reason: expect.stringContaining(reason) as string })
    // Password sign in is still configured, and no button is offered.
    expect(config.auth?.userPoolId).toBe('us-east-1_AbC123xyz')
    expect(socialProviders(config.auth)).toEqual([])
  })

  it('offers nothing without Cognito', () => {
    expect(socialProviders(null)).toEqual([])
  })
})
