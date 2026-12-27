import { Link } from 'react-router'
import { QuestionList } from '../reading/QuestionList.tsx'
import { PointList, SplitSection } from '../reading/SplitSection.tsx'
import { businessPages } from './content.ts'
import { FirmStage } from './FirmStage.tsx'
import { InterestForm } from './InterestForm.tsx'
import { businessEntry, type BusinessSlug } from './list.ts'

/** A page for firms: what the offer is and is not, and one address to ask about it. */
export function BusinessPage({ slug }: { slug: BusinessSlug }) {
  const page = businessPages[slug]
  return (
    <div className="flex flex-col gap-16 lg:gap-24">
      <FirmStage slug={slug} />
      <div className="mx-auto flex w-full max-w-6xl flex-col gap-16 px-4 sm:px-6 lg:gap-24">
        {page.parts.map((part) => (
          <SplitSection key={part.id} id={part.id} title={part.title} intro={part.intro}>
            <PointList items={part.items} />
          </SplitSection>
        ))}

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
