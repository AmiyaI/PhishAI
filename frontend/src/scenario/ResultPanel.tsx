import { ArrowRightIcon, CheckCircleIcon, XCircleIcon } from '@phosphor-icons/react'
import { useId, useLayoutEffect, useRef, useState, type ReactNode } from 'react'
import type { GradedAnswer, ScenarioType, Verdict } from '../api/types.ts'
import { handOffFocus, type FocusClaim } from '../components/focusHandoff.ts'
import { FlagList } from './FlagList.tsx'
import { CHANNEL_NOTES } from './labels.ts'

type Props = {
  result: GradedAnswer
  /** The scenario's channel, for the lesson that holds for every scenario in it (labels.ts). */
  channel: ScenarioType
  /** The answer just sent. When it differs from the recorded `result.verdict`, an earlier answer was kept. */
  submitted?: Verdict | undefined
  nextLabel: string
  onNext: () => void
  /** What the answer earned, shown quietly beside the outcome (a round item, a review). */
  award?: ReactNode
  /** More to say after the explanation, such as a level reached. */
  children?: ReactNode
  /** The next step is on its way (closing the round): the button shows it and takes no second press. */
  nextPending?: boolean
  /** 3 under a section's heading (the demo); 2 on the app's pages, where the page's title is the one h1. */
  headingLevel?: 2 | 3
  /**
   * Taken when the answer was pressed (VerdictButtons): the outcome takes focus only while that
   * answer is still the newest action and the learner made no focus change since. An outcome
   * shown with no press of its answer here (one kept from another device, one shown again on
   * coming back) carries the claim of what led to it being shown instead (focusHandoff.ts).
   * Required, so no caller can drop the answer's claim.
   */
  focusClaim: FocusClaim
}

const VERDICT_WORDS: Record<Verdict, string> = { phishing: 'phishing', legitimate: 'legitimate' }

export function ResultPanel({ result, channel, submitted, nextLabel, onNext, award, children, nextPending = false, headingLevel = 3, focusClaim }: Props) {
  const Outcome = headingLevel === 2 ? 'h2' : 'h3'
  const Flags = headingLevel === 2 ? 'h3' : 'h4'
  const note = CHANNEL_NOTES[channel]
  const earlierAnswerKept = submitted !== undefined && submitted !== result.verdict

  const headingRef = useRef<HTMLHeadingElement>(null)
  const flagsId = useId()

  // Move focus to the outcome so keyboard and screen reader users hear it first: the answer that
  // was pressed is gone. A learner who moved focus while it was graded keeps it there
  // (focusHandoff.ts), and hears the outcome from the polite status below instead.
  const outcome = `${result.correct ? 'Correct' : 'Not quite'}. ${result.answer === 'phishing' ? 'This was phishing.' : 'This one was legitimate.'}`
  const [announced, setAnnounced] = useState('')
  useLayoutEffect(() => {
    const heading = headingRef.current
    // Already on the outcome (a refreshed result for the same answer): nothing to move or to say again.
    setAnnounced(document.activeElement === heading || handOffFocus(heading, focusClaim) ? '' : outcome)
  }, [result, outcome, focusClaim])

  return (
    <section aria-labelledby={`${flagsId}-heading`} className="enter flex flex-col gap-6 rounded-2xl bg-surface-2 p-4 sm:p-6">
      <p className="sr-only" role="status" aria-live="polite">
        {announced}
      </p>
      <div className="flex items-start gap-3">
        {result.correct ? (
          <CheckCircleIcon aria-hidden size={28} weight="fill" className="shrink-0 text-success" />
        ) : (
          <XCircleIcon aria-hidden size={28} weight="fill" className="shrink-0 text-danger" />
        )}
        <div className="flex min-w-0 flex-1 flex-col gap-1">
          <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1">
            <Outcome id={`${flagsId}-heading`} ref={headingRef} tabIndex={-1} className="heading-5 focus:outline-none">
              {result.correct ? 'Correct' : 'Not quite'}
            </Outcome>
            {award}
          </div>
          <p className="body-3 text-ink-muted">
            You answered {VERDICT_WORDS[result.verdict]}.{' '}
            {result.answer === 'phishing' ? 'This was phishing.' : 'This one was legitimate.'}
          </p>
        </div>
      </div>

      {earlierAnswerKept && (
        <p className="rounded-xl border border-line px-4 py-3 body-5">
          You already answered this scenario. Only your first answer counts, so that is the one shown and recorded.
        </p>
      )}

      {result.redFlags.length > 0 ? (
        <div className="flex flex-col gap-3">
          <Flags id={flagsId} className="title-3">
            Red flags
          </Flags>
          <FlagList flags={result.redFlags} labelledBy={flagsId} />
        </div>
      ) : (
        <p className="body-5">No red flags. Nothing here asks for more than it should.</p>
      )}

      <p className="body-3">{result.explanation}</p>
      {note !== undefined && <p className="rounded-xl border border-line px-4 py-3 body-5">{note}</p>}
      {children}

      <div>
        <button type="button" className="btn btn-primary" onClick={() => {
            // A press is the newest action (focusHandoff.ts records every control's click), so an older request no longer takes focus.
            if (!nextPending) onNext()
          }}
          aria-disabled={nextPending}
          aria-busy={nextPending}
        >
          {nextLabel}
          <ArrowRightIcon aria-hidden size={18} weight="bold" />
        </button>
      </div>
    </section>
  )
}
