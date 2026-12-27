import { ArrowDownIcon, ArrowRightIcon } from '@phosphor-icons/react'
import { Link } from 'react-router'
import { useSiteUrl } from '../../site/siteUrl.ts'
import { article, jsonLdText } from '../../site/seo/structuredData.ts'
import { Breadcrumbs } from '../reading/Breadcrumbs.tsx'
import { PracticeCard } from '../reading/PracticeCard.tsx'
import { QuestionList } from '../reading/QuestionList.tsx'
import { SplitSection } from '../reading/SplitSection.tsx'
import { BlockView, RichText } from './blocks.tsx'
import { GuideStage } from './GuideStage.tsx'
import { sourceIds, type Block, type Fact, type Guide } from './guide.ts'
import { GUIDES_PATH, guideEntry, guidePath, longDate } from './list.ts'
import { SOURCES, type SourceId } from './sources.ts'

function factsOf(block: Block): readonly Fact[] {
  if (block.kind === 'text') return [block]
  return block.kind === 'list' || block.kind === 'steps' ? block.items : []
}

/** Every source the guide names, once, in the order it is met. */
function sourcesOf(guide: Guide): SourceId[] {
  return [...new Set(guide.sections.flatMap((section) => section.blocks.flatMap(factsOf)).flatMap((fact) => sourceIds(fact.source)))]
}

/** The whole answer in a few lines, numbered, for a reader in a hurry. */
function ShortAnswer({ lines, large }: { lines: Guide['short']; large: boolean }) {
  return (
    <section aria-labelledby="short-answer" className="flex flex-col gap-4">
      <h2 id="short-answer" className="heading-6 scroll-mt-24">
        The short answer
      </h2>
      <ol className="flex flex-col divide-y divide-line line-around">
        {lines.map((line, index) => (
          <li key={index} className={`flex gap-4 ${large ? 'py-6 title-1' : 'py-4 body-2'}`}>
            <span aria-hidden className="w-4 shrink-0 text-ink-muted">
              {index + 1}
            </span>
            <p className="min-w-0">
              <RichText text={line} />
            </p>
          </li>
        ))}
      </ol>
    </section>
  )
}

/** Every section of the guide. `large`: rows to hit with a thumb, where finding the right one is the whole point. */
function OnThisPage({ sections, large = false }: { sections: Guide['sections']; large?: boolean }) {
  return (
    <nav aria-labelledby="on-this-page" className={`flex flex-col ${large ? 'gap-4' : 'gap-2'}`}>
      <h2 id="on-this-page" className={large ? 'heading-6' : 'title-4 text-ink-muted'}>
        On this page
      </h2>
      <ul className={large ? 'flex flex-col divide-y divide-line line-around' : 'flex flex-col'}>
        {sections.map((section) => (
          <li key={section.id}>
            {large ? (
              <Link to={`#${section.id}`} className="group flex items-center justify-between gap-4 rounded-lg py-4 title-1 transition-colors duration-300 ease-base hover:text-accent-ink">
                {section.heading}
                <ArrowDownIcon aria-hidden size={20} weight="bold" className="shrink-0 text-ink-muted" />
              </Link>
            ) : (
              <Link to={`#${section.id}`} className="text-link inline-block py-2 body-3">
                {section.heading}
              </Link>
            )}
          </li>
        ))}
      </ul>
    </nav>
  )
}

/**
 * A guide opens on the thing itself: the message with its red flags marked, beside the short answer.
 * The one for somebody who has just clicked opens on the answer and the way to what happened.
 */
