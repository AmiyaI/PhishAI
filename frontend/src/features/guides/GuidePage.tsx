import { ArrowRightIcon } from '@phosphor-icons/react'
import { Link } from 'react-router'
import { useSiteUrl } from '../../site/siteUrl.ts'
import { article, jsonLdText } from '../../site/seo/structuredData.ts'
import { Breadcrumbs } from '../reading/Breadcrumbs.tsx'
import { PracticeCard } from '../reading/PracticeCard.tsx'
import { QuestionList } from '../reading/QuestionList.tsx'
import { BlockView, RichText } from './blocks.tsx'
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

export function GuidePage({ guide }: { guide: Guide }) {
  const siteUrl = useSiteUrl()
  const entry = guideEntry(guide.slug)
  const sources = sourcesOf(guide)
  return (
    <div className="mx-auto mt-8 flex w-full max-w-3xl flex-col gap-16 px-4 pt-24 sm:px-6">
      <article className="flex flex-col gap-16">
        <script type="application/ld+json">{jsonLdText(article(siteUrl, { ...entry, path: guidePath(guide.slug), description: guide.lead }))}</script>
        <header className="flex flex-col gap-4">
          <Breadcrumbs up={[{ label: 'Guides', to: GUIDES_PATH }]} current={entry.name} />
          <h1 className="heading-3 sm:heading-2">{entry.title}</h1>
          <p className="title-1 text-ink-muted">{guide.lead}</p>
          <p className="caption-2 text-ink-muted">
            By PhishAI. Last updated <time dateTime={entry.modified}>{longDate(entry.modified)}</time>
          </p>
        </header>

        <section aria-labelledby="short-answer" className="flex flex-col gap-4 rounded-2xl border border-accent bg-surface p-6 sm:p-8">
          <h2 id="short-answer" className="heading-6">
            The short answer
          </h2>
          <ol className="flex list-decimal flex-col gap-3 ps-6 body-2">
            {guide.short.map((line, index) => (
              <li key={index}>
                <RichText text={line} />
              </li>
            ))}
          </ol>
        </section>

        <nav aria-labelledby="on-this-page" className="flex flex-col gap-2">
          <h2 id="on-this-page" className="title-4 text-ink-muted">
            On this page
          </h2>
          <ul className="grid sm:grid-cols-2">
            {guide.sections.map((section) => (
              <li key={section.id}>
                <Link to={`#${section.id}`} className="text-link inline-block py-2 body-5">
                  {section.heading}
                </Link>
              </li>
            ))}
          </ul>
        </nav>

        {guide.sections.map((section) => (
          <section key={section.id} id={section.id} aria-labelledby={`${section.id}-title`} className="flex scroll-mt-24 flex-col gap-6">
            <h2 id={`${section.id}-title`} className="heading-5 sm:heading-4">
              {section.heading}
            </h2>
            {section.blocks.map((block, index) => (
              <BlockView key={index} block={block} />
            ))}
          </section>
        ))}

        <QuestionList title="Questions people ask" items={guide.questions} />

        {sources.length > 0 && (
          <section aria-labelledby="sources" className="flex flex-col gap-3">
            <h2 id="sources" className="heading-6">
              Sources
            </h2>
            <ul className="flex flex-col gap-1 body-6">
              {sources.map((id) => (
                <li key={id}>
                  <a href={SOURCES[id].url} target="_blank" rel="noopener noreferrer" className="text-link inline-block py-1">
                    {SOURCES[id].name}
                    <span className="sr-only">, opens in a new tab</span>
                  </a>
                </li>
              ))}
            </ul>
          </section>
        )}
      </article>

      <section aria-labelledby="read-next" className="flex flex-col gap-4">
        <h2 id="read-next" className="heading-6">
          Read next
        </h2>
        <ul className="grid gap-2 sm:grid-cols-2">
          {guide.next.map((slug) => (
            <li key={slug}>
              <GuideLink slug={slug} />
            </li>
          ))}
        </ul>
      </section>
      <PracticeCard />
    </div>
  )
}

export function GuideLink({ slug, heading: Heading = 'h3' }: { slug: Guide['slug']; heading?: 'h2' | 'h3' }) {
  const entry = guideEntry(slug)
  return (
    <Link
      to={guidePath(slug)}
      className="group flex h-full flex-col gap-2 rounded-2xl bg-surface p-6 transition-colors duration-300 ease-base hover:bg-surface-2"
    >
      <Heading className="flex items-start justify-between gap-3 title-1">
        {entry.title}
        <ArrowRightIcon aria-hidden size={20} weight="bold" className="mt-0.5 shrink-0 text-ink-muted transition-colors duration-300 ease-base group-hover:text-ink" />
      </Heading>
      <p className="body-6 text-ink-muted">{entry.description}</p>
    </Link>
  )
}
