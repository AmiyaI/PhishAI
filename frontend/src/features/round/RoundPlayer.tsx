import { ArrowUpIcon, MountainsIcon, XIcon } from '@phosphor-icons/react'
import { useMemo, useState } from 'react'
import { Link } from 'react-router'
import { describeError } from '../../api/errorMessage.ts'
import type { Round, Verdict } from '../../api/types.ts'
import { useAnnouncement } from '../../components/announce.ts'
import { ErrorMessage } from '../../components/ErrorMessage.tsx'
import type { FocusClaim } from '../../components/focusHandoff.ts'
import { useFocusHandoff } from '../../components/useFocusHandoff.ts'
import { formatAward, levelsGainedLine } from '../../progression/levels.ts'
import { answerMoments, answeredDifficulty, isHard } from '../../reward/moments.ts'
import { useMomentPlayback } from '../../reward/playback.ts'
import { answerHarmony, answerLift } from '../../reward/sound/cues.ts'
import { SoundOffer } from '../../reward/sound/SoundControls.tsx'
import { useMomentSound } from '../../reward/sound/useMomentSound.ts'
import { CallAudioButton } from '../../scenario/CallAudioButton.tsx'
import { ResultPanel } from '../../scenario/ResultPanel.tsx'
import { ScenarioView } from '../../scenario/ScenarioView.tsx'
import { useCallAudio } from '../../scenario/useCallAudio.ts'
import { VerdictButtons } from '../../scenario/VerdictButtons.tsx'
import { AnswerLight, AnswerMoment, HardLine, HardMissLine } from './AnswerMoment.tsx'
import { revisitLine } from '../../progression/copy.ts'
import { ANSWER_ERRORS, COMPLETE_ERRORS } from './copy.ts'
import { RoundBar } from './RoundBar.tsx'
import { answeredCount } from './roundState.ts'

/**
 * Shown once the hardest tier's items are answered, caught or missed: a catch feels earned and a
 * miss stings less. Never before the answer: how hard an item is would then be something seen
 * before answering, and rounds keep the metadata seen then from telling the answer
 * (docs/progression.md, Rounds). It sits inside the message's heading, so a screen reader hears
 * it as words ("Message 3 of 8, Hard"; after a miss "Message 3 of 8, a hard one", with the
 * outcome's own sentence under it), not a colour.
 */
function HardTag({ missed }: { missed: boolean }) {
  // After a miss the sentence under the outcome says it once, in kind words (HardMissLine); the heading keeps the fact for a screen reader only, with no pill beside "Not quite".
  if (missed) return <span className="sr-only">, a hard one</span>
  return (
    <span className="inline-flex items-center gap-1 rounded-full border border-line px-2 py-0.5 caption-3 text-ink">
      <MountainsIcon aria-hidden size={14} weight="bold" className="text-accent-ink" />
      <span aria-hidden>Hard</span>
      {/* One text with its comma, so the heading is heard as "Message 3 of 8, Hard". */}
      <span className="sr-only">, Hard</span>
    </span>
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
  // The screen starts at the top of the page when it takes focus (the last message's feedback was often scrolled down).
  const { ref: headingRef, said: arrived } = useFocusHandoff<HTMLHeadingElement>(claim, `Message ${String(index + 1)} of ${String(round.items.length)}.`, `${round.id}:${String(index)}`, { toTop: true })

  // Each answer's moment, from this round's results only, with the round's Glint budget spent in order.
  const moments = useMemo(() => answerMoments(round), [round])
  const moment = moments[index] ?? null
  // One earned event per answer: the feedback and the round bar's counter play it once, after the page settles, and skip together.
  const event = moment && scenario ? `answer:${round.id}:${scenario.id}` : null
  const playback = useMomentPlayback(event)
  // Heard (when the learner turned sound on) once, as the moment starts; a run climbs the scale.
  useMomentSound(event, playback, moment?.step ?? 'steady', moment ? answerLift(moment) : 0, moment ? answerHarmony(moment) : undefined)
  // Before an answer, the message is announced when its heading could not take focus.
  useAnnouncement(`${round.id}:${String(index)}:arrival`, arrived)

  if (!item || !scenario) return null
  const result = item.result
  const hard = isHard(answeredDifficulty(item))
  const done = answeredCount(round)
  const gained = result?.levelsGained ? levelsGainedLine(result.levelsGained) : null

  return (
    // data-round-bar: the round bar takes a little more room above the message than the demo's channel row (styles/index.css, the fitted frame).
    <div className="flex flex-col gap-4" data-round-bar="">
      {/* One row above the message, so on a laptop the frame and both answers fit the first screen. */}
      <header className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1">
        <h1 data-focus-handoff ref={headingRef} tabIndex={-1} className="flex items-center gap-3 heading-6 focus:outline-none">
          Message {index + 1} of {round.items.length}
          {hard && <HardTag missed={result?.correct === false} />}
        </h1>
        <Link to="/app" className="btn btn-ghost btn-sm -me-3">
          Save and leave
          <XIcon aria-hidden size={16} weight="bold" />
        </Link>
      </header>
      {/* A direct child of the round's column, so it stays in view under the site header for the whole round. */}
      <RoundBar round={round} index={index} moment={moment} event={event} playback={playback} />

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

      {result && moment ? (
        <AnswerMoment moment={moment} playback={playback}>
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
          award={result.xpAwarded > 0 ? <span className="moment-answer-award caption-1 text-accent-ink tabular-nums">{formatAward(result.xpAwarded)}</span> : undefined}
          lead={moment.hard ? <HardLine line={moment.hard} /> : moment.hardMiss ? <HardMissLine line={moment.hardMiss} /> : undefined}
          backdrop={moment.correct ? <AnswerLight /> : undefined}
          // The outcome, the XP, the hard catch, the run and the count, once, through the round's one announcer.
          announce={{ key: `${round.id}:${String(index)}:result`, said: moment.said }}
        >
          {/* Said only once graded (contract 1.11.0), so the label comes after the answer it could not have helped with. */}
          {result.revisit && <p className="caption-2 text-ink-muted">{revisitLine(result.revisit)}</p>}
          {gained && (
            <p className="flex items-center gap-2 title-4">
              <ArrowUpIcon aria-hidden size={18} weight="bold" className="text-accent-ink" />
              {gained} reached. The round summary has the details.
            </p>
          )}
          {completeError !== null && <ErrorMessage error={describeError(completeError, COMPLETE_ERRORS)} />}
          {/* Sound, offered once ever to this learner on this device: after their first right answer, above Next so it is met before moving on, taking no focus. */}
          <SoundOffer event={event} eligible={moment.correct && playback.fresh} />
        </ResultPanel>
        </AnswerMoment>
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
