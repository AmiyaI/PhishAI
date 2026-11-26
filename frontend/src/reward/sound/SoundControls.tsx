import { SpeakerHighIcon, SpeakerSlashIcon } from '@phosphor-icons/react'
import { useEffect, useEffectEvent, useId, useRef, useState } from 'react'
import { SOUND_UNAVAILABLE, unsavedLine, useFeedback } from './soundStore.ts'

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
      // The speaker is sound's own control: it warns of sound's setting alone.
      title={feedback.unsaved.sound ? (unsavedLine({ sound: true, vibration: false }) ?? undefined) : feedback.unavailable ? SOUND_UNAVAILABLE : undefined}
      // hit-target: the press area is at least 44 px square on a phone, while the button keeps the bar's height.
      className={`icon-button hit-target ${className}`}
      onClick={() => {
        setSound(!sound)
      }}
    >
      {sound ? <SpeakerHighIcon aria-hidden size={18} weight="bold" /> : <SpeakerSlashIcon aria-hidden size={18} weight="bold" className="text-ink-muted" />}
    </button>
  )
}

/** How long the offer has to stay in view to count as seen (ms): read, not glimpsed in passing. */
export const OFFER_DWELL_MS = 600
/** In view means half of it on screen, or, for a card taller than the window, half the window taken by it. */
const SEEN_SHARE = 0.5
/** Reported in small steps, so a card in a short window still reports when it fills half of it. */
const SEEN_STEPS = Array.from({ length: 21 }, (_, step) => step / 20)

function inView(entry: IntersectionObserverEntry): boolean {
  if (!entry.isIntersecting) return false
  if (entry.intersectionRatio >= SEEN_SHARE) return true
  const window_ = entry.rootBounds?.height ?? window.innerHeight
  return window_ > 0 && entry.intersectionRect.height >= window_ * SEEN_SHARE
}

/** The same, measured from the card's box against the window: checked as the page scrolls or resizes, between the observer's reports. */
function inViewNow(element: Element): boolean {
  const box = element.getBoundingClientRect()
  const window_ = window.innerHeight
  const visible = Math.min(box.bottom, window_) - Math.max(box.top, 0)
  return visible > 0 && (visible >= box.height * SEEN_SHARE || visible >= window_ * SEEN_SHARE)
}

const SETTINGS_WHERE = 'Sound and motion at the foot of the page has every setting.'

/**
 * The line that replaces the offer once the learner answered it: what is on now, followed live,
 * so a setting switched on the same screen afterwards (the speaker, the footer, another tab) never
 * leaves it saying something that no longer holds; and, naming it alone, any setting this browser
 * could not save (unsavedLine), which the provider says only of a setting that is off.
 */
function offerOutcome(now: { sound: boolean; vibration: boolean }, unsaved: { sound: boolean; vibration: boolean }, both: boolean): string {
  const failed = unsavedLine({ sound: unsaved.sound, vibration: both && unsaved.vibration })
  if (now.sound && (!both || now.vibration)) return `${both ? 'Sound and vibration are' : 'Sound is'} on. The speaker in the round bar turns sound off, and ${SETTINGS_WHERE}`
  if (now.sound) return `Sound is on. ${failed ?? 'Vibration is off.'} The speaker in the round bar turns sound off, and ${SETTINGS_WHERE}`
  if (both && now.vibration) return `Vibration is on. ${failed ?? 'Sound is off.'} ${SETTINGS_WHERE}`
  return failed ?? `${both ? 'Sound and vibration stay' : 'Sound stays'} off. The speaker in the round bar turns sound on whenever you like.`
}

/**
 * Sound, offered once: after the learner's first right answer here, between its feedback and
 * "Next message", so it is met before moving on (in reading, focus and screen reader order), as a
 * quiet card in the page (never a dialog, and it takes no focus). It counts as made only once it
 * was presented: answered; focus entered it (a keyboard or screen reader user reached its
 * buttons); or it stayed in view (half of it, or half the window) for OFFER_DWELL_MS while the
 * page was shown (the dwell stops while the tab is hidden, and starts again). Where the
 * browser cannot say what is in view (no IntersectionObserver), the learner's next press or key
 * after it appeared counts, never its being drawn. A learner who moved on without it presented is
 * offered it with their next right answer. Either answer, or none once seen, and it is never
 * offered again. Everything a sound says is on screen in words already, so turning it down
 * loses nothing.
 */
