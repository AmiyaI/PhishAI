import { AuthError } from '../auth/errors.ts'
import { ApiError, NetworkError } from './client.ts'

export type ErrorCopy = {
  /** Used when no more specific message applies. */
  fallback: string
} & Partial<Record<number, string>>

export type ErrorDescription = { message: string; reference: string | null }

/** Turns a failed call into a specific message: what failed and what to do next. */
export function describeError(error: unknown, copy: ErrorCopy): ErrorDescription {
  if (error instanceof NetworkError) {
    const message =
      error.message === 'The request timed out.'
        ? 'The request took too long. Try again.'
        : 'Could not reach PhishAI. Check your connection and try again.'
    return { message, reference: null }
  }
  if (error instanceof AuthError) return { message: error.message, reference: null }
  if (error instanceof ApiError) {
    return { message: copy[error.status] ?? copy.fallback, reference: error.requestId ?? null }
  }
  return { message: copy.fallback, reference: null }
}
