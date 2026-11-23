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
