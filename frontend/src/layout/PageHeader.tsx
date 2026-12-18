import type { ReactNode } from 'react'

export function PageHeader({ title, description, children }: { title: string; description: string; children?: ReactNode }) {
  return (
    <header className="flex flex-col gap-3">
      <title>{`${title} · PhishAI`}</title>
      <h1 tabIndex={-1} className="heading-4 sm:heading-3 focus:outline-none">{title}</h1>
      <p className="body-3 max-w-[680px] text-ink-muted">{description}</p>
      {children}
    </header>
  )
}
