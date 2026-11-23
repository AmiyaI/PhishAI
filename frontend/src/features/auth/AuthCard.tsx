import type { ReactNode } from 'react'

type Props = {
  title: string
  description: string
  children: ReactNode
  footer?: ReactNode
}

export function AuthCard({ title, description, children, footer }: Props) {
  return (
    <div className="mx-auto flex w-full max-w-md flex-col gap-6 px-4 mt-8 pt-24 sm:px-6">
      <title>{`${title} · PhishAI`}</title>
      <div className="flex flex-col gap-2">
        <h1 className="heading-4">{title}</h1>
        <p className="body-3 text-ink-muted">{description}</p>
      </div>
      <div className="rounded-2xl border border-line bg-surface p-4 sm:p-6">{children}</div>
      {footer && <div className="body-6 text-ink-muted">{footer}</div>}
    </div>
  )
}
