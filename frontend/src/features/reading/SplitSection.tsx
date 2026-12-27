import type { ReactNode } from 'react'

type Props = { id: string; title: string; intro?: ReactNode; children: ReactNode; className?: string }

/**
 * A section of a reading page: its heading holds on the left while the content goes by on the
 * right, one under the other on a small screen. No boxes: the line above each section and the
 * room around it keep them apart.
 */
export function SplitSection({ id, title, intro, children, className = '' }: Props) {
  return (
    <section id={id} aria-labelledby={`${id}-title`} className={`grid scroll-mt-24 gap-6 line-above pt-8 lg:grid-cols-12 lg:gap-8 lg:pt-12 ${className}`}>
      <div className="flex flex-col gap-3 self-start lg:sticky lg:top-24 lg:col-span-4">
        <h2 id={`${id}-title`} className="heading-5 sm:heading-4">
          {title}
        </h2>
        {intro && <p className="body-3 text-ink-muted">{intro}</p>}
      </div>
      <div className="flex min-w-0 flex-col gap-8 lg:col-span-8">{children}</div>
    </section>
  )
}

/** Short points with a heading each, in two columns. `specimen` shows one as an example of what the point is about. */
export function PointList({ items }: { items: readonly { title: string; body: string; specimen?: ReactNode }[] }) {
  return (
    <dl className="grid gap-x-8 gap-y-8 sm:grid-cols-2 sm:gap-y-12">
      {items.map((item) => (
        <div key={item.title} className="flex flex-col gap-2">
          <dt className="flex flex-col gap-3 title-1">
            {item.specimen && (
              <span aria-hidden className="heading-6 wrap-anywhere text-ink-muted" translate="no">
                {item.specimen}
              </span>
            )}
            {item.title}
          </dt>
          <dd className="body-3 text-ink-muted">{item.body}</dd>
        </div>
      ))}
    </dl>
  )
}
