import { SpeakerHighIcon, SpeakerSlashIcon } from '@phosphor-icons/react'
import { useEffect, useId, useRef, useState } from 'react'
import { useFeedback } from './soundStore.ts'

/**
 * The speaker in the round bar: one press turns the round's sounds on or off, always in view
 * while the learner plays. A switch, so its state is heard with its name ("Sound, on"), and the
 * provider's region confirms the change ("Sound on.").
 */
export function SoundToggle({ className = '' }: { className?: string }) {
  const feedback = useFeedback()
  if (!feedback) return null
  const { sound, setSound } = feedback
  return (
    <button
      type="button"
      role="switch"
      aria-checked={sound}
      aria-label="Sound"
      title={sound ? 'Sound is on' : 'Sound is off'}
      className={`icon-button ${className}`}
      onClick={() => {
        setSound(!sound)
      }}
    >
      {sound ? <SpeakerHighIcon aria-hidden size={18} weight="bold" /> : <SpeakerSlashIcon aria-hidden size={18} weight="bold" className="text-ink-muted" />}
    </button>
  )
}

/**
 * Sound, offered once: after the learner's first right answer on this device, below its
 * feedback, as a quiet card in the page (never a dialog, and it takes no focus). Either answer,
 * or none (moving on), and it is never offered again. Everything a sound says is on screen in
 * words already, so turning it down loses nothing.
 */
export function SoundOffer({ event, eligible }: { event: string | null; eligible: boolean }) {
  const feedback = useFeedback()
  const claimOffer = feedback?.claimOffer
  const offered = feedback !== null && event !== null && feedback.offerFor === event
  const [choice, setChoice] = useState<'on' | 'no' | null>(null)
  const done = useRef<HTMLParagraphElement>(null)
  const label = useId()

  useEffect(() => {
    if (eligible && event !== null) claimOffer?.(event)
  }, [eligible, event, claimOffer])

  // The pressed button is gone: focus goes to the line that took its place, so it is not lost.
  useEffect(() => {
    if (choice !== null) done.current?.focus()
  }, [choice])

  // Claimed either way, but a learner who already turned sound on is not asked.
  if (!feedback || !offered || (feedback.sound && choice === null)) return null
  const both = feedback.canVibrate
  if (choice !== null) {
    return (
      <p ref={done} tabIndex={-1} className="flex items-center gap-2 rounded-2xl border border-line px-4 py-3 body-5 focus:outline-none">
        {choice === 'on' ? <SpeakerHighIcon aria-hidden size={18} weight="bold" className="shrink-0 text-accent-ink" /> : <SpeakerSlashIcon aria-hidden size={18} weight="bold" className="shrink-0 text-ink-muted" />}
        {choice === 'on'
          ? `${both ? 'Sound and vibration are' : 'Sound is'} on. The speaker in the round bar turns sound off, and Sound and motion at the foot of the page has every setting.`
          : `${both ? 'Sound and vibration stay' : 'Sound stays'} off. The speaker in the round bar turns sound on whenever you like.`}
      </p>
    )
  }
  return (
    <div role="group" aria-labelledby={label} className="flex flex-col gap-3 rounded-2xl border border-line bg-surface p-4 sm:flex-row sm:items-center sm:justify-between sm:gap-6 sm:px-6">
      <p id={label} className="flex items-start gap-3 body-5">
        <SpeakerHighIcon aria-hidden size={20} weight="bold" className="mt-0.5 shrink-0 text-accent-ink" />
        <span>{both ? 'Sound and vibration can mark right answers and milestones. Both are off now.' : 'Sound can mark right answers and milestones. It is off now.'}</span>
      </p>
      <div className="flex shrink-0 flex-wrap gap-2">
        <button
          type="button"
          className="btn btn-secondary btn-sm"
          onClick={() => {
            // One confirmation for both settings, not two that replace each other.
            feedback.setSound(true, both ? { said: 'Sound and vibration on.' } : {})
            if (both) feedback.setVibration(true, { said: '' })
            setChoice('on')
          }}
        >
          {both ? 'Turn them on' : 'Turn on sound'}
        </button>
        <button
          type="button"
          className="btn btn-ghost btn-sm"
          onClick={() => {
            setChoice('no')
          }}
        >
          No thanks
        </button>
      </div>
    </div>
  )
}
