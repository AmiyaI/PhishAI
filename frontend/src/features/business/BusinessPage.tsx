import { InfoIcon } from '@phosphor-icons/react'
import { Link } from 'react-router'
import { Breadcrumbs } from '../reading/Breadcrumbs.tsx'
import { QuestionList } from '../reading/QuestionList.tsx'
import { businessPages } from './content.ts'
import { InterestForm } from './InterestForm.tsx'
import { businessEntry, type BusinessSlug } from './list.ts'

/** A page for firms: what the offer is and is not, and one address to ask about it. */
export function BusinessPage({ slug }: { slug: BusinessSlug }) {
  const page = businessPages[slug]
  const { name, interest } = businessEntry(slug)
  return (
    <div className="mx-auto mt-8 flex w-full max-w-3xl flex-col gap-16 px-4 pt-24 sm:px-6">
      <header className="flex flex-col gap-4">
        <Breadcrumbs current={name} />
        <h1 className="heading-3 sm:heading-2">{page.title}</h1>
        <p className="title-1 text-ink-muted">{page.lead}</p>
        <p className="flex items-start gap-3 rounded-xl bg-surface p-4 body-3">
          <InfoIcon aria-hidden size={20} weight="fill" className="mt-0.5 shrink-0 text-accent-ink" />
          {page.status}
        </p>
        <Link to="#ask" className="btn btn-primary btn-lg self-start">
          {page.formTitle}
        </Link>
      </header>

      {page.parts.map((part) => (
        <section key={part.id} aria-labelledby={part.id} className="flex flex-col gap-6">
          <div className="flex flex-col gap-2">
            <h2 id={part.id} className="heading-5">
              {part.title}
            </h2>
            {part.intro && <p className="body-3 text-ink-muted">{part.intro}</p>}
          </div>
          <dl className="grid gap-2 sm:grid-cols-2">
            {part.items.map((item) => (
              <div key={item.title} className="flex flex-col gap-2 rounded-2xl bg-surface p-6 last:odd:sm:col-span-2">
                <dt className="title-3">{item.title}</dt>
                <dd className="body-6 text-ink-muted">{item.body}</dd>
              </div>
            ))}
          </dl>
        </section>
      ))}

      <section aria-labelledby="ask" className="flex flex-col gap-6 rounded-2xl border border-line bg-surface p-4 sm:p-8">
        <div className="flex flex-col gap-2">
          <h2 id="ask" className="heading-5">
            {page.formTitle}
          </h2>
          <p className="body-3 text-ink-muted">{page.formBody}</p>
        </div>
        <InterestForm interest={interest} submit={page.submit} />
      </section>

      <section aria-labelledby="meanwhile" className="flex flex-col gap-4">
        <h2 id="meanwhile" className="heading-5">
          {page.meanwhile.title}
        </h2>
        <ul className="flex list-disc flex-col gap-2 ps-6 body-3">
          {page.meanwhile.items.map((item) => (
            <li key={item.to}>
              {item.text}{' '}
              <Link to={item.to} className="text-link">
                {item.link}
              </Link>
              .
            </li>
          ))}
        </ul>
      </section>

      <QuestionList title="Questions people ask" items={page.questions} />
    </div>
  )
}
