/**
 * The reward sounds and vibrations as the page plays them, on the AudioContext the provider
 * made in a press (SoundProvider.tsx). Loaded only once sound or vibration is on, so the site's
 * first load never carries the synthesiser.
 *
 * One voice at a time: a new sound stops the one before it, so a screen never layers two (the
 * ladder's one step per screen), and a skipped moment's sound stops at once. Never the same
 * sound more than twice in a row (cues.ts `varied`).
 */
import { LADDER, type Step } from '../ladder.ts'
import { soundKey, varied } from './cues.ts'
import { createChain, playCue, type Voice } from './synth.ts'

export type Engine = {
  /** Plays a step's sound now, `lift` degrees up, with `harmony` under its last note (degrees below it). Nothing when the context is not running (a press will resume it). */
  play: (step: Step, lift: number, harmony?: readonly number[]) => void
  stop: () => void
}

export function createEngine(context: AudioContext): Engine {
  const chain = createChain(context)
  let voice: Voice | null = null
  /** The last two sounds heard, for `varied`. */
  let recent: string[] = []
  const stop = () => {
    voice?.stop()
    voice = null
  }
  return {
    play: (step, lift, harmony = []) => {
      // A sound that cannot start now is dropped, never played late.
      if (context.state !== 'running') return
      stop()
      const heard = varied(recent, step, lift)
      recent = [...recent.slice(-1), soundKey(step, heard)]
      // A few milliseconds ahead, so the first note's attack is never cut.
      voice = playCue(context, chain, LADDER[step].sound, { when: context.currentTime + 0.01, lift: heard, harmony })
    },
    stop,
  }
}

/** The step's vibration pattern, or null for none (a miss). */
export function hapticOf(step: Step): readonly number[] | null {
  return LADDER[step].haptic
}
