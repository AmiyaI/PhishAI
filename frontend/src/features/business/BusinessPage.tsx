import { XIcon } from '@phosphor-icons/react'
import { Link } from 'react-router'
import { QuestionList } from '../reading/QuestionList.tsx'
import { PointList, SplitSection } from '../reading/SplitSection.tsx'
import { FirmStage } from './FirmStage.tsx'
import { InterestForm } from './InterestForm.tsx'
import { FirmMoment } from './Moments.tsx'
import { businessEntry, type BusinessSlug } from './list.ts'
import { useBusinessPage } from './useBusinessPage.ts'

/** A page for firms: what the offer is and is not, and one address to ask about it. */
export function BusinessPage({ slug }: { slug: BusinessSlug }) {
  const page = useBusinessPage(slug)
  return (
    <div className="flex flex-col gap-16 lg:gap-24">
      <FirmStage slug={slug} />
      <div className="mx-auto flex w-full max-w-6xl flex-col gap-16 px-4 sm:px-6 lg:gap-24">
        <SplitSection id={page.offer.id} title={page.offer.title} intro={page.offer.intro}>
          <PointList items={page.offer.items} />
        </SplitSection>

        <FirmMoment slug={slug} />

        <SplitSection id={page.limits.id} title={page.limits.title}>
          <ul className="flex flex-col divide-y divide-line line-around body-3">
            {page.limits.items.map((item) => (
              <li key={item.title} className="flex gap-3 py-4">
                <XIcon aria-hidden size={18} weight="bold" className="mt-1 shrink-0 text-ink-muted" />
                <p>
                  <strong className="title-2">{item.title}.</strong> <span className="text-ink-muted">{item.body}</span>
                </p>
              </li>
            ))}
          </ul>
        </SplitSection>

        <SplitSection id="ask" title={page.formTitle} intro={page.formBody}>
          <div className="max-w-xl">
            <InterestForm interest={businessEntry(slug).interest} submit={page.submit} />
          </div>
        </SplitSection>

        <SplitSection id="meanwhile" title={page.meanwhile.title}>
          <ul className="flex flex-col divide-y divide-line line-around body-3">
            {page.meanwhile.items.map((item) => (
              <li key={item.to} className="py-4">
                {item.text}{' '}
                <Link to={item.to} className="text-link">
                  {item.link}
                </Link>
                .
              </li>
            ))}
          </ul>
        </SplitSection>

        <QuestionList title="Questions people ask" items={page.questions} />
      </div>
    </div>
  )
}
