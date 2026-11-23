/** A page shaped placeholder while a session or a page's code loads. */
export function PageLoading({ label }: { label: string }) {
  return (
    <div role="status" aria-label={label} className="mx-auto mt-8 flex max-w-4xl flex-col gap-4 px-4 pt-24 sm:px-6">
      <div aria-hidden className="skeleton h-10 w-48" />
      <div aria-hidden className="skeleton h-4 w-full max-w-lg" />
      <div aria-hidden className="skeleton h-64 w-full rounded-2xl" />
    </div>
  )
}
