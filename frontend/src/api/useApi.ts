import { createContext, use, useMemo } from 'react'
import { useAuth } from '../auth/useAuth.ts'
import type { ApiCalls, ApiClient } from './client.ts'

export const ApiContext = createContext<ApiClient | null>(null)

/**
 * The API calls for the component that renders now, bound to the session it rendered under
 * (client.ts `bindTo`): a read or a fill begun by a page of one session is never sent once
 * that session has ended, nor with another account's token. Public calls (the demo) need no
 * session. Actions a learner starts use useSessionMutation, which binds the same way.
 */
export function useApi(): ApiCalls {
  const client = use(ApiContext)
  const { session } = useAuth()
  const bound = useMemo(() => client?.bindTo(session) ?? null, [client, session])
  if (!bound) throw new Error('useApi must be used inside ApiProvider.')
  return bound
}
