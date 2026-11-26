import { SpeakerHighIcon, SpeakerSlashIcon, VibrateIcon } from '@phosphor-icons/react'
import { useId, type ReactNode } from 'react'
import { MotionToggle } from '../../motion/MotionToggle.tsx'
import { SOUND_UNAVAILABLE, unsavedLine, useFeedback } from './soundStore.ts'

/** Where vibration works, in the settings' words (caniuse, October 2026; vibration.ts). */
export const VIBRATION_SUPPORT = 'Vibration works on Android phones, in Chrome, Edge and Samsung Internet. iPhones and Firefox do not support it.'

/** A setting in the footer's group: its name, and its state in words beside it. */
function Setting({ name, on, icon, onToggle, className }: { name: string; on: boolean; icon: ReactNode; onToggle: () => void; className: string }) {
  return (
    <button type="button" role="switch" aria-checked={on} className={`${className} inline-flex items-center gap-2`} onClick={onToggle}>
      {icon}
      {name}
      <span aria-hidden className="rounded-full bg-surface-2 px-2 caption-3 text-ink">
        {on ? 'On' : 'Off'}
      </span>
    </button>
  )
}

/**
 * "Sound and motion", in the footer of every signed in page, where the motion pause already
 * lives: animations, sound and, only on a device that can, vibration. Each is its own setting,
 * kept on this device.
 */
export function SoundAndMotion({ action }: { action: string }) {
  const feedback = useFeedback()
  const heading = useId()
  // What could not be saved, naming only the settings that failed.
  const unsaved = feedback ? unsavedLine(feedback.unsaved) : null
  return (
    <div role="group" aria-labelledby={heading} className="flex flex-col gap-1 sm:items-end">
      <p id={heading} className="caption-3 px-3 text-ink">
        Sound and motion
      </p>
      <div className="flex flex-wrap gap-1 sm:justify-end">
        <MotionToggle className={`${action} inline-flex items-center gap-2`} />
        {feedback && (
          <Setting
            name="Sound"
            on={feedback.sound}
            className={action}
            icon={feedback.sound ? <SpeakerHighIcon aria-hidden size={14} weight="bold" /> : <SpeakerSlashIcon aria-hidden size={14} weight="bold" />}
            onToggle={() => {
              feedback.setSound(!feedback.sound)
            }}
          />
        )}
        {feedback?.canVibrate && (
          <Setting
            name="Vibration"
            on={feedback.vibration}
            className={action}
            icon={<VibrateIcon aria-hidden size={14} weight="bold" />}
            onToggle={() => {
              feedback.setVibration(!feedback.vibration)
            }}
          />
        )}
      </div>
      {feedback && <p className="caption-5 max-w-xs px-3 text-ink-muted sm:text-end">{feedback.canVibrate ? 'Vibration follows your phone’s own settings.' : VIBRATION_SUPPORT}</p>}
      {unsaved !== null && <p className="caption-5 max-w-xs px-3 text-ink-muted sm:text-end">{unsaved}</p>}
      {feedback?.unavailable && <p className="caption-5 max-w-xs px-3 text-ink-muted sm:text-end">{SOUND_UNAVAILABLE}</p>}
    </div>
  )
}
