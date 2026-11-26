/**
 * The reward sounds and vibrations as the page plays them, on the AudioContext the provider
 * made in a press (SoundProvider.tsx). This module loads only once sound or vibration is on, so
 * the site's first load never carries the player; and the recordings, the only large part, load
 * only when the engine is made: after the learner turned sound on and pressed (the context needs
 * the press). They are fetched once, decoded once, and kept for the visit.
 *
 * - The recordings come as their own script chunk (sampleData.ts), from the site itself:
 *   script-src 'self' admits it, and the site's policy needs no new source. (connect-src lists
 *   only the API and Cognito, so the files are not fetched with fetch().)
 * - A sound asked for while they decode is held, and plays when they arrive if that is within
 *   GRACE_MS (the first sound after turning sound on, or after a reload); later than that it is
 *   dropped, never played late. It plays then only if sound is still allowed (`allowed`: the
 *   provider's check of the learner's stored setting at that moment) and nothing stopped it.
 * - A load that fails (offline, a failed download, a recording the browser cannot decode) is
 *   silent: nothing throws, training goes on, and the next sound asked for at least RETRY_MS
 *   later tries again.
 * - One voice at a time: a new sound stops the one before it, so a screen never layers two (the
 *   ladder's one step per screen), and a skipped moment's sound stops at once. Never the same
 *   sound more than twice in a row (cues.ts `varied`).
 */
import { LADDER, type Step } from '../ladder.ts'
import { SAMPLES } from './bank.ts'
import { soundKey, varied } from './cues.ts'
import { createChain, playCue, recording, type Recording, type Recordings, type Voice } from './sampler.ts'

export type Engine = {
  /** Plays a step's sound now, `lift` whole tones up, with `harmony` under its last note (semitones below it). Nothing when the context is not running (a press will resume it). */
  play: (step: Step, lift: number, harmony?: readonly number[]) => void
  /** Stops what plays, at once, and drops a sound held for the recordings. */
  stop: () => void
}

/** The encoded recordings by sample id, as data: URLs (sampleData.ts). */
export type SampleData = Readonly<Record<string, string>>

/** A sound asked for while the recordings decode plays when they arrive within this many ms; later, it is dropped. */
export const GRACE_MS = 150
/** After a failed load, a sound asked for at least this many ms later tries again. */
export const RETRY_MS = 5000
/** A sound starts this far ahead (s), so its first strike is never cut. */
const LEAD = 0.01

type Options = {
  /** Fetches the recordings (their own chunk). Tests replace it to make the download late or fail. */
  loadSamples?: () => Promise<SampleData>
  /** Whether sound may play at this moment (the learner's stored setting): asked again before a held sound plays. */
  allowed?: () => boolean
  now?: () => number
}

const importSamples = async (): Promise<SampleData> => (await import('./sampleData.ts')).SAMPLE_DATA

/** The bytes of a base64 data: URL. */
function bytesOf(url: string): ArrayBuffer {
  const binary = atob(url.slice(url.indexOf(',') + 1))
  const bytes = new Uint8Array(binary.length)
  for (let index = 0; index < binary.length; index++) bytes[index] = binary.charCodeAt(index)
  return bytes.buffer
}

async function decodeAll(context: BaseAudioContext, data: SampleData): Promise<Recordings> {
  const ids = [...new Set(SAMPLES.map((sample) => sample.id))]
  const entries = await Promise.all(
    ids.map(async (id): Promise<[string, Recording]> => {
      const url = data[id]
      if (url === undefined) throw new Error(`No recording for ${id}.`)
      return [id, recording(await context.decodeAudioData(bytesOf(url)))]
    }),
  )
  return new Map(entries)
}

type Held = { step: Step; lift: number; harmony: readonly number[]; asked: number }

export function createEngine(context: AudioContext, { loadSamples = importSamples, allowed = () => true, now = () => performance.now() }: Options = {}): Engine {
  const chain = createChain(context)
  let recordings: Recordings | null = null
  let loading = false
  /** When the last load failed (ms, `now`), or null. */
  let failedAt: number | null = null
  let held: Held | null = null
  let voice: Voice | null = null
  /** The last two sounds heard, for `varied`. */
  let recent: string[] = []

  const start = (step: Step, lift: number, harmony: readonly number[]) => {
    if (!recordings || context.state !== 'running') return
    const heard = varied(recent, step, lift)
    recent = [...recent.slice(-1), soundKey(step, heard)]
    voice = playCue(context, chain, recordings, LADDER[step].sound, { when: context.currentTime + LEAD, lift: heard, harmony })
  }

  const load = () => {
    if (loading || recordings) return
    loading = true
    failedAt = null
    void loadSamples()
      .then((data) => decodeAll(context, data))
      .then(
        (decoded) => {
          recordings = decoded
          const waiting = held
          held = null
          // In time, still allowed and not stopped: the held sound plays now.
          if (waiting && now() - waiting.asked <= GRACE_MS && allowed()) start(waiting.step, waiting.lift, waiting.harmony)
        },
        () => {
          failedAt = now()
          held = null
        },
      )
      .finally(() => {
        loading = false
      })
  }

  const stop = () => {
    held = null
    voice?.stop()
    voice = null
  }

  // Fetched and decoded at once, ahead of the first moment: the engine is made only after the learner turned sound on and pressed.
  load()

  return {
    play: (step, lift, harmony = []) => {
      // A sound that cannot start now is dropped, never played late.
      if (context.state !== 'running') return
      stop()
      if (recordings) {
        start(step, lift, harmony)
        return
      }
      held = { step, lift, harmony, asked: now() }
      if (failedAt !== null && now() - failedAt >= RETRY_MS) load()
    },
    stop,
  }
}

/** The step's vibration pattern, or null for none (a miss). */
export function hapticOf(step: Step): readonly number[] | null {
  return LADDER[step].haptic
}
