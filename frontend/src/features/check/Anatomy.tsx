import { anatomy } from './content.ts'

/** One address taken apart across the whole page, so the one rule the checker works by can be seen at a glance. Part above, what it says below; one after the other on a phone. */
export function Anatomy() {
  return (
    <figure className="flex flex-col gap-6">
      <ol className="grid gap-px overflow-hidden rounded-3xl border border-line bg-line lg:grid-cols-[1.1fr_1.4fr_0.8fr]">
        {anatomy.parts.map(({ text, title, body, counts }) => (
          <li key={text} className="flex flex-col gap-4 bg-surface p-6 sm:p-8">
            <p className={`heading-6 wrap-anywhere sm:heading-5 ${counts ? '' : 'text-ink-muted'}`} translate="no">
              {counts ? <span className="inline-block max-w-full rounded-lg bg-ink px-2 text-canvas">{text}</span> : text}
            </p>
            <div className="flex flex-col gap-1">
              <h3 className="title-1">{title}</h3>
              <p className="body-3 text-ink-muted">{body}</p>
            </div>
          </li>
        ))}
      </ol>
      <figcaption className="body-3 text-ink-muted">{anatomy.note}</figcaption>
    </figure>
  )
}
