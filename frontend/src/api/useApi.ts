import { createContext, use } from 'react'
import type { ApiClient } from './client.ts'

export const ApiContext = createContext<ApiClient | null>(null)

export function useApi(): ApiClient {
  const client = use(ApiContext)
  if (!client) throw new Error('useApi must be used inside ApiProvider.')
  return client
}
