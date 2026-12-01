import type { ReactNode } from 'react'
import { useBrowserReady } from '../../site/clientState.ts'

type Props = {
  title: string
  description: string
  children: ReactNode
  footer?: ReactNode
}

export function AuthCard({ title, description, children, footer }: Props) {
  // The build's page has no live form (its fields are hidden until the app is ready, so no label stands without its field): it says so.
  const built = !useBrowserReady()
  return (
    <div className="mx-auto flex w-full max-w-md flex-col gap-6 px-4 mt-8 pt-24 sm:px-6">
      <div className="flex flex-col gap-2">
        <h1 className="heading-4">{title}</h1>
        <p className="body-3 text-ink-muted">{description}</p>
      </div>
      <div className="auth-card rounded-2xl border border-line bg-surface p-4 sm:p-6">
        {built && (
          <>
            <p className="auth-pending body-3 text-ink-muted">Loading the form…</p>
            <p className="auth-noscript body-3 text-ink-muted">This form needs JavaScript. Turn it on in your browser to use it.</p>
          </>
        )}
        {children}
      </div>
      {footer && <div className="body-6 text-ink-muted">{footer}</div>}
    </div>
  )
}
