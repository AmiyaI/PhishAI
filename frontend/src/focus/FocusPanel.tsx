import { ArrowCounterClockwiseIcon, PauseIcon, PlayIcon, SkipForwardIcon, SpeakerHighIcon, SpeakerSlashIcon, XIcon } from '@phosphor-icons/react'
import { useId, useState, type CSSProperties, type Ref } from 'react'
import { SegmentedRadio } from '../components/SegmentedRadio.tsx'
import { FOCUS_SOUND_MIX_UNSAVED, FOCUS_SOUND_OFF_UNSAVED, FOCUS_SOUND_UNAVAILABLE, FOCUS_SOUND_UNSAVED, type FocusSound } from './useFocusSound.ts'
import { SOUND_KINDS, SOUND_NAME, type SoundKind } from './storage.ts'
import { LIMITS, PHASE_NAME, formatClock, type Lengths, type Phase } from './timer.ts'
import type { FocusTimer } from './useFocusTimer.ts'

/** The phase as the panel names it: not the heading's own word again ("Focus timer", then "Focus"). */
const PHASE_LABEL: Readonly<Record<Phase, string>> = { focus: 'Focus block', short: PHASE_NAME.short, long: PHASE_NAME.long }

const SOUND_OPTIONS = SOUND_KINDS.map((value) => ({ value, label: SOUND_NAME[value] }))

/** What the timer says about where it stands: a plain line, never a prompt that asks for anything. */
function statusLine({ timer, status }: FocusTimer): string {
  if (status === 'paused') return 'Paused.'
  if (timer.phase === 'focus') return status === 'running' ? 'Focus is running.' : timer.block > 1 || timer.seq > 1 ? 'Ready for the next focus block. Press Start when you are.' : 'Ready when you are.'
  return status === 'running' ? 'Break time. It runs by itself and nothing else on the page changes.' : 'Break is ready.'
}

function LengthField({ name, label, value, onCommit, onRejected, unit }: { name: keyof Lengths; label: string; value: number; onCommit: (value: number) => void; onRejected: (said: string) => void; unit: string }) {
  const id = useId()
  const [text, setText] = useState(String(value))
  const { min, max } = LIMITS[name]
  const typed = Number(text)
  const invalid = text.trim() === '' || !Number.isInteger(typed) || typed < min || typed > max
  // Follows a change made elsewhere (another tab): the text is only ever what was typed until the stored value moves.
  const [seen, setSeen] = useState(value)
  // While the field is being edited its draft is kept: a value stored meanwhile (by another tab) is taken once the editing ends.
  const [editing, setEditing] = useState(false)
  /** Why a draft was not kept, said beside the field until the next change. */
  const [notice, setNotice] = useState<string | null>(null)
  if (!editing && seen !== value) {
    setSeen(value)
    setText(String(value))
  }
  const commit = () => {
    if (invalid) return
    if (typed !== value) onCommit(typed)
  }
  return (
    <div className="flex flex-col gap-1">
      <label htmlFor={id} className="caption-4">
        {label}
      </label>
      <input
        id={id}
        type="number"
        inputMode="numeric"
        min={min}
        max={max}
        step={1}
        value={text}
        aria-invalid={invalid || undefined}
        aria-describedby={notice === null ? `${id}-hint` : `${id}-hint ${id}-notice`}
        className="field"
        onChange={(event) => {
          setNotice(null)
          setText(event.target.value)
        }}
        onFocus={() => {
          setEditing(true)
        }}
        onBlur={() => {
          setEditing(false)
          if (invalid) {
            const drafted = text.trim()
            const why = `${drafted === '' ? 'Nothing was kept' : `${drafted} was not kept`}. Use ${String(min)} to ${String(max)} ${unit}.`
            setNotice(why)
            // Focus has left the field, so the notice appearing is not read by itself: said once through the polite region (the notice has no live role of its own, so nothing is said twice).
            onRejected(`${label}: ${why}`)
            setText(String(value))
          } else commit()
        }}
        onKeyDown={(event) => {
          if (event.key === 'Enter') commit()
        }}
      />
      <p id={`${id}-hint`} className={`caption-5 ${invalid ? 'text-danger' : 'text-ink-muted'}`}>
        {invalid ? `Use ${String(min)} to ${String(max)}.` : `${String(min)} to ${String(max)} ${unit}`}
      </p>
      {notice !== null && (
        <p id={`${id}-notice`} className="caption-1 text-danger">
          {notice}
        </p>
      )}
    </div>
  )
}

