import { CheckIcon, CopyIcon, XIcon, type Icon } from '@phosphor-icons/react'
import type { ReactNode } from 'react'
import { useTeamFeature } from '../../site/teamFeature.ts'
import type { BusinessSlug } from './list.ts'
import { invitationPreview, reportPreview } from './previews.ts'

const SHEET = 'flex min-w-0 flex-col gap-6 rounded-3xl border border-line bg-surface p-6 sm:p-8'

/** The one picture in the middle of a page for firms, across its whole width: what the offer is like to hold. Nothing in it can be pressed. */
function Moment({ id, title, intro, label, note, children }: { id: string; title: string; intro: string; label: string; note: string; children: ReactNode }) {
  return (
    <section id={id} aria-labelledby={`${id}-title`} className="flex scroll-mt-24 flex-col gap-8">
      <div className="flex flex-col gap-3">
        <h2 id={`${id}-title`} className="heading-4 sm:heading-3">
          {title}
        </h2>
        <p className="max-w-2xl title-1 text-ink-muted">{intro}</p>
      </div>
      <figure className="flex flex-col gap-4">
        <div className="grid gap-4 lg:grid-cols-12">{children}</div>
        <figcaption className="flex flex-wrap items-center gap-3 body-6 text-ink-muted">
          <span className="rounded-full bg-surface-3 px-3 py-1 caption-1 text-ink">{label}</span>
          {note}
        </figcaption>
      </figure>
    </section>
  )
}

function Marks({ title, items, icon: Mark, tone }: { title: string; items: readonly string[]; icon: Icon; tone: string }) {
  return (
    <div className="flex flex-col gap-3">
      <p className="title-3">{title}</p>
      <ul className="flex flex-col gap-2 body-3">
        {items.map((item) => (
          <li key={item} className="flex items-start gap-3">
            <Mark aria-hidden size={18} weight="bold" className={`mt-1 shrink-0 ${tone}`} />
            {item}
          </li>
        ))}
      </ul>
    </div>
  )
}

function InvitationMoment() {
  const p = invitationPreview
  const note = useTeamFeature()?.pictureNote ?? p.note
  return (
    <Moment id="invitation" title={p.title} intro={p.intro} label={p.label} note={note}>
      <div className={`${SHEET} justify-between lg:col-span-5`}>
        <p className="heading-6">{p.linkTitle}</p>
        <div className="flex flex-col gap-3">
          <p className="title-4">{p.linkLabel}</p>
          <p className="truncate rounded-lg border border-line bg-canvas px-4 py-3 body-3" translate="no">
            {p.link}
            <span aria-hidden className="text-ink-muted">••••••••••••••••••••••••</span>
          </p>
          <p className="flex items-center gap-2 self-start rounded-full bg-surface-3 px-4 py-2 title-4">
            <CopyIcon aria-hidden size={18} weight="bold" />
            {p.copy}
          </p>
        </div>
        <p className="body-3 text-ink-muted">{p.linkNote}</p>
      </div>
      <div className={`${SHEET} lg:col-span-7`}>
        <div className="flex flex-col gap-2">
          <p className="heading-5 sm:heading-4">{p.joinTitle}</p>
          <p className="body-3 text-ink-muted">{p.joinIntro}</p>
        </div>
        <div className="grid gap-6 line-around py-6 sm:grid-cols-2">
          <Marks title={p.seesTitle} items={p.sees} icon={CheckIcon} tone="text-ink-muted" />
          <Marks title={p.neverTitle} items={p.never} icon={XIcon} tone="text-danger" />
        </div>
        <p className="self-start rounded-full bg-surface-3 px-6 py-3 title-3">{p.join}</p>
      </div>
    </Moment>
  )
}

function SheetHead({ page, title, intro }: { page: string; title: string; intro: string }) {
  return (
    <div className="flex flex-col gap-2">
      <p className="flex justify-between gap-4 caption-1 text-ink-muted">
        <span>Brand watch: Harbor Dental</span>
        <span className="shrink-0">{page}</span>
      </p>
      <p className="heading-6 sm:heading-5">{title}</p>
      <p className="body-3 text-ink-muted">{intro}</p>
    </div>
  )
}

function ReportMoment() {
  const { pages, ...p } = reportPreview
  const [first, second] = pages
  return (
    <Moment id="report" title={p.title} intro={p.intro} label={p.label} note={p.note}>
      <div className={`${SHEET} lg:col-span-6`}>
        <SheetHead {...first} />
        <div className="flex flex-col gap-2">
          <p className="title-3">{first.firstTitle}</p>
          <p className="heading-6 wrap-anywhere" translate="no">
            {first.address.before}
            <mark className="evidence">{first.address.marked}</mark>
            {first.address.after}
          </p>
          <p className="body-3 text-ink-muted">{first.reason}</p>
        </div>
        <div className="flex flex-col gap-2">
          <p className="title-3">{first.sureTitle}</p>
          <ul className="flex flex-col divide-y divide-line line-around body-3">
            {first.sure.map(({ text, state }) => (
              <li key={text} className="flex justify-between gap-4 py-3">
                {text}
                <span className="shrink-0 title-3 text-ink-muted">{state}</span>
              </li>
            ))}
          </ul>
        </div>
      </div>
      <div className={`${SHEET} lg:col-span-6`}>
        <SheetHead {...second} />
        <ol className="flex flex-col gap-2 body-3">
          {second.steps.map((step, index) => (
            <li key={step} className="flex gap-3">
              <span aria-hidden className="w-4 shrink-0 title-3 text-ink-muted">
                {index + 1}
              </span>
              {step}
            </li>
          ))}
        </ol>
        <div className="flex flex-col gap-2">
          <p className="title-3">{second.draftTitle}</p>
          <p className="rounded-xl bg-surface-3 p-4 body-3" translate="no">
            {second.draft}
          </p>
        </div>
        <div className="flex flex-col gap-2">
          <p className="title-3">{second.limitsTitle}</p>
          <p className="body-3 text-ink-muted">{second.limits}</p>
        </div>
      </div>
    </Moment>
  )
}

export function FirmMoment({ slug }: { slug: BusinessSlug }) {
  return slug === 'teams' ? <InvitationMoment /> : <ReportMoment />
}
