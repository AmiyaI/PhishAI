import { useEffect, useEffectEvent, useRef } from 'react'
import type { Step } from '../ladder.ts'
import type { Playback } from '../playback.ts'
import { useFeedback } from './soundStore.ts'

/**
 * A screen's one moment, heard and felt (when the learner turned sound or vibration on). Tied
 * to the moment's playback, so it follows the same once-per-earned-event ledger:
 *
 * - it sounds once, when the moment starts (fresh, and the page settled), never again for the
 *   same event: a moment shown again, restored after a reload or not earned here is silent;
 * - a key or press that skips the moment stops its sound and vibration at once, and so does
 *   leaving the screen;
 * - the motion controller does not touch it: reduced motion, the motion pause and a hidden tab
 *   change how the moment looks, not whether it is heard (sound has its own setting).
 *
 * Call it once per screen, with the screen's one step (the ladder's one step per screen), so a
 * screen never plays two sounds.
 */
const NONE: readonly number[] = []

export function useMomentSound(event: string | null, playback: Playback, step: Step, lift = 0, harmony: readonly number[] = NONE): void {
  const feedback = useFeedback()
  const played = useRef<string | null>(null)
  const begins = event !== null && playback.fresh && playback.ready && !playback.skipped
  const play = useEffectEvent(() => {
    feedback?.play(step, lift, harmony)
  })
  const stop = useEffectEvent(() => {
    feedback?.stop()
  })

  useEffect(() => {
    if (!begins || played.current === event) return
    played.current = event
    play()
  }, [begins, event])

  useEffect(() => {
    if (playback.skipped) stop()
  }, [playback.skipped])

  useEffect(
    () => () => {
      stop()
    },
    [],
  )
}
