import { describe, expect, it } from 'vitest'
import { ConfigError, parseEnv } from './env.ts'

const cognito = {
  VITE_COGNITO_USER_POOL_ID: 'us-east-1_AbC123xyz',
  VITE_COGNITO_CLIENT_ID: '1example23456789abcdefghij',
  VITE_AWS_REGION: 'us-east-1',
}

describe('parseEnv', () => {
  it('reads the API URL and the Cognito settings', () => {
    const config = parseEnv({ VITE_API_URL: 'https://api.example.test', ...cognito })
    expect(config).toEqual({
      apiUrl: 'https://api.example.test',
      auth: {
        userPoolId: 'us-east-1_AbC123xyz',
        userPoolClientId: '1example23456789abcdefghij',
        region: 'us-east-1',
      },
    })
  })

  it('removes a trailing slash from the API URL', () => {
    expect(parseEnv({ VITE_API_URL: 'https://api.example.test/' }).apiUrl).toBe('https://api.example.test')
  })

  it('leaves auth disabled when no Cognito value is set', () => {
    expect(parseEnv({ VITE_API_URL: 'https://api.example.test' }).auth).toBeNull()
  })

  it('treats blank Cognito values as unset', () => {
    const config = parseEnv({
      VITE_API_URL: 'https://api.example.test',
      VITE_COGNITO_USER_POOL_ID: ' ',
      VITE_COGNITO_CLIENT_ID: '',
      VITE_AWS_REGION: '',
    })
    expect(config.auth).toBeNull()
  })

  it('fails when the API URL is missing', () => {
    expect(() => parseEnv({ ...cognito })).toThrow(new ConfigError('VITE_API_URL is required.'))
  })

  it('fails when the API URL is not an absolute http(s) URL', () => {
    expect(() => parseEnv({ VITE_API_URL: '/v1' })).toThrow(ConfigError)
    expect(() => parseEnv({ VITE_API_URL: 'ftp://api.example.test' })).toThrow(ConfigError)
  })

  it('requires https for the API outside localhost', () => {
    expect(() => parseEnv({ VITE_API_URL: 'http://api.example.test' })).toThrow(
      new ConfigError('VITE_API_URL must use https unless it points at localhost.'),
    )
    expect(parseEnv({ VITE_API_URL: 'http://localhost:3000' }).apiUrl).toBe('http://localhost:3000')
  })

  it('fails when only some Cognito values are set', () => {
    expect(() =>
      parseEnv({ VITE_API_URL: 'https://api.example.test', VITE_COGNITO_USER_POOL_ID: cognito.VITE_COGNITO_USER_POOL_ID }),
    ).toThrow(new ConfigError('Set all of VITE_COGNITO_USER_POOL_ID, VITE_COGNITO_CLIENT_ID and VITE_AWS_REGION, or none of them. Missing: VITE_COGNITO_CLIENT_ID, VITE_AWS_REGION.'))
  })

  it('fails when the region does not match the user pool', () => {
    expect(() =>
      parseEnv({ VITE_API_URL: 'https://api.example.test', ...cognito, VITE_AWS_REGION: 'eu-west-1' }),
    ).toThrow(new ConfigError('VITE_COGNITO_USER_POOL_ID belongs to us-east-1 but VITE_AWS_REGION is eu-west-1.'))
  })

  it('fails when the user pool id is malformed', () => {
    expect(() =>
      parseEnv({ VITE_API_URL: 'https://api.example.test', ...cognito, VITE_COGNITO_USER_POOL_ID: 'not-a-pool' }),
    ).toThrow(ConfigError)
  })
})
