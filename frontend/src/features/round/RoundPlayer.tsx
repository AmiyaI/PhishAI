import { ArrowUpIcon, XIcon } from '@phosphor-icons/react'
import { useState } from 'react'
import { Link } from 'react-router'
import { describeError } from '../../api/errorMessage.ts'
import type { Round, Verdict } from '../../api/types.ts'
import { ErrorMessage } from '../../components/ErrorMessage.tsx'
import type { FocusClaim } from '../../components/focusHandoff.ts'
import { useFocusHandoff } from '../../components/useFocusHandoff.ts'
import { formatAward, formatXp, levelsGainedLine } from '../../progression/levels.ts'
import { CallAudioButton } from '../../scenario/CallAudioButton.tsx'
import { ResultPanel } from '../../scenario/ResultPanel.tsx'
import { ScenarioView } from '../../scenario/ScenarioView.tsx'
import { useCallAudio } from '../../scenario/useCallAudio.ts'
import { VerdictButtons } from '../../scenario/VerdictButtons.tsx'
import { ANSWER_ERRORS, COMPLETE_ERRORS } from './copy.ts'
import { answeredCount, answersXp } from './roundState.ts'

/** One segment per item: answered, the one on screen, and the rest. The heading carries the position in words. */
function RoundTrack({ round, index }: { round: Round; index: number }) {
  return (
    <div aria-hidden className="flex gap-1">
      {round.items.map((item, at) => (
        <span
          key={item.scenario.id}
          className={`h-1.5 flex-1 rounded-full transition-colors duration-300 ease-base ${
            item.result ? 'bg-accent' : at === index ? 'bg-ink-muted' : 'bg-surface-3'
          }`}
        />
      ))}
    </div>
  )
}

type Props = {
  round: Round
  index: number
  last: boolean
  /** The verdict being graded for this item, or null. */
  pending: Verdict | null
  /** The verdict this learner sent for this item, if any (to tell an answer kept from another device). */
  submitted: Verdict | undefined
  answerError: unknown
  /** The claim of what led to this message being shown (Start, Next message, an arrival here), retained by the page across the wait for it. */
  claim: FocusClaim
  /** With the answer's own claim, taken when it was pressed. */
  onAnswer: (verdict: Verdict, claim: FocusClaim) => void
  onNext: () => void
  completing: boolean
  completeError: unknown
}

/** One item of a round: the message in its frame, the two answers, then the server's feedback. */
export function RoundPlayer({ round, index, last, pending, submitted, answerError, claim, onAnswer, onNext, completing, completeError }: Props) {
  const item = round.items[index]
  const scenario = item?.scenario
  const audio = useCallAudio(scenario, (id, session) => session.api.createPoolItemAudio(id))
  /** When this item's answer was pressed, for its feedback's focus (ResultPanel). */
  const [answered, setAnswered] = useState<{ itemId: string; claim: FocusClaim } | null>(null)

  // On entering the round and on every move to another message, focus goes to its heading: the
  // control that led here (Start, Next message) is gone, and the heading is what a screen reader
  // reads out. A round that arrives late finds the learner where they were: if they moved focus
  // or pressed anything else meanwhile, it stays there and the message is announced instead
  // (focusHandoff.ts). The same heading is not focused again for its own feedback.
  const { ref: headingRef, said: arrived } = useFocusHandoff<HTMLHeadingElement>(claim, `Message ${String(index + 1)} of ${String(round.items.length)}.`, `${round.id}:${String(index)}`)

  if (!item || !scenario) return null
  const result = item.result
  const done = answeredCount(round)
  const earned = answersXp(round)
  const gained = result?.levelsGained ? levelsGainedLine(result.levelsGained) : null

  return (
    <div className="flex flex-col gap-4">
      {/* One row above the message, so on a laptop the frame and both answers fit the first screen. */}
      <header className="flex flex-col gap-3">
        <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1">
          <h1 data-focus-handoff ref={headingRef} tabIndex={-1} className="heading-6 focus:outline-none">
            Message {index + 1} of {round.items.length}
          </h1>
          <div className="flex items-center gap-1">
            <p className="caption-1 text-ink-muted tabular-nums">
              {formatXp(earned)} <span className="sr-only">earned in this round so far</span>
              <span aria-hidden>this round</span>
            </p>
            <Link to="/app" className="btn btn-ghost btn-sm -me-3">
              Save and leave
              <XIcon aria-hidden size={16} weight="bold" />
            </Link>
          </div>
        </div>
        <RoundTrack round={round} index={index} />
      </header>

      <div key={scenario.id} className="enter">
        <ScenarioView
          headingLevel={2}
          scenario={scenario}
          evidence={result ? result.redFlags.map((flag) => flag.evidence) : []}
          audioUrl={audio.url}
          onAudioError={audio.failed}
          audioRef={audio.playerRef}
          fit={!result}
        />
      </div>
      <CallAudioButton audio={audio} />

      {/* Results and XP for screen readers, once per answer; the focus moves to the outcome too. Before an answer, the message when its heading could not take focus. */}
      <p className="sr-only" role="status" aria-live="polite">
        {result ? `${result.xpAwarded > 0 ? `${formatAward(result.xpAwarded)}.` : 'No XP for this one.'} ${String(done)} of ${String(round.items.length)} answered.${gained ? ` ${gained} reached.` : ''}` : arrived}
      </p>

      {result ? (
        <ResultPanel
          headingLevel={2}
          result={result}
          channel={scenario.type}
          submitted={submitted}
          nextLabel={last || done === round.items.length ? 'See your results' : 'Next message'}
          nextPending={completing}
          onNext={onNext}
          // An answer shown with no press here (kept from another device) follows what led to the message.
          focusClaim={answered?.itemId === scenario.id ? answered.claim : claim}
          award={result.xpAwarded > 0 ? <span className="caption-1 text-accent-ink tabular-nums">{formatAward(result.xpAwarded)}</span> : undefined}
        >
          {/* Said only once graded (contract 1.8.0), so the label never helps answer. */}
          {result.revisit && (
            <p className="caption-2 text-ink-muted">
              A revisit: you met this story {result.revisit.daysSinceSeen} days ago, about another company. It counts like a new message.
            </p>
          )}
          {gained && (
            <p className="flex items-center gap-2 title-4">
              <ArrowUpIcon aria-hidden size={18} weight="bold" className="text-accent-ink" />
              {gained} reached. The round summary has the details.
            </p>
          )}
          {completeError !== null && <ErrorMessage error={describeError(completeError, COMPLETE_ERRORS)} />}
        </ResultPanel>
      ) : (
        <>
          {answerError !== null && <ErrorMessage error={describeError(answerError, ANSWER_ERRORS)} />}
          <VerdictButtons
            pending={pending}
            onAnswer={(verdict, pressed) => {
              setAnswered({ itemId: scenario.id, claim: pressed })
              onAnswer(verdict, pressed)
            }}
          />
        </>
      )}
    </div>
  )
}
