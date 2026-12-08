import { useEnvironment } from '../config/environmentContext.ts'

/** "dev" becomes "Dev", "pre-prod" becomes "Pre-prod". */
function capitalise(name: string): string {
  return `${name.charAt(0).toUpperCase()}${name.slice(1)}`
}

/** A small pill beside the logo on every site that is not production, so a preview is never mistaken for the real one. */
export function EnvironmentBadge() {
  const environment = useEnvironment()
  if (!environment || environment.production) return null
  return (
    <span className="env-badge shrink-0 rounded-full border border-line bg-surface-2 px-2 py-0.5 caption-3 text-ink-muted">
      <span aria-hidden>{capitalise(environment.name)}</span>
      <span className="sr-only">{capitalise(environment.name)} site, not the real PhishAI</span>
    </span>
  )
}
