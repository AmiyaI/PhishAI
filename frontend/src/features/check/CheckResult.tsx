import { ArrowBendDownRightIcon, CheckCircleIcon, InfoIcon, QuestionIcon, WarningIcon, WarningOctagonIcon } from '@phosphor-icons/react'
import { useId, type Ref } from 'react'
import { Link } from 'react-router'
import type { Outcome, Result } from './check.ts'
import { checkPage } from './content.ts'
import type { Tone } from './signs.ts'

const OUTCOME = {
  warning: { Icon: WarningOctagonIcon, colour: 'text-danger', edge: 'border-danger' },
  careful: { Icon: WarningIcon, colour: 'text-warning', edge: 'border-warning' },
  known: { Icon: CheckCircleIcon, colour: 'text-success', edge: 'border-success' },
  nothing: { Icon: QuestionIcon, colour: 'text-ink-muted', edge: 'border-line' },
} as const satisfies Record<Outcome, unknown>

const TONE = {
  danger: { Icon: WarningOctagonIcon, colour: 'text-danger', name: 'Strong sign' },
  caution: { Icon: WarningIcon, colour: 'text-warning', name: 'Worth a second look' },
  note: { Icon: InfoIcon, colour: 'text-ink-muted', name: 'Good to know' },
} as const satisfies Record<Tone, unknown>

/** A long message is mostly links to one place; the worst are first. */
const MAX_LISTED = 10

/** The address with the one part that counts marked. It is text: nothing here can open it. */
function MarkedAddress({ shown }: { shown: Result['shown'] }) {
  return (
    <p className="rounded-xl bg-canvas p-4 title-1 break-all" translate="no">
      <span className="text-ink-muted">{shown.before}</span>
      <mark className="evidence inline-block max-w-full">{shown.domain}</mark>
      <span className="text-ink-muted">{shown.after}</span>
    </p>
  )
}

/** What the checker found in one address. `headingRef` takes the focus when the visitor asked for the check. */
export function CheckResult({ result, level = 2, headingRef }: { result: Result; level?: 2 | 3; headingRef?: Ref<HTMLHeadingElement> }) {
  const id = useId()
  const { Icon, colour, edge } = OUTCOME[result.outcome]
  const Heading = level === 2 ? 'h2' : 'h3'
  const Part = level === 2 ? 'h3' : 'h4'
  return (
    <section aria-labelledby={id} data-outcome={result.outcome} className={`enter flex flex-col gap-6 rounded-2xl border bg-surface p-4 sm:p-6 ${edge}`}>
      <div className="flex items-start gap-3">
        <Icon aria-hidden size={28} weight="fill" className={`mt-0.5 shrink-0 ${colour}`} />
        <div className="flex min-w-0 flex-col gap-1">
          <Heading ref={headingRef} id={id} tabIndex={-1} className="heading-6 focus:outline-none sm:heading-5">
            {result.heading}
          </Heading>
          <p className="body-3 text-ink-muted">{result.summary}</p>
        </div>
      </div>

      <div className="flex flex-col gap-2">
        <Part className="title-4">{checkPage.domainLabel}</Part>
        <MarkedAddress shown={result.shown} />
        <p className="caption-2 text-ink-muted">{result.othersPublish ? checkPage.publishedNote : result.passesOn ? checkPage.passesOnNote : checkPage.domainNote}</p>
        {result.partOfMore && <p className="caption-2 text-ink-muted">{result.others.length > 0 ? checkPage.ofSeveral(result.others.length + 1) : checkPage.partOfMore}</p>}
        {result.unread > 0 && <p className="caption-2 text-ink-muted">{checkPage.unread(result.unread)}</p>}
      </div>

      {result.signs.length > 0 && (
        <div className="flex flex-col gap-2">
          <Part className="title-4">{checkPage.signsTitle}</Part>
          <ul className="flex flex-col gap-2">
            {result.signs.map((sign) => {
              const tone = TONE[sign.tone]
              return (
                <li key={sign.id} data-sign={sign.id} className="flex gap-3 rounded-xl bg-surface-2 p-4">
                  <tone.Icon aria-hidden size={20} weight="fill" className={`mt-0.5 shrink-0 ${tone.colour}`} />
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

      {result.onward && (
        <div className="flex flex-col gap-2">
          <Part className="flex items-center gap-2 title-4">
            <ArrowBendDownRightIcon aria-hidden size={16} weight="bold" />
            {checkPage.onwardTitle}
          </Part>
          <CheckResult result={result.onward} level={3} />
        </div>
      )}

      {result.others.length > 0 && (
        <div className="flex flex-col gap-2">
          <Part className="title-4">{checkPage.othersTitle}</Part>
          <ul className="flex flex-col gap-2">
            {result.others.slice(0, MAX_LISTED).map((other) => {
              const look = OUTCOME[other.outcome]
              return (
                <li key={other.id} data-other={other.outcome} className="flex gap-3 rounded-xl bg-surface-2 p-4">
                  <look.Icon aria-hidden size={20} weight="fill" className={`mt-0.5 shrink-0 ${look.colour}`} />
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
          {result.others.length > MAX_LISTED && <p className="caption-2 text-ink-muted">{checkPage.othersMore(result.others.length - MAX_LISTED)}</p>}
        </div>
      )}

      {level === 2 && (
        <div className="flex flex-col gap-2">
          <Part className="title-4">{checkPage.stepsTitle}</Part>
          <ul className="flex list-disc flex-col gap-2 ps-6 body-3">
            {(result.onward ?? result).steps.map((step) => (
              <li key={step}>{step}</li>
            ))}
          </ul>
          <p className="mt-2 body-6 text-ink-muted">
            {checkPage.clickedTitle}{' '}
            <Link to="/guides/clicked-a-phishing-link" className="text-link">
              {checkPage.clickedLink}
            </Link>
          </p>
        </div>
      )}
    </section>
  )
}
