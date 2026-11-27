import { PREFIX } from '../reward/sound/soundStore.ts'
import { DEFAULT_LENGTHS, clampLengths, parseTimer, type Lengths, type Timer } from './timer.ts'

/**
 * What the focus timer keeps on this device, per learner, like the sound settings: each signed in
 * account has its own entries, so on a shared computer the next learner starts with a timer at
 * rest and hears nothing they did not turn on. The entries live under the sound settings' own
 * per account prefix on purpose, so the one cleanup that already runs when another account signs
 * in, or the learner signs out (keepSoundSettingsOf, called by AuthProvider), removes them too,
 * with no new code in the landing page's first load.
 *
 * Every read and write is guarded: the site works without storage, and the timer then lives in
 * this tab only (the panel says so).
 */
export type FocusKeys = { readonly timer: string; readonly lengths: string; readonly ambient: string; readonly mix: string; readonly notified: string }

export function focusKeys(owner: string): FocusKeys {
  const key = (name: string) => `${PREFIX}${owner}:focus-${name}`
  return { timer: key('timer'), lengths: key('lengths'), ambient: key('ambient'), mix: key('mix'), notified: key('notified') }
}

function readJson(key: string): unknown {
  try {
    const text = window.localStorage.getItem(key)
    return text === null ? null : (JSON.parse(text) as unknown)
  } catch {
    return null
  }
}

/** False when storage refused it (blocked, full). */
function writeJson(key: string, value: unknown): boolean {
  try {
    window.localStorage.setItem(key, JSON.stringify(value))
    return true
  } catch {
    return false
  }
}

export function readTimer(keys: FocusKeys): Timer | null {
  return parseTimer(readJson(keys.timer))
}

export function writeTimer(keys: FocusKeys, timer: Timer): boolean {
  return writeJson(keys.timer, timer)
}

export function readLengths(keys: FocusKeys): Lengths {
  const raw = readJson(keys.lengths)
  return typeof raw === 'object' && raw !== null ? clampLengths(raw) : DEFAULT_LENGTHS
}

export function writeLengths(keys: FocusKeys, lengths: Lengths): boolean {
  return writeJson(keys.lengths, lengths)
}

/** The focus sounds on offer. */
export const SOUND_KINDS = ['brown', 'pink', 'rain'] as const
export type SoundKind = (typeof SOUND_KINDS)[number]
export const SOUND_NAME: Readonly<Record<SoundKind, string>> = { brown: 'Brown noise', pink: 'Pink noise', rain: 'Soft rain' }
export const DEFAULT_VOLUME = 60

export type Mix = { readonly kind: SoundKind; readonly volume: number }

export function readMix(keys: FocusKeys): Mix {
  const raw = readJson(keys.mix)
  const { kind: stored, volume: level } = typeof raw === 'object' && raw !== null ? (raw as { kind?: unknown; volume?: unknown }) : { kind: undefined, volume: undefined }
  const kind = SOUND_KINDS.find((candidate) => candidate === stored) ?? 'brown'
  const volume = typeof level === 'number' && Number.isFinite(level) ? Math.min(100, Math.max(0, Math.round(level))) : DEFAULT_VOLUME
  return { kind, volume }
}

export function writeMix(keys: FocusKeys, mix: Mix): boolean {
  return writeJson(keys.mix, mix)
}

/**
 * Claims the end of phase `seq` for this tab, so the chime is rung once however many tabs are
 * open: the first tab to write it rings, the others find it taken. Reads back what it wrote, so
 * of two tabs that wrote in the same instant only the one whose value stayed rings. Storage that
 * cannot be used rings nowhere else, so the claim is the tab's own.
 */
export function claimPhaseEnd(keys: FocusKeys, seq: number): boolean {
  try {
    const taken = Number(window.localStorage.getItem(keys.notified))
    if (Number.isFinite(taken) && taken >= seq) return false
    window.localStorage.setItem(keys.notified, String(seq))
    return window.localStorage.getItem(keys.notified) === String(seq)
  } catch {
    return true
  }
}
