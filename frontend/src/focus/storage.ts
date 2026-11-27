import { PREFIX } from '../reward/sound/soundStore.ts'
import { clampLength, parseTimer, type Lengths, type Timer } from './timer.ts'

/**
 * What the focus timer keeps on this device, per learner, like the sound settings: each signed in
 * account has its own entries, so on a shared computer the next learner starts with a timer at
 * rest and hears nothing they did not turn on. Every entry lives under the sound settings' own per
 * account prefix on purpose, so the one cleanup that runs when another account signs in, or the
 * learner signs out (keepSoundSettingsOf, called by AuthProvider), removes them too, with no new
 * code in the landing page's first load.
 *
 * Two kinds, kept apart on purpose:
 *
 * - The TIMER belongs to its tab. It is held in memory and mirrored to this tab's sessionStorage (it
 *   survives a reload and a move between pages, and is gone when the tab closes). No other tab reads
 *   or writes it: a second tab has a timer of its own.
 * - PREFERENCES (the lengths, blocks before a long break, the focus sound's switch, kind and volume)
 *   are the only thing shared between tabs: plain per learner localStorage values, one key for each,
 *   each written alone (only the field that changed), read when needed, last write wins.
 *
 * Every access is guarded: the site works without either storage (a failed write is reported and
 * tried again with the next change; nothing else depends on it).
 */
export type FocusKeys = {
  readonly timer: string
  readonly ambient: string
  readonly kind: string
  readonly volume: string
  readonly length: Readonly<Record<keyof Lengths, string>>
}

export function focusKeys(owner: string): FocusKeys {
  const key = (name: string) => `${PREFIX}${owner}:focus-${name}`
  return {
    timer: key('timer'),
    ambient: key('ambient'),
    kind: key('kind'),
    volume: key('volume'),
    length: { focus: key('length-focus'), short: key('length-short'), long: key('length-long'), every: key('length-every') },
  }
}

type Reader = Pick<Storage, 'getItem'>
type Writer = Pick<Storage, 'getItem' | 'setItem'>

function read(storage: Reader | null, key: string): string | null {
  try {
    return storage?.getItem(key) ?? null
  } catch {
    return null
  }
}

/** False when storage refused it (blocked, full). */
function write(storage: Writer | null, key: string, value: string): boolean {
  try {
    if (storage === null) return false
    storage.setItem(key, value)
    return true
  } catch {
    return false
  }
}

function local(): Writer | null {
  try {
    return window.localStorage
  } catch {
    return null
  }
}

/** This tab's own storage. */
export function tabStorage(): Writer | null {
  try {
    return window.sessionStorage
  } catch {
    return null
  }
}

/** What a tab keeps of its timer: the timer as it was when last changed, and the wall clock then, to find its place again after a reload. */
export type Snapshot = { readonly timer: Timer; readonly savedAt: number }

export function readSnapshot(keys: FocusKeys, storage: Reader | null = tabStorage()): Snapshot | null {
  const text = read(storage, keys.timer)
  if (text === null) return null
  try {
    const raw = JSON.parse(text) as { timer?: unknown; savedAt?: unknown }
    const timer = parseTimer(raw.timer)
    if (!timer || typeof raw.savedAt !== 'number' || !Number.isFinite(raw.savedAt)) return null
    return { timer, savedAt: raw.savedAt }
  } catch {
    return null
  }
}

export function writeSnapshot(keys: FocusKeys, snapshot: Snapshot, storage: Writer | null = tabStorage()): boolean {
  return write(storage, keys.timer, JSON.stringify(snapshot))
}

/** The chosen lengths: each read alone from its own entry, kept within its limits, the default where there is none. */
export function readLengths(keys: FocusKeys): Lengths {
  const storage = local()
  const field = (name: keyof Lengths) => {
    const text = read(storage, keys.length[name])
    return clampLength(name, text === null || text.trim() === '' ? undefined : Number(text))
  }
  return { focus: field('focus'), short: field('short'), long: field('long'), every: field('every') }
}

/** Writes one length alone. */
export function writeLength(keys: FocusKeys, name: keyof Lengths, value: number): boolean {
  return write(local(), keys.length[name], String(clampLength(name, value)))
}

/** The focus sounds on offer. */
export const SOUND_KINDS = ['brown', 'pink', 'rain'] as const
export type SoundKind = (typeof SOUND_KINDS)[number]
export const SOUND_NAME: Readonly<Record<SoundKind, string>> = { brown: 'Brown noise', pink: 'Pink noise', rain: 'Soft rain' }
export const DEFAULT_VOLUME = 60

export type Mix = { readonly kind: SoundKind; readonly volume: number }

export function readMix(keys: FocusKeys): Mix {
  const storage = local()
  const stored = read(storage, keys.kind)
  const level = read(storage, keys.volume)
  const kind = SOUND_KINDS.find((candidate) => candidate === stored) ?? 'brown'
  const volume = level !== null && Number.isFinite(Number(level)) && level.trim() !== '' ? Math.min(100, Math.max(0, Math.round(Number(level)))) : DEFAULT_VOLUME
  return { kind, volume }
}

export function writeKind(keys: FocusKeys, kind: SoundKind): boolean {
  return write(local(), keys.kind, kind)
}

export function writeVolume(keys: FocusKeys, volume: number): boolean {
  return write(local(), keys.volume, String(Math.min(100, Math.max(0, Math.round(volume)))))
}
