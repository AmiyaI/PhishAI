import { ArrowRightIcon } from '@phosphor-icons/react'
import { useId } from 'react'
import { Link } from 'react-router'
import '../../styles/public.css'
import { practice } from './content.ts'

/** The way on from every reading page: the demo on the home page. */
export function PracticeCard({ title = practice.title, body = practice.body }: { title?: string; body?: string }) {
  const id = useId()
  return (
    <section aria-labelledby={id} className="practice-stage flex flex-col gap-8 px-6 py-12 sm:p-12 lg:flex-row lg:items-end lg:justify-between lg:p-16">
      <div className="flex max-w-xl flex-col gap-4">
        <h2 id={id} className="heading-4 sm:heading-3">
          {title}
        </h2>
        <p className="body-3 text-ink">{body}</p>
      </div>
      <Link to="/#demo" className="btn btn-primary btn-lg btn-glow shrink-0 self-start lg:self-end">
        {practice.action}
        <ArrowRightIcon aria-hidden size={18} weight="bold" />
      </Link>
    </section>
  )
}
