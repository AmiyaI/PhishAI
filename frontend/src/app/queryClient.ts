import { QueryClient } from '@tanstack/react-query'
import { ApiError, NetworkError } from '../api/client.ts'

/** Retries a failed read once when the network or server hiccups; never retries a client error. */
function shouldRetry(failureCount: number, error: unknown): boolean {
  if (failureCount >= 1) return false
  if (error instanceof NetworkError) return true
  return error instanceof ApiError && error.status >= 500 && error.status !== 502
}

export function createQueryClient({ retry = true }: { retry?: boolean } = {}): QueryClient {
  return new QueryClient({
    defaultOptions: {
      queries: {
        retry: retry ? shouldRetry : false,
        refetchOnWindowFocus: false,
        staleTime: 30_000,
      },
      mutations: { retry: false },
    },
  })
}
