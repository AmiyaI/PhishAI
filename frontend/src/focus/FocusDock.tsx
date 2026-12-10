import { TimerIcon } from '@phosphor-icons/react'
import { useCallback, useEffect, useId, useMemo, useRef, useState } from 'react'
import { useFeedback } from '../reward/sound/soundStore.ts'
import { FocusPanel } from './FocusPanel.tsx'
import { PHASE_NAME, formatClock } from './timer.ts'
import { useFocusSound } from './useFocusSound.ts'
import { useFocusTimer, type Clocks } from './useFocusTimer.ts'
import { useFocusTitle } from './useFocusTitle.ts'

type Props = {
  /** The clocks and the tab's storage the timer runs on: the browser's own, unless a test replaces them. */
  clocks?: Clocks
  /** The signed in account's id: the timer and its settings are this learner's, on this device. */
  owner: string
  /** The phone menu is open and covers the page: the panel closes under it. */
  menuOpen: boolean
}

/**
 * The focus timer in the header of every signed in page: a compact control that shows the phase
 * and the time left while it runs, and opens the timer's panel. It is a disclosure, never a
 * dialog, and nothing here opens by itself: a break starts quietly, the end of a phase is said
 * through a polite live region (and, with Sound on in the header, a gentle chime from the reward sound engine),
 * and the timer never covers a round or asks for an answer. It awards nothing: no XP, no badge.
 *
 * Lazily loaded with the signed in layout, so the landing page's first load never carries it.
 */
export function FocusDock({ owner, menuOpen, clocks }: Props) {
  const feedback = useFeedback()
  // The phase chime is a reward sound step played at the master Sound setting: nothing sounds while the learner has it off (SoundProvider reads it as it plays).
  const chime = useCallback(() => {
    feedback?.play('tick', 0)
  }, [feedback])
  const timer = useFocusTimer(owner, chime, clocks ? { clocks } : {})
  const { timer: state, status, left } = timer
  // The focus sound is under the master Sound setting (the header's speaker): with that off it is silent, read at the moment of output. Outside the provider there is no master, so no sound.
  const master = useMemo(() => ({ on: feedback?.sound === true, audible: feedback?.audible ?? (() => false) }), [feedback?.sound, feedback?.audible])
  const sound = useFocusSound(owner, status === 'running' && state.phase === 'focus', master)
  const active = status !== 'ready'
  useFocusTitle(active ? `${formatClock(left)} ${PHASE_NAME[state.phase]}${status === 'paused' ? ' (paused)' : ''}` : null)

  const [open, setOpen] = useState(false)
  const shown = open && !menuOpen
  const panelId = useId()
  const button = useRef<HTMLButtonElement>(null)
  const panel = useRef<HTMLElement>(null)

  const close = useCallback((returnFocus: boolean) => {
    setOpen(false)
    if (returnFocus) button.current?.focus()
  }, [])

  // Closes on a press outside, and on Escape from the panel or its button.
  useEffect(() => {
    if (!shown) return
    const outside = (event: PointerEvent) => {
      const target = event.target as Node
      if (!panel.current?.contains(target) && !button.current?.contains(target)) close(false)
    }
    const escape = (event: KeyboardEvent) => {
      if (event.key !== 'Escape') return
      const inside = panel.current?.contains(document.activeElement) === true || document.activeElement === button.current
      if (inside) close(true)
    }
    document.addEventListener('pointerdown', outside)
    document.addEventListener('keydown', escape)
    return () => {
      document.removeEventListener('pointerdown', outside)
      document.removeEventListener('keydown', escape)
    }
  }, [shown, close])

  // The control's name holds the figures it shows (WCAG 2.5.3, label in name), and says what they are: the time left of a running or paused phase, or the length a waiting one will have.
  const clock = formatClock(left)
  const name = status === 'ready' ? `Focus timer, ${PHASE_NAME[state.phase]} ready, ${clock}` : `Focus timer, ${PHASE_NAME[state.phase]}${status === 'paused' ? ' paused' : ''}, ${clock} left`

  return (
    <>
      <button
        ref={button}
        type="button"
        aria-expanded={shown}
        aria-controls={shown ? panelId : undefined}
        aria-label={name}
        data-focus-dock={status}
        className={`focus-dock rounded-full body-5 transition-colors duration-300 ease-base hover:bg-surface-2 ${active ? 'bg-surface-2 text-ink' : 'text-ink-muted hover:text-ink'}`}
        onClick={() => {
          setOpen((value) => !value)
        }}
      >
        <TimerIcon aria-hidden size={18} weight={status === 'running' ? 'fill' : 'bold'} className={status === 'running' ? 'text-accent-ink' : undefined} />
        <span className="focus-dock-time tabular-nums">{clock}</span>
      </button>
      {shown && <FocusPanel id={panelId} ref={panel} timer={timer} sound={sound} onClose={() => { close(true) }} />}
      <p className="sr-only" role="status" aria-live="polite" data-focus-status="">
        {timer.said}
      </p>
    </>
  )
}
