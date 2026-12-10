import { SpeakerHighIcon, SpeakerSlashIcon } from '@phosphor-icons/react'
import { SOUND_UNAVAILABLE, unsavedLine, useFeedback } from './soundStore.ts'

/**
 * The signed in header's sound control: one press mutes or unmutes the reward sounds, on every
 * page (it is the master: with it off nothing sounds, the focus sound and the timer's chime
 * included). The name says the state and the press ("Sound on, turn off"), so there is no second
 * state to announce, and the provider's region confirms the change ("Sound on.").
 *
 * In the bar it is an icon of the same size and width in both states, with a press area of at
 * least 44 px. Under 360 px the bar has no room and the menu carries it instead (`place`), where
 * it is a button with its state in words. Both are in the page and the stylesheet's width hides
 * one of them, so a screen reader meets exactly one.
 */
export function HeaderSound({ place = 'bar' }: { place?: 'bar' | 'menu' }) {
  const feedback = useFeedback()
  if (!feedback) return null
  const { sound, setSound } = feedback
  const name = sound ? 'Sound on, turn off' : 'Sound off, turn on'
  // Sound's own control: it warns of sound's setting alone.
  const title = feedback.unsaved.sound ? (unsavedLine({ sound: true, vibration: false }) ?? undefined) : feedback.unavailable ? SOUND_UNAVAILABLE : undefined
  const size = place === 'bar' ? 18 : 20
  const icon = sound ? <SpeakerHighIcon aria-hidden size={size} weight="bold" /> : <SpeakerSlashIcon aria-hidden size={size} weight="bold" className={place === 'bar' ? 'text-ink-muted' : undefined} />
  const press = () => {
    setSound(!sound)
  }
  if (place === 'menu') {
    return (
      <button type="button" aria-label={name} title={title} data-header-sound="menu" className="btn btn-secondary btn-lg min-[22.4375rem]:hidden" onClick={press}>
        {icon}
        {sound ? 'Sound on' : 'Sound off'}
      </button>
    )
  }
  return (
    // hit-target: the press area is at least 44 px square, without changing the bar's size.
    <button type="button" aria-label={name} title={title} data-header-sound="bar" className="icon-button hit-target max-[22.4375rem]:hidden" onClick={press}>
      {icon}
    </button>
  )
}
