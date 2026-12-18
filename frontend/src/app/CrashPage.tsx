import { WarningCircleIcon } from '@phosphor-icons/react'

type Props = {
  /**
   * Standalone when nothing around it rendered (the layout or the providers failed): it
   * is then the page's main landmark. Otherwise it sits inside the layout's main.
   */
  standalone?: boolean
}

/**
 * What a visitor sees when a page fails to render, instead of a blank page or React
 * Router's default error screen. It depends on nothing that could itself have failed: no
 * router, no providers, no data. A plain link home reloads the app from scratch.
 */
export function CrashPage({ standalone = false }: Props) {
  const content = (
    <div className="mx-auto flex w-full max-w-2xl flex-col items-start gap-8 px-4 mt-16 pt-24 sm:px-6">
      <title>Something went wrong · PhishAI</title>
      <meta name="robots" content="noindex" />
      <span aria-hidden className="grid size-16 place-items-center rounded-2xl bg-surface-2 text-accent-ink">
        <WarningCircleIcon size={32} weight="bold" />
      </span>
      <div className="flex flex-col gap-4">
        <h1 className="heading-3 sm:heading-2">This page did not load properly</h1>
        <p className="body-3 text-ink-muted">
          Something went wrong while showing this page. Reload it to try again. If it keeps happening, PhishAI may be in
          the middle of an update, so try again in a few minutes.
        </p>
      </div>
      <div className="flex flex-wrap gap-3">
        <button
          type="button"
          className="btn btn-primary"
          onClick={() => {
            window.location.reload()
          }}
        >
          Reload the page
        </button>
        <a href="/" className="btn btn-secondary">
          Back to home
        </a>
      </div>
    </div>
  )
  return standalone ? <main className="min-h-dvh bg-canvas text-ink">{content}</main> : content
}
