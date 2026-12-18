import { WrenchIcon } from '@phosphor-icons/react'

/** Rendered instead of the app when the build time configuration is invalid. */
export function ConfigErrorScreen({ message }: { message: string }) {
  return (
    <main className="mx-auto flex min-h-dvh w-full max-w-xl flex-col justify-center gap-6 px-4 sm:px-6">
      <title>PhishAI is not configured</title>
      <WrenchIcon aria-hidden size={32} weight="duotone" className="text-warning" />
      <h1 className="heading-4">This site is not configured correctly</h1>
      <p className="body-3 text-ink-muted">
        PhishAI could not start because a setting is missing or invalid. If you run this site, fix the build settings and
        deploy again.
      </p>
      <p className="rounded-xl bg-surface px-4 py-3 body-6">{message}</p>
    </main>
  )
}
