import { LinkBreakIcon } from '@phosphor-icons/react'
import { Link, useLocation } from 'react-router'

export function NotFoundPage() {
  const { pathname } = useLocation()
  return (
    <section className="mx-auto flex w-full max-w-2xl flex-col items-start gap-8 px-4 mt-16 pt-24 sm:px-6">
      <title>Page not found · PhishAI</title>
      <meta name="robots" content="noindex" />
      <span aria-hidden className="grid size-16 place-items-center rounded-2xl bg-surface-2 text-accent-ink">
        <LinkBreakIcon size={32} weight="bold" />
      </span>
      <div className="flex flex-col gap-4">
        <h1 className="heading-3 sm:heading-2">This link leads nowhere</h1>
        <p className="body-3 text-ink-muted">
          There is no page at <span className="break-all text-ink">{pathname}</span>. Unexpected links are worth a second
          look, even here.
        </p>
      </div>
      <div className="flex flex-col gap-3 sm:flex-row">
        <Link to="/" className="btn btn-primary">
          Back to home
        </Link>
        <Link to="/#demo" className="btn btn-secondary">
          Try the demo
        </Link>
      </div>
    </section>
  )
}
