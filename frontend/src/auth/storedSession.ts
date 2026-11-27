/** Amplify keeps its tokens in localStorage under this prefix, shared by every tab of the site. */
export const AMPLIFY_STORAGE_PREFIX = 'CognitoIdentityServiceProvider.'

/**
 * Whether this browser holds an Amplify session, read synchronously without loading
 * Amplify: the key naming the last signed in user. Only a hint for what to show while the
 * session is being read (the header's account link), never a decision: the signed in
 * pages wait for the real read, which also checks the tokens are still valid.
 */
export function hasStoredSession(clientId: string | undefined = import.meta.env.VITE_COGNITO_CLIENT_ID): boolean {
  // The key of the configured client when there is one (public/theme-init.js reads the same key), else any client's.
  const wanted = clientId?.trim() ? `${AMPLIFY_STORAGE_PREFIX}${clientId.trim()}.LastAuthUser` : null
  try {
    for (let index = 0; index < window.localStorage.length; index++) {
      const key = window.localStorage.key(index)
      if (key === null) continue
      if (wanted !== null ? key === wanted : key.startsWith(AMPLIFY_STORAGE_PREFIX) && key.endsWith('.LastAuthUser')) return true
    }
  } catch {
    // Storage blocked: nothing is stored.
  }
  return false
}
