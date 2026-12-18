import { SpeakerHighIcon, SpeakerSlashIcon } from '@phosphor-icons/react'
import { SOUND_UNAVAILABLE, unsavedLine, useFeedback } from './soundStore.ts'

/**
 * The signed in header's sound control: one press mutes or unmutes the reward sounds, on every
 * page (it is the master: with it off nothing sounds, the focus sound and the timer's chime
 * included), and the provider's region confirms the change ("Sound on.").
 *
 * In the bar it is an icon button of the same size and width in both states, with a press area of
 * at least 44 px, whose name says the state and the press ("Sound on, turn off"). Under 360 px the
 * bar has no room and the menu carries it instead, as the footer's Sound setting does: a switch
 * named "Sound" with its state in words beside it. Both are in the page; `focus.css` shows exactly
 * one of them (`.focus-header-sound-bar` under 22.5rem is hidden, `.focus-header-sound-menu` from 22.5rem is
 * hidden, so no width has both or neither), and a test holds the two conditions to be complements.
 */
export function HeaderSound({ place = 'bar' }: { place?: 'bar' | 'menu' }) {
  const feedback = useFeedback()
  if (!feedback) return null
  const { sound, setSound } = feedback
  // Sound's own control: it warns of sound's setting alone.
  const title = feedback.unsaved.sound ? (unsavedLine({ sound: true, vibration: false }) ?? undefined) : feedback.unavailable ? SOUND_UNAVAILABLE : undefined
  const size = place === 'bar' ? 18 : 20
  const icon = sound ? <SpeakerHighIcon aria-hidden size={size} weight="bold" /> : <SpeakerSlashIcon aria-hidden size={size} weight="bold" className={place === 'bar' ? 'text-ink-muted' : undefined} />
  const press = () => {
    setSound(!sound)
  }
  if (place === 'menu') {
    return (
      <button type="button" role="switch" aria-checked={sound} title={title} data-header-sound="menu" className="btn btn-secondary btn-lg focus-header-sound-menu" onClick={press}>
        {icon}
        Sound
        <span aria-hidden className="rounded-full bg-surface-3 px-2 caption-3 text-ink">
          {sound ? 'On' : 'Off'}
        </span>
      </button>
    )
  }
  return (
    // hit-target: the press area is at least 44 px square, without changing the bar's size.
    <button type="button" aria-label={sound ? 'Sound on, turn off' : 'Sound off, turn on'} title={title} data-header-sound="bar" className="icon-button hit-target focus-header-sound-bar" onClick={press}>
      {icon}
    </button>
  )
}
