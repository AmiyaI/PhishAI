import { ArrowBendDownRightIcon, CheckCircleIcon, InfoIcon, QuestionIcon, WarningIcon, WarningOctagonIcon } from '@phosphor-icons/react'
import { useId, type Ref } from 'react'
import { Link } from 'react-router'
import type { Outcome, Result } from './check.ts'
import { checkPage } from './content.ts'
import { Readout } from './Readout.tsx'
import type { Tone } from './signs.ts'

const OUTCOME = {
  warning: { Icon: WarningOctagonIcon, colour: 'text-danger' },
  careful: { Icon: WarningIcon, colour: 'text-warning' },
  known: { Icon: CheckCircleIcon, colour: 'text-success' },
  nothing: { Icon: QuestionIcon, colour: 'text-ink-muted' },
} as const satisfies Record<Outcome, unknown>

const TONE = {
  danger: { Icon: WarningOctagonIcon, colour: 'text-danger', name: 'Strong sign' },
  caution: { Icon: WarningIcon, colour: 'text-warning', name: 'Worth a second look' },
  note: { Icon: InfoIcon, colour: 'text-ink-muted', name: 'Good to know' },
} as const satisfies Record<Tone, unknown>

/** A long message is mostly links to one place; the worst are first. */
const MAX_LISTED = 10

/** What the checker found in one address. `headingRef` takes the focus when the visitor asked for the check. */
export function CheckResult({ result, level = 2, headingRef }: { result: Result; level?: 2 | 3; headingRef?: Ref<HTMLHeadingElement> }) {
  const id = useId()
  const { Icon, colour } = OUTCOME[result.outcome]
  const leads = level === 2
  const Heading = leads ? 'h2' : 'h3'
  const Part = leads ? 'h3' : 'h4'
  const inset = leads ? 'px-4 sm:px-8' : 'px-4 sm:px-6'
  return (
    <section aria-labelledby={id} data-outcome={result.outcome} className={`scan-answer enter scroll-mt-24 flex flex-col gap-6 pb-6 ${leads ? 'sm:gap-8 sm:pb-8' : ''}`}>
      <div className={`scan-verdict flex items-start gap-3 py-6 sm:gap-4 ${leads ? 'sm:py-8' : ''} ${inset}`}>
        <Icon aria-hidden size={leads ? 40 : 28} weight="fill" className={`shrink-0 ${colour}`} />
        <div className="flex min-w-0 flex-col gap-2">
          <Heading ref={headingRef} id={id} tabIndex={-1} className={`focus:outline-none ${leads ? 'heading-5 sm:heading-4' : 'heading-6'}`}>
            {result.heading}
          </Heading>
          <p className="body-3 max-w-2xl">{result.summary}</p>
          <p className={`max-w-2xl ${leads ? 'title-1' : 'title-3'}`}>{result.advice}</p>
        </div>
      </div>

      <div className={`scan-readout -mt-6 flex flex-col gap-3 bg-canvas py-6 sm:py-8 ${leads ? 'sm:-mt-8' : ''} ${inset}`}>
        <Part className="title-4 text-ink-muted">{result.freeMailbox ? checkPage.mailboxLabel : checkPage.domainLabel}</Part>
        <Readout shown={result.shown} trick={result.trick} nobodys={result.freeMailbox} />
        <p className="body-6 text-ink-muted">{result.freeMailbox ? checkPage.mailboxNote : result.othersPublish ? checkPage.publishedNote : result.passesOn ? checkPage.passesOnNote : checkPage.domainNote}</p>
        {result.partOfMore && <p className="body-6 text-ink-muted">{result.others.length > 0 ? checkPage.ofSeveral(result.others.length + 1) : checkPage.partOfMore}</p>}
        {result.unread > 0 && <p className="body-6 text-ink-muted">{checkPage.unread(result.unread)}</p>}
      </div>

      <div className={`grid gap-8 ${inset} ${leads && result.signs.length > 0 ? 'lg:grid-cols-2 lg:gap-12' : ''}`}>
        {result.signs.length > 0 && (
          <div className="flex min-w-0 flex-col gap-4">
            <Part className="title-2">{checkPage.signsTitle}</Part>
            <ul className="flex flex-col gap-4">
              {result.signs.map((sign) => {
                const tone = TONE[sign.tone]
                return (
                  <li key={sign.id} data-sign={sign.id} className="flex gap-3">
                    <tone.Icon aria-hidden size={24} weight="fill" className={`shrink-0 ${tone.colour}`} />
                    <div className="flex min-w-0 flex-col gap-1">
                      <p className="title-3">
                        <span className="sr-only">{tone.name}: </span>
                        {sign.title}
                      </p>
                      <p className="body-6 break-words text-ink-muted">{sign.detail}</p>
                    </div>
                  </li>
                )
              })}
            </ul>
          </div>
        )}
        {leads && (
          <div className="flex min-w-0 flex-col gap-4">
            <Part className="title-2">{checkPage.stepsTitle}</Part>
            <ul className="flex list-disc flex-col gap-3 ps-6 body-3">
              {(result.onward ?? result).steps.map((step) => (
                <li key={step}>{step}</li>
              ))}
            </ul>
            <p className="body-6 text-ink-muted">
              {checkPage.clickedTitle}{' '}
              <Link to="/guides/clicked-a-phishing-link" className="text-link">
                {checkPage.clickedLink}
              </Link>
            </p>
          </div>
        )}
      </div>

      {result.onward && (
        <div className={`flex flex-col gap-4 ${leads ? inset : 'px-2'}`}>
          <Part className="flex items-center gap-2 title-2">
            <ArrowBendDownRightIcon aria-hidden size={20} weight="bold" />
            {checkPage.onwardTitle}
          </Part>
          <CheckResult result={result.onward} level={3} />
        </div>
      )}

      {result.others.length > 0 && (
        <div className={`flex flex-col gap-4 ${inset}`}>
          <Part className="title-2">{checkPage.othersTitle}</Part>
          <ul className="flex flex-col divide-y divide-line line-around">
            {result.others.slice(0, MAX_LISTED).map((other) => {
              const look = OUTCOME[other.outcome]
              return (
                <li key={other.id} data-other={other.outcome} className="flex gap-3 py-4">
                  <look.Icon aria-hidden size={24} weight="fill" className={`shrink-0 ${look.colour}`} />
                  <div className="flex min-w-0 flex-col gap-1">
                    <p className="title-3 break-all" translate="no">
                      <span className="text-ink-muted">{other.before}</span>
                      {other.domain}
                    </p>
                    <p className="body-6 break-words text-ink-muted">
                      {other.heading}
                      {other.reason && `. ${other.reason}`}
                    </p>
                  </div>
                </li>
              )
            })}
          </ul>
          {result.others.length > MAX_LISTED && <p className="body-6 text-ink-muted">{checkPage.othersMore(result.others.length - MAX_LISTED)}</p>}
        </div>
      )}
    </section>
  )
}
