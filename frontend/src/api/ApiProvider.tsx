import { useMemo, type ReactNode } from 'react'
import { useAuth } from '../auth/useAuth.ts'
import { AuthError } from '../auth/errors.ts'
import { createApiClient } from './client.ts'
import { ApiContext } from './useApi.ts'

export function ApiProvider({ baseUrl, children }: { baseUrl: string; children: ReactNode }) {
  const { service, expireSession, currentUserId } = useAuth()

  const client = useMemo(
    () =>
      createApiClient({
        baseUrl,
        getAccessToken: service
          ? () => service.getAccessToken()
          : () => Promise.reject(new AuthError('signed-out', 'Sign in is not available.')),
        sessionId: currentUserId,
        onUnauthorized: expireSession,
      }),
    [baseUrl, service, expireSession, currentUserId],
  )

  return <ApiContext value={client}>{children}</ApiContext>
}