export function SoundOffer({ event, eligible }: { event: string | null; eligible: boolean }) {
  const feedback = useFeedback()
  const offered = feedback !== null && event !== null && feedback.offerFor === event
  /** The learner's answer. What it left on is read live (offerOutcome), never kept from the press. */
  const [choice, setChoice] = useState<'on' | 'no' | null>(null)
  const card = useRef<HTMLDivElement>(null)
  const done = useRef<HTMLParagraphElement>(null)
  const label = useId()
  const asking = offered && choice === null && !feedback.sound
  const claim = useEffectEvent((value: string) => {
    // A learner who already turned sound on is not asked.
    if (!feedback?.sound) feedback?.claimOffer(value)
  })
  const seen = useEffectEvent((value: string) => {
    feedback?.offerSeen(value)
  })
  const release = useEffectEvent((value: string) => {
    feedback?.releaseOffer(value)
  })

  useEffect(() => {
    if (!eligible || event === null) return
    claim(event)
    return () => {
      release(event)
    }
  }, [eligible, event])

  // Made once it was presented (answering it the provider counts itself).
  useEffect(() => {
    const element = card.current
    if (!asking || !element) return
    const presented = () => {
      seen(event)
    }
    element.addEventListener('focusin', presented)
    let stop: () => void
    if (typeof IntersectionObserver === 'undefined') {
      // Nothing says what is in view: the learner's next press or key after it appeared counts.
      window.addEventListener('pointerdown', presented, { capture: true })
      window.addEventListener('keydown', presented, { capture: true })
      stop = () => {
        window.removeEventListener('pointerdown', presented, { capture: true })
        window.removeEventListener('keydown', presented, { capture: true })
      }
    } else {
      let dwell: ReturnType<typeof setTimeout> | undefined
      let intersecting = false
      let shown = false
      // The dwell runs only while the card is in view and the page is shown; anything else stops it, to start again from zero.
      const keep = () => {
        if (shown && document.visibilityState !== 'hidden') {
          dwell ??= setTimeout(presented, OFFER_DWELL_MS)
        } else {
          clearTimeout(dwell)
          dwell = undefined
        }
      }
      const observer = new IntersectionObserver(
        (entries) => {
          const entry = entries.at(-1)
          if (!entry) return
          intersecting = entry.isIntersecting
          shown = inView(entry)
          keep()
        },
        { threshold: SEEN_STEPS },
      )
      observer.observe(element)
      // Between the observer's steps (a tall card in a short window), the page measures the card itself while any of it is on screen.
      const moved = () => {
        if (!intersecting) return
        shown = inViewNow(element)
        keep()
      }
      window.addEventListener('scroll', moved, { passive: true })
      window.addEventListener('resize', moved, { passive: true })
      document.addEventListener('visibilitychange', keep)
      stop = () => {
        clearTimeout(dwell)
        observer.disconnect()
        window.removeEventListener('scroll', moved)
        window.removeEventListener('resize', moved)
        document.removeEventListener('visibilitychange', keep)
      }
    }
    return () => {
      element.removeEventListener('focusin', presented)
      stop()
    }
  }, [asking, event])

  // The pressed button is gone: focus goes to the line that took its place, so it is not lost.
  useEffect(() => {
    if (choice !== null) done.current?.focus()
  }, [choice])

  if (!feedback || !offered || (feedback.sound && choice === null)) return null
  const both = feedback.canVibrate
  if (choice !== null) {
    return (
      <p ref={done} tabIndex={-1} className="flex items-center gap-2 rounded-2xl border border-line px-4 py-3 body-5 focus:outline-none">
        {feedback.sound ? <SpeakerHighIcon aria-hidden size={18} weight="bold" className="shrink-0 text-accent-ink" /> : <SpeakerSlashIcon aria-hidden size={18} weight="bold" className="shrink-0 text-ink-muted" />}
        {offerOutcome({ sound: feedback.sound, vibration: feedback.vibration }, feedback.unsaved, both)}
      </p>
    )
  }
  return (
    <div ref={card} role="group" aria-labelledby={label} data-sound-offer="" className="flex flex-col gap-3 rounded-2xl border border-line bg-surface p-4 sm:flex-row sm:items-center sm:justify-between sm:gap-6 sm:px-6">
      <p id={label} className="flex items-start gap-3 body-5">
        <SpeakerHighIcon aria-hidden size={20} weight="bold" className="mt-0.5 shrink-0 text-accent-ink" />
        <span>{both ? 'Sound and vibration can mark right answers and milestones. Both are off now.' : 'Sound can mark right answers and milestones. It is off now.'}</span>
      </p>
      <div className="flex shrink-0 flex-wrap gap-2">
        <button
          type="button"
          className="btn btn-secondary btn-sm"
          onClick={() => {
            // One confirmation for both settings, not two that replace each other. The line that
            // replaces the card says it in words, so the region stays quiet here (said once, not
            // twice). Each is saved on its own, and the line says what is actually on.
            // Vibration first: a vibration that cannot be saved cancels what is on its way, which
            // must not be the tick that confirms sound.
            if (both) feedback.setVibration(true, { said: '' })
            feedback.setSound(true, { said: '' })
            setChoice('on')
          }}
        >
          {both ? 'Turn them on' : 'Turn on sound'}
        </button>
        <button
          type="button"
          className="btn btn-ghost btn-sm"
          onClick={() => {
            feedback.offerSeen(event)
            setChoice('no')
          }}
        >
          No thanks
        </button>
      </div>
    </div>
  )
}
