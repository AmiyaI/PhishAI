import { ArrowRightIcon } from '@phosphor-icons/react'
import { useId } from 'react'
import { Link } from 'react-router'
import { practice } from './content.ts'

/** The way on from every reading page: the demo on the home page. */
export function PracticeCard({ title = practice.title, body = practice.body }: { title?: string; body?: string }) {
  const id = useId()
  return (
    <section aria-labelledby={id} className="flex flex-col items-start gap-4 rounded-2xl bg-surface p-6 sm:p-8">
      <div className="flex flex-col gap-2">
        <h2 id={id} className="heading-6">
          {title}
        </h2>
        <p className="body-3 text-ink-muted">{body}</p>
      </div>
      <Link to="/#demo" className="btn btn-primary">
        {practice.action}
        <ArrowRightIcon aria-hidden size={16} weight="bold" />
      </Link>
    </section>
  )
}
