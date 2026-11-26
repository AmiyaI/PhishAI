/**
 * A page shaped placeholder while a session or a page's code loads (the signed in layout's own
 * chunk included, on a first visit). It takes the signed in layout's column (AppLayout.tsx: a
 * flex column holding a main region of this width and spacing), so its top margin stays inside
 * that column as main's does, and the layout and its page arrive exactly where it was: nothing on
 * the page moves when it goes (e2e/resilience.spec.ts).
 */
export function PageLoading({ label }: { label: string }) {
  return (
    <div className="flex min-h-dvh flex-col">
      <div role="status" aria-label={label} className="mx-auto mt-8 flex w-full max-w-4xl flex-col gap-4 px-4 pt-24 sm:px-6">
        <div aria-hidden className="skeleton h-10 w-48" />
        <div aria-hidden className="skeleton h-4 w-full max-w-lg" />
        <div aria-hidden className="skeleton h-64 w-full rounded-2xl" />
      </div>
    </div>
  )
}
