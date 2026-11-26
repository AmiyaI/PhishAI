import { HourglassMediumIcon, ShieldCheckIcon, ShieldWarningIcon } from '@phosphor-icons/react'
import type { Verdict } from '../api/types.ts'
import { claimFocus, type FocusClaim } from '../components/focusHandoff.ts'

type Props = {
  /**
   * `claim` is taken as the answer is pressed: the newest action from then on, so an older one
   * still on its way (a recording) no longer takes focus. Pass it to the feedback (ResultPanel
   * `focusClaim`), which takes focus only while it is still the newest (focusHandoff.ts).
   */
  onAnswer: (verdict: Verdict, claim: FocusClaim) => void
  /** The verdict being graded, or null when waiting for an answer. */
  pending: Verdict | null
}

const OPTIONS = [
  { verdict: 'phishing', label: 'Phishing', Icon: ShieldWarningIcon },
  { verdict: 'legitimate', label: 'Legitimate', Icon: ShieldCheckIcon },
] as const

export function VerdictButtons({ onAnswer, pending }: Props) {
  return (
    <div role="group" aria-label="Your answer" className="verdict-bar grid grid-cols-2 gap-3">
      {OPTIONS.map(({ verdict, label, Icon }) => (
        <button
          key={verdict}
          type="button"
          className="btn btn-secondary btn-lg"
          // aria-disabled, not disabled: the pressed button keeps focus while the server grades, and a second press does nothing.
          aria-disabled={pending !== null}
          aria-busy={pending === verdict}
          onClick={() => {
            if (pending === null) onAnswer(verdict, claimFocus())
          }}
        >
          {/* The server grades the answer: until it does, the chosen button waits visibly (and is busy), and no result is guessed. */}
          {pending === verdict ? <HourglassMediumIcon aria-hidden size={20} weight="bold" /> : <Icon aria-hidden size={20} weight="bold" />}
          {label}
        </button>
      ))}
    </div>
  )
}
