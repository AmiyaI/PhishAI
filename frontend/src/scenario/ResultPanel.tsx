import { ArrowRightIcon, CheckCircleIcon, EyeIcon } from '@phosphor-icons/react'
import { useId, useLayoutEffect, useRef, useState, type ReactNode } from 'react'
import type { GradedAnswer, ScenarioType, Verdict } from '../api/types.ts'
import { useAnnouncer } from '../components/announce.ts'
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
  /** A line that leads the feedback, under the outcome (a hard one caught, in a round). */
  lead?: ReactNode
  /** Decoration painted behind the outcome inside the panel (a round answer's earned light). Hidden from assistive technology by its owner. */
  backdrop?: ReactNode
  /**
   * On a page with one announcer (Announcer.tsx), what to say after the outcome, once per `key`:
   * the outcome itself is said with it only when its heading could not take focus. Without an
   * announcer the panel keeps its own polite region for the outcome.
   */
  announce?: { key: string; said: string }
}

const VERDICT_WORDS: Record<Verdict, string> = { phishing: 'phishing', legitimate: 'legitimate' }

/** The line under the outcome. A miss says what the message was and points at what to look at, never what the learner did wrong. */
function outcomeLine(result: GradedAnswer, earlierAnswerKept: boolean): string {
  const answered = `You answered ${VERDICT_WORDS[result.verdict]}.`
  if (result.correct) return `${answered} ${result.answer === 'phishing' ? 'This was phishing.' : 'This one was legitimate.'}`
  const line =
    result.answer === 'phishing'
      ? 'This one was phishing. Its warning signs are marked in the message.'
      : 'This one was legitimate. Checking was sensible. Here is what made it safe.'
  // The answer recorded is not the one just pressed: say which one is shown.
  return earlierAnswerKept ? `${answered} ${line}` : line
}

export function ResultPanel({ result, channel, submitted, nextLabel, onNext, award, children, nextPending = false, headingLevel = 3, focusClaim, lead, backdrop, announce }: Props) {
  const Outcome = headingLevel === 2 ? 'h2' : 'h3'
  const Flags = headingLevel === 2 ? 'h3' : 'h4'
  const note = CHANNEL_NOTES[channel]
  const earlierAnswerKept = submitted !== undefined && submitted !== result.verdict

  const headingRef = useRef<HTMLHeadingElement>(null)
  const flagsId = useId()

  // Move focus to the outcome so keyboard and screen reader users hear it first: the answer that
  // was pressed is gone. A learner who moved focus while it was graded keeps it there
  // (focusHandoff.ts), and hears the outcome from the polite status below instead.
  const outcome = result.correct
    ? `Correct. ${result.answer === 'phishing' ? 'This was phishing.' : 'This one was legitimate.'}`
    : `Not quite. ${result.answer === 'phishing' ? 'This one was phishing.' : 'This one was legitimate.'}`
  const announcer = useAnnouncer()
  const [announced, setAnnounced] = useState('')
  const key = announce?.key
  const said = announce?.said ?? ''
  useLayoutEffect(() => {
    const heading = headingRef.current
    // Already on the outcome (a refreshed result for the same answer): nothing to move or to say again.
    const heard = document.activeElement === heading || handOffFocus(heading, focusClaim)
    if (announcer && key !== undefined) announcer(key, heard ? said : [outcome, said].filter(Boolean).join(' '))
    else setAnnounced(heard ? '' : outcome)
  }, [result, outcome, focusClaim, announcer, key, said])

  return (
    <section aria-labelledby={`${flagsId}-heading`} className="enter relative isolate flex flex-col gap-6 overflow-hidden rounded-2xl bg-surface-2 p-4 sm:p-6">
      {backdrop}
      {(!announcer || key === undefined) && (
        <p className="sr-only" role="status" aria-live="polite">
          {announced}
        </p>
      )}
      <div className="flex items-start gap-3">
        {/* A miss is not an error: no red, no cross. The eye says "look here", and the words say the rest. */}
        {result.correct ? (
          <CheckCircleIcon aria-hidden data-part="outcome-icon" size={28} weight="fill" className="shrink-0 text-success" />
        ) : (
          <EyeIcon aria-hidden data-part="outcome-icon" size={28} weight="duotone" className="shrink-0 text-ink-muted" />
        )}
        <div className="flex min-w-0 flex-1 flex-col gap-1">
          <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1">
            <Outcome id={`${flagsId}-heading`} ref={headingRef} tabIndex={-1} className="heading-5 focus:outline-none">
              {result.correct ? 'Correct' : 'Not quite'}
            </Outcome>
            {award}
          </div>
          {/* Over a moment's light, running text takes the full ink colour (design rules B4). */}
          <p className={`body-3 ${backdrop ? 'text-ink' : 'text-ink-muted'}`}>{outcomeLine(result, earlierAnswerKept)}</p>
          {lead}
        </div>
      </div>

      {earlierAnswerKept && (
        <p className="rounded-xl border border-line px-4 py-3 body-5">
          You already answered this scenario. Only your first answer counts, so that is the one shown and recorded.
        </p>
      )}

      {/* After a miss the explanation leads: what a colleague would point at first. */}
      {!result.correct && <p className="body-3">{result.explanation}</p>}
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

      {result.correct && <p className="body-3">{result.explanation}</p>}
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
