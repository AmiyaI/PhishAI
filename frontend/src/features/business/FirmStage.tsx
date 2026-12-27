import { InfoIcon } from '@phosphor-icons/react'
import { useRef } from 'react'
import { Link } from 'react-router'
import { useSectionMotion } from '../../motion/useSectionMotion.ts'
import '../../styles/public.css'
import { Breadcrumbs } from '../reading/Breadcrumbs.tsx'
import { FindingPreview } from './FindingPreview.tsx'
import { businessEntry, type BusinessSlug } from './list.ts'
import { RecordPreview } from './RecordPreview.tsx'
import { useBusinessPage } from './useBusinessPage.ts'

/** The first screen of a page for firms: what it is, the state it is in, and one picture of what a firm would get. */
export function FirmStage({ slug }: { slug: BusinessSlug }) {
  const page = useBusinessPage(slug)
  const stage = useRef<HTMLDivElement>(null)
  const motion = useSectionMotion(stage)
  return (
    <div ref={stage} data-motion={motion} className="firm-stage pt-24">
      <span aria-hidden className="firm-glow" />
      <div className="stage-frame grid gap-12 lg:grid-cols-12 lg:items-center lg:gap-12">
        <header className="flex flex-col gap-6 lg:col-span-6">
          <div className="flex flex-col gap-4">
            <Breadcrumbs current={businessEntry(slug).name} />
            <h1 className="heading-3 sm:heading-2 lg:heading-1">{page.title}</h1>
            <p className="max-w-xl title-1 text-ink">{page.lead}</p>
          </div>
          <p className="flex max-w-xl items-start gap-3 line-around py-4 body-3">
            <InfoIcon aria-hidden size={20} weight="fill" className="mt-0.5 shrink-0 text-accent-ink" />
            {page.status}
          </p>
          <Link to={page.action?.to ?? '#ask'} className="btn btn-primary btn-lg btn-glow self-start">
            {page.action?.label ?? page.formTitle}
          </Link>
        </header>
        <div className="min-w-0 lg:col-span-6 lg:pt-6">{slug === 'teams' ? <RecordPreview /> : <FindingPreview />}</div>
      </div>
    </div>
  )
}
