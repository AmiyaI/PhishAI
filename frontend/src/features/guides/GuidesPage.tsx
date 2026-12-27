import { ArrowRightIcon, LifebuoyIcon, LinkSimpleIcon, PhoneIcon, UserIcon } from '@phosphor-icons/react'
import { Link } from 'react-router'
import { SenderAvatar } from '../../scenario/brand/Brand.tsx'
import { BrowserAddressBar, BrowserTabStrip, MailToolbar } from '../../scenario/frames.tsx'
import { CHECK_PATH } from '../../site/seo/pages.ts'
import '../../styles/public.css'
import { Breadcrumbs } from '../reading/Breadcrumbs.tsx'
import { PracticeCard } from '../reading/PracticeCard.tsx'
import { guidesPage } from './content.ts'
import { GUIDES, guidePath, type GuideEntry, type GuideSlug } from './list.ts'
import { AFTER_A_CLICK, OPENING, SPECIMENS, type Specimen } from './specimens.ts'
import { TextMessage } from './TextMessage.tsx'

/** The telling line with its mark. */
function Line({ specimen: { before, marked, after }, className }: { specimen: Specimen; className: string }) {
  const address = !before.includes(' ') && !after.includes(' ')
  return (
    <p className={`${className} ${address ? 'wrap-anywhere' : 'text-pretty'}`} translate="no">
      {before}
      <mark className="evidence">{marked}</mark>
      {after}
    </p>
  )
}

const FRAME = 'overflow-hidden rounded-2xl border border-line bg-canvas'

/** The telling line of a message, in the thing it came in: a bubble, a browser, a mail, a call. A picture of the guide, so it is not read out as part of its name. */
function Slip({ specimen }: { specimen: Specimen }) {
  switch (specimen.from) {
    case 'A text':
      return (
        <div className="flex flex-col gap-3">
          <span className="grid size-10 place-items-center rounded-full bg-surface-3 text-ink-muted">
            <UserIcon size={20} weight="fill" />
          </span>
          <Line specimen={specimen} className="rounded-2xl bg-surface-3 px-4 py-3 body-2 sm:title-1" />
        </div>
      )
    case 'A call':
      return (
        <div className="flex items-start gap-4">
          <span className="grid size-12 shrink-0 place-items-center rounded-full bg-surface-3 text-ink">
            <PhoneIcon size={24} weight="fill" />
          </span>
          <blockquote className="flex min-w-0 flex-col gap-2">
            <p className="title-4 text-ink-muted">On the phone</p>
            <Line specimen={{ ...specimen, before: `“${specimen.before}`, after: `${specimen.after}”` }} className="body-2 sm:heading-6" />
          </blockquote>
        </div>
      )
    case 'An email':
      return (
        <div className={FRAME}>
          <MailToolbar />
          <Line specimen={specimen} className="px-4 py-6 body-2 sm:px-6 sm:heading-6" />
        </div>
      )
    case 'A sender':
      return (
        <div className={FRAME}>
          <MailToolbar />
          <div className="flex items-center gap-3 px-4 py-6 sm:px-6">
            <SenderAvatar name={specimen.before} />
            <div className="flex min-w-0 flex-col">
              <p className="title-4 text-ink-muted">From</p>
              <Line specimen={specimen} className="title-1 sm:heading-6" />
            </div>
          </div>
        </div>
      )
    case 'An address bar': {
      const { before, marked, after } = specimen
      return (
        <div className={FRAME}>
          <BrowserTabStrip tab="Sign in" />
          <BrowserAddressBar url={before + marked + after} address={<Line specimen={specimen} className="min-w-0 body-3 text-ink sm:title-1" />} />
        </div>
      )
    }
    case 'An address':
      return <Line specimen={specimen} className="heading-6 text-ink-muted sm:heading-5" />
  }
}

/** The guide for somebody who has just clicked has no message to show: it names what may have happened. */
function AfterAClick() {
  return (
    <ul className="flex flex-col gap-2 title-1">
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
      <div aria-hidden className="relative flex grow flex-col justify-center rounded-3xl bg-surface p-4 sm:p-8">
        <span className="shelf-rim" />
        {guide.slug === 'clicked-a-phishing-link' ? <AfterAClick /> : <Slip specimen={SPECIMENS[guide.slug]} />}
      </div>
      <div className="flex flex-col gap-1 pe-4 sm:ps-2">
        <h3 className="title-1 transition-colors duration-300 ease-base group-hover:text-accent-ink">{guide.title}</h3>
        <p className="body-3 text-ink-muted">{guide.description}</p>
      </div>
    </Link>
  )
}

/** A scam as it arrives, with what gives it away marked and named: what every guide does, in the first screen. */
function Opening() {
  const { slug, from, body, flags, note } = OPENING
  return (
    <figure className="flex flex-col gap-4">
      <TextMessage from={from} body={body} evidence={flags.map((flag) => flag.evidence)} />
      <figcaption className="flex flex-col gap-4">
        <ol className="grid gap-x-6 gap-y-2 sm:grid-cols-2">
          {flags.map((flag, index) => (
            <li key={flag.evidence} className="flex items-start gap-3 title-3">
              <span aria-hidden className="grid size-6 shrink-0 place-items-center rounded-full bg-accent caption-3 text-on-accent">
                {index + 1}
              </span>
              {flag.label}
            </li>
          ))}
        </ol>
        <p className="body-6 text-ink">
          {note}{' '}
          <Link to={guidePath(slug)} className="text-link">
            {guidesPage.openingAction}
          </Link>
        </p>
      </figcaption>
    </figure>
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
      <div className="flex flex-col gap-16 lg:gap-24">
        <div className="stage-frame grid gap-x-12 gap-y-8 lg:grid-cols-12 lg:grid-rows-[auto_1fr]">
          <header className="flex flex-col gap-4 lg:col-span-6">
            <Breadcrumbs current={guidesPage.name} />
            <h1 className="heading-3 sm:heading-2 lg:heading-1">{guidesPage.title}</h1>
            <p className="max-w-prose title-1 text-ink">{guidesPage.lead}</p>
          </header>
          <ul className="flex flex-col divide-y divide-line line-around lg:col-span-6 lg:col-start-1 lg:self-start">
            {shortcuts.map(({ Icon, title, body, action, to }) => (
              <li key={to} className="flex gap-4 py-3 sm:py-4">
                <Icon aria-hidden size={24} weight="bold" className="mt-2 shrink-0 text-accent-ink sm:mt-0" />
                <div className="flex flex-col items-start gap-1">
                  <h2 className="title-1 max-sm:sr-only">{title}</h2>
                  <p className="body-3 text-ink max-sm:sr-only">{body}</p>
                  <Link to={to} className="text-link inline-flex items-center gap-1 py-2 title-3">
                    {action}
                    <ArrowRightIcon aria-hidden size={16} weight="bold" />
                  </Link>
                </div>
              </li>
            ))}
          </ul>
          <div className="min-w-0 lg:col-span-6 lg:col-start-7 lg:row-span-2 lg:row-start-1 lg:pt-6">
            <Opening />
          </div>
        </div>

        <section aria-labelledby="all-guides" className="mx-auto flex w-full max-w-6xl flex-col gap-8 px-4 sm:px-6">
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
        <div className="mx-auto w-full max-w-6xl px-4 sm:px-6">
          <PracticeCard />
        </div>
      </div>
    </div>
  )
}