export function GuidePage({ guide }: { guide: Guide }) {
  const siteUrl = useSiteUrl()
  const entry = guideEntry(guide.slug)
  const sources = sourcesOf(guide)
  const urgent = guide.slug === 'clicked-a-phishing-link'
  const [first, ...rest] = guide.sections
  const later = urgent ? guide.sections : rest
  return (
    <div className="overflow-x-clip pt-24">
    <div className="mx-auto flex w-full max-w-6xl flex-col gap-16 px-4 sm:px-6 lg:gap-24">
      <article className="flex flex-col gap-16 lg:gap-24">
        <script type="application/ld+json">{jsonLdText(article(siteUrl, { ...entry, path: guidePath(guide.slug), description: guide.lead }))}</script>
        <div className={`grid gap-12 lg:grid-cols-12 lg:gap-x-12 lg:gap-y-10 ${urgent ? '' : 'lg:grid-rows-[auto_1fr]'}`}>
          <header className={`flex flex-col gap-4 ${urgent ? 'max-w-3xl lg:col-span-12' : 'lg:col-span-5'}`}>
            <Breadcrumbs up={[{ label: 'Guides', to: GUIDES_PATH }]} current={entry.name} />
            <h1 className="heading-3 sm:heading-2">{entry.title}</h1>
            <p className="title-1 text-ink-muted">{guide.lead}</p>
            <p className="caption-2 text-ink-muted">
              By PhishAI. Last updated <time dateTime={entry.modified}>{longDate(entry.modified)}</time>
            </p>
            {!urgent && (
              <Link to="#short-answer" className="text-link inline-flex items-center gap-1 self-start py-2 title-3 lg:hidden">
                Go to the short answer
                <ArrowDownIcon aria-hidden size={16} weight="bold" />
              </Link>
            )}
          </header>
          {!urgent && first && (
            <div className="min-w-0 lg:col-span-7 lg:col-start-6 lg:row-span-2 lg:row-start-1 lg:pt-12">
              <GuideStage section={first} />
            </div>
          )}
          <div className={urgent ? 'lg:col-span-7' : 'flex flex-col gap-10 self-start lg:sticky lg:top-24 lg:col-span-5 lg:col-start-1 lg:row-start-2'}>
            <ShortAnswer lines={guide.short} large={urgent} />
            {!urgent && <OnThisPage sections={guide.sections} />}
          </div>
          {urgent && (
            <div className="lg:col-span-5">
              <OnThisPage sections={guide.sections} large />
            </div>
          )}
        </div>

        {later.map((section) => (
          <SplitSection key={section.id} id={section.id} title={section.heading}>
            {section.blocks.map((block, index) => (
              <BlockView key={index} block={block} />
            ))}
          </SplitSection>
        ))}

        <QuestionList title="Questions people ask" items={guide.questions} />

        {sources.length > 0 && (
          <SplitSection id="sources" title="Sources">
            <ul className="flex flex-col gap-1 body-3">
              {sources.map((id) => (
                <li key={id}>
                  <a href={SOURCES[id].url} target="_blank" rel="noopener noreferrer" className="text-link inline-block py-1">
                    {SOURCES[id].name}
                    <span className="sr-only">, opens in a new tab</span>
                  </a>
                </li>
              ))}
            </ul>
          </SplitSection>
        )}
      </article>

      <SplitSection id="read-next" title="Read next">
        <ul className="grid gap-x-8 sm:grid-cols-2">
          {guide.next.map((slug) => (
            <li key={slug}>
              <GuideLink slug={slug} />
            </li>
          ))}
        </ul>
      </SplitSection>
      <PracticeCard />
    </div>
    </div>
  )
}

/** The way to another guide: its title and what it is about. */
function GuideLink({ slug }: { slug: Guide['slug'] }) {
  const entry = guideEntry(slug)
  return (
    <Link to={guidePath(slug)} className="group flex h-full flex-col gap-2 rounded-lg py-2">
      <h3 className="flex items-start justify-between gap-3 title-1 transition-colors duration-300 ease-base group-hover:text-accent-ink">
        {entry.title}
        <ArrowRightIcon aria-hidden size={20} weight="bold" className="mt-0.5 shrink-0" />
      </h3>
      <p className="body-3 text-ink-muted">{entry.description}</p>
    </Link>
  )
}
