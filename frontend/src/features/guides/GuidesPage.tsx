import { ArrowRightIcon, BrowserIcon, ChatTextIcon, EnvelopeSimpleIcon, LifebuoyIcon, LinkSimpleIcon, PhoneIcon, type Icon } from '@phosphor-icons/react'
import { Link } from 'react-router'
import { CHECK_PATH } from '../../site/seo/pages.ts'
import '../../styles/public.css'
import { Breadcrumbs } from '../reading/Breadcrumbs.tsx'
import { PracticeCard } from '../reading/PracticeCard.tsx'
import { guidesPage } from './content.ts'
import { GUIDES, guidePath, type GuideEntry, type GuideSlug } from './list.ts'
import { AFTER_A_CLICK, SPECIMENS, type Specimen } from './specimens.ts'

const MEDIUM = { 'An address': LinkSimpleIcon, 'An email': EnvelopeSimpleIcon, 'An address bar': BrowserIcon, 'A text': ChatTextIcon, 'A call': PhoneIcon, 'A sender': EnvelopeSimpleIcon } as const satisfies Record<Specimen['from'], Icon>

/** The telling line of a message, as large as it deserves. A picture of the guide, so it is not read out as part of its name. */
function Slip({ specimen }: { specimen: Specimen }) {
  const { before, marked, after, from } = specimen
  const address = !before.includes(' ') && !after.includes(' ')
  const short = before.length + marked.length + after.length <= 38
  const Icon = MEDIUM[from]
  return (
    <div aria-hidden className="flex h-full min-h-40 flex-col justify-between gap-6">
      <p className="flex items-center gap-2 title-4 text-ink-muted">
        <Icon size={20} weight="bold" className="shrink-0" />
        {from}
      </p>
      <p className={`text-ink-muted ${short ? 'heading-6 sm:heading-5 lg:heading-4' : 'heading-6 lg:heading-5'} ${address ? 'wrap-anywhere' : 'text-pretty'}`} translate="no">
        {before}
        <mark className={`evidence ${address ? 'inline-block max-w-full' : ''}`}>{marked}</mark>
        {after}
      </p>
    </div>
  )
}

/** The guide for somebody who has just clicked has no message to show: it names what may have happened. */
function AfterAClick() {
  return (
    <ul aria-hidden className="flex h-full min-h-40 flex-col justify-end gap-2 title-1">
      {AFTER_A_CLICK.map((line) => (
        <li key={line} className="flex items-center gap-2">
          <ArrowRightIcon size={18} weight="bold" className="shrink-0 text-accent-ink" />
          {line}
        </li>
      ))}
    </ul>
  )
}

function Tile({ guide }: { guide: GuideEntry & { slug: GuideSlug } }) {
  return (
    <Link to={guidePath(guide.slug)} className="shelf-item group flex h-full flex-col gap-4 rounded-3xl">
      <div className="relative grow rounded-3xl bg-surface p-6 sm:p-8">
        <span aria-hidden className="shelf-rim" />
        {guide.slug === 'clicked-a-phishing-link' ? <AfterAClick /> : <Slip specimen={SPECIMENS[guide.slug]} />}
      </div>
      <div className="flex flex-col gap-1 pe-4 sm:ps-2">
        <h3 className="title-1 transition-colors duration-300 ease-base group-hover:text-accent-ink">{guide.title}</h3>
        <p className="body-3 text-ink-muted">{guide.description}</p>
      </div>
    </Link>
  )
}

/** Every guide by the line that gives its scam away, and the two things a visitor in a hurry came for. */
export function GuidesPage() {
  const shortcuts = [
    { Icon: LifebuoyIcon, title: guidesPage.urgentTitle, body: guidesPage.urgentBody, action: guidesPage.urgentAction, to: guidePath('clicked-a-phishing-link') },
    { Icon: LinkSimpleIcon, title: guidesPage.checkerTitle, body: guidesPage.checkerBody, action: guidesPage.checkerAction, to: CHECK_PATH },
  ]
  return (
    <div className="shelf-stage pt-24">
      <span aria-hidden className="shelf-glow" />
      <div className="mx-auto flex w-full max-w-6xl flex-col gap-16 px-4 sm:px-6 lg:gap-24">
        <div className="grid gap-10 lg:grid-cols-12 lg:items-end lg:gap-12">
          <header className="flex flex-col gap-4 lg:col-span-7">
            <Breadcrumbs current={guidesPage.name} />
            <h1 className="heading-3 sm:heading-2 lg:heading-1">{guidesPage.title}</h1>
            <p className="max-w-prose title-1 text-ink">{guidesPage.lead}</p>
          </header>
          <ul className="flex flex-col divide-y divide-line line-around lg:col-span-5 lg:mt-8">
            {shortcuts.map(({ Icon, title, body, action, to }) => (
              <li key={to} className="flex gap-4 py-6">
                <Icon aria-hidden size={24} weight="bold" className="shrink-0 text-accent-ink" />
                <div className="flex flex-col items-start gap-2">
                  <h2 className="title-1">{title}</h2>
                  <p className="body-3 text-ink">{body}</p>
                  <Link to={to} className="text-link inline-flex items-center gap-1 py-2 title-3">
                    {action}
                    <ArrowRightIcon aria-hidden size={16} weight="bold" />
                  </Link>
                </div>
              </li>
            ))}
          </ul>
        </div>

        <section aria-labelledby="all-guides" className="flex flex-col gap-8">
          <h2 id="all-guides" className="heading-5 sm:heading-4">
            All guides
          </h2>
          <ul className="grid gap-x-4 gap-y-12 md:grid-cols-2 lg:gap-x-8">
            {GUIDES.map((guide) => (
              <li key={guide.slug}>
                <Tile guide={guide} />
              </li>
            ))}
          </ul>
        </section>
        <PracticeCard />
      </div>
    </div>
  )
}
