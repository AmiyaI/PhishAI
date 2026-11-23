import type { ReactNode } from 'react'
import type { ErrorDescription } from '../api/errorMessage.ts'
import { Message } from './Message.tsx'

/** An error with its request reference, and an optional way to recover. */
export function ErrorMessage({ error, action }: { error: ErrorDescription; action?: ReactNode }) {
  return (
    <Message tone="error">
      <div className="flex flex-col items-start gap-3">
        <p>
          {error.message}
          {error.reference && <span className="caption-2 text-ink-muted"> Reference {error.reference}.</span>}
        </p>
        {action}
      </div>
    </Message>
  )
}