type Props = {
  id: string
  timer: FocusTimer
  sound: FocusSound
  onClose: () => void
  ref?: Ref<HTMLElement>
}

/**
 * The focus timer's panel: where it stands, the controls, the optional focus sound and the
 * lengths. It sits under the header as a plain region, never a dialog: nothing behind it is made
 * inert, focus is never taken, and it opens only when the learner presses the header control.
 */
export function FocusPanel({ id, timer, sound, onClose, ref }: Props) {
  const { timer: state, status, left, lengths, timerSaved, lengthsSaved } = timer
  const soundHeading = useId()
  const volumeId = useId()
  const share = state.total > 0 ? 1 - left / state.total : 0
  const primary = status === 'running' ? { name: 'Pause', icon: <PauseIcon aria-hidden size={18} weight="fill" />, press: timer.pauseTimer } : { name: status === 'paused' ? 'Resume' : 'Start', icon: <PlayIcon aria-hidden size={18} weight="fill" />, press: () => {
      // Only a focus phase plays: the press that starts or resumes one primes the audio inside it, before the timer starts.
      if (state.phase === 'focus') sound.prime()
      timer.startTimer()
    } }

  return (
    <section
      id={id}
      ref={ref}
      aria-label="Focus timer"
      className="focus-panel mt-3 flex flex-col gap-4 overflow-y-auto rounded-2xl border border-line bg-surface p-4"
    >
      <div className="flex items-center justify-between gap-2">
        <h2 className="title-3">
          Focus timer
        </h2>
        <button type="button" className="icon-button hit-target" aria-label="Close focus timer" onClick={onClose}>
          <XIcon aria-hidden size={18} weight="bold" />
        </button>
      </div>

      <div className="flex flex-col gap-3">
        <div className="flex items-baseline justify-between gap-2">
          <p className="title-3">{PHASE_LABEL[state.phase]}</p>
          <p className="caption-2 text-ink-muted">
            Block {state.block} of {lengths.every}
          </p>
        </div>
        <p role="timer" aria-label="Time left" className="heading-2 tabular-nums">
          {formatClock(left)}
        </p>
        <div aria-hidden className="h-1 overflow-hidden rounded-full bg-surface-3">
          <div className="h-full origin-left rounded-full bg-accent" style={{ transform: `scaleX(${String(Math.min(1, Math.max(0, share)))})`, width: '100%' }} />
        </div>
        <p className="body-6 text-ink-muted">{statusLine(timer)}</p>
      </div>

      <div className="flex flex-wrap gap-2">
        <button type="button" className="btn btn-primary" onClick={primary.press}>
          {primary.icon}
          {primary.name}
        </button>
        <button type="button" className="btn btn-secondary" aria-label="Skip to the next phase" onClick={timer.skipPhase}>
          <SkipForwardIcon aria-hidden size={18} weight="fill" />
          Skip
        </button>
        <button type="button" className="btn btn-ghost" aria-label="Reset the timer to the first focus block" onClick={timer.resetTimer}>
          <ArrowCounterClockwiseIcon aria-hidden size={18} weight="bold" />
          Reset
        </button>
      </div>

      <div role="group" aria-labelledby={soundHeading} className="flex flex-col gap-3 rounded-xl bg-surface-2 p-3">
        <div className="flex items-center justify-between gap-2">
          <p id={soundHeading} className="title-4">
            Focus sound
          </p>
          <button
            type="button"
            role="switch"
            aria-checked={sound.on}
            aria-labelledby={soundHeading}
            className="btn btn-secondary btn-sm"
            onClick={() => {
              sound.setOn(!sound.on)
            }}
          >
            {sound.on ? <SpeakerHighIcon aria-hidden size={14} weight="bold" /> : <SpeakerSlashIcon aria-hidden size={14} weight="bold" />}
            {sound.on ? 'On' : 'Off'}
          </button>
        </div>
        {sound.on && (
          <>
            <SegmentedRadio<SoundKind> legend="Type" name="focus-sound" options={SOUND_OPTIONS} value={sound.mix.kind} onChange={sound.setKind} wrap />
            <div className="flex flex-col gap-2">
              <label htmlFor={volumeId} className="title-4">
                Volume <span className="caption-2 text-ink-muted tabular-nums">{sound.mix.volume}%</span>
              </label>
              <div className="focus-volume-wrap">
                <span aria-hidden className="focus-volume-track">
                  <span className="focus-volume-fill" style={{ '--share': String(sound.mix.volume / 100) } as CSSProperties} />
                </span>
                <input
                  id={volumeId}
                  type="range"
                  min={0}
                  max={100}
                  step={5}
                  value={sound.mix.volume}
                  aria-valuetext={`${String(sound.mix.volume)} percent`}
                  className="focus-volume"
                  onChange={(event) => {
                    sound.setVolume(Number(event.target.value))
                  }}
                />
              </div>
            </div>
          </>
        )}
        <p className="caption-5 text-ink-muted">Plays while a focus phase runs, fading in and out. Even the loudest setting is gentle.</p>
        {sound.waiting && <p className="caption-5 text-ink-muted">The sound starts with your next press.</p>}
        {sound.unsaved && <p className="caption-5 text-ink-muted">{FOCUS_SOUND_UNSAVED}</p>}
        {sound.unsavedOff && <p className="caption-5 text-ink-muted">{FOCUS_SOUND_OFF_UNSAVED}</p>}
        {sound.mixUnsaved && <p className="caption-5 text-ink-muted">{FOCUS_SOUND_MIX_UNSAVED}</p>}
        {sound.unavailable && <p className="caption-5 text-ink-muted">{FOCUS_SOUND_UNAVAILABLE}</p>}
      </div>

      {sound.muted && <p className="caption-5 text-ink-muted">Sound is off, so the focus sound and the chime at the end of a phase are silent. The speaker in the header (in the menu on a narrow phone) turns it on.</p>}

      <details className="group rounded-xl bg-surface-2">
        <summary className="cursor-pointer rounded-xl p-3 title-4">Lengths</summary>
        <div className="grid grid-cols-2 gap-3 px-3 pb-3">
          <LengthField name="focus" label="Focus" unit="minutes" value={lengths.focus} onCommit={(value) => { timer.setLength('focus', value) }} onRejected={timer.announce} />
          <LengthField name="short" label="Short break" unit="minutes" value={lengths.short} onCommit={(value) => { timer.setLength('short', value) }} onRejected={timer.announce} />
          <LengthField name="long" label="Long break" unit="minutes" value={lengths.long} onCommit={(value) => { timer.setLength('long', value) }} onRejected={timer.announce} />
          <LengthField name="every" label="Long break after" unit="blocks" value={lengths.every} onCommit={(value) => { timer.setLength('every', value) }} onRejected={timer.announce} />
          <p className="caption-5 focus-span text-ink-muted">A new length takes effect now for a phase that has not started, and from the next phase for one that has.</p>
        </div>
      </details>

      {!lengthsSaved && <p className="caption-5 text-ink-muted">This browser could not save a length, so it holds in this tab only, and is saved again with your next change.</p>}
      {!timerSaved && <p className="caption-5 text-ink-muted">This browser could not keep the timer through a reload.</p>}
      <p className="caption-5 text-ink-muted">This timer runs in this tab. It keeps no history and counts for nothing in your progress.</p>
    </section>
  )
}
