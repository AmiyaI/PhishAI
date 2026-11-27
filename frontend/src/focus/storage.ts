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
export type FocusKeys = { readonly timer: string; readonly lengths: string; readonly ambient: string; readonly mix: string; readonly notified: string; readonly owner: string; readonly claim: string }

export function focusKeys(owner: string): FocusKeys {
  const key = (name: string) => `${PREFIX}${owner}:focus-${name}`
  return { timer: key('timer'), lengths: key('lengths'), ambient: key('ambient'), mix: key('mix'), notified: key('notified'), owner: key('owner'), claim: key('claim') }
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

/** The stored lengths, the defaults when none were chosen, or null when storage cannot be read. */
export function readLengths(keys: FocusKeys): Lengths | null {
  try {
    const text = window.localStorage.getItem(keys.lengths)
    if (text === null) return DEFAULT_LENGTHS
    const raw = JSON.parse(text) as unknown
    return typeof raw === 'object' && raw !== null ? clampLengths(raw) : DEFAULT_LENGTHS
  } catch {
    return null
  }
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

/** This tab, among the learner's tabs: a fresh value for each page load. */
export const TAB_ID: string = (typeof crypto !== 'undefined' && 'randomUUID' in crypto ? crypto.randomUUID() : `${String(Date.now())}-${String(Math.random())}`)

/** How long the fallback claim waits for another tab's write to land before it reads back (ms). */
export const CLAIM_SETTLE_MS = 80

/**
 * Claims the end of phase `seq` for this tab, so the chime is rung by one tab however many are
 * open. Exclusive: inside a Web Lock held for the check and the write, so of two tabs asking in
 * the same instant exactly one is told yes. Where the browser has no Web Locks, each tab writes a
 * token of its own, waits for the others' writes to land, and rings only if its token is the one
 * left. It fails closed: storage that cannot be read or written, or a claim that cannot be made,
 * is no chime, never an unclaimed one.
 */
export async function claimPhaseEnd(keys: FocusKeys, seq: number, tab: string = TAB_ID): Promise<boolean> {
  const check = (): boolean => {
    const taken = Number(window.localStorage.getItem(keys.notified))
    if (Number.isFinite(taken) && taken >= seq) return false
    window.localStorage.setItem(keys.notified, String(seq))
    return window.localStorage.getItem(keys.notified) === String(seq)
  }
  try {
    const locks = (navigator as Partial<Navigator>).locks
    if (locks) return await locks.request(`phishai-focus-chime:${keys.notified}`, () => check())
    const mine = `${String(seq)}:${tab}`
    const taken = Number(window.localStorage.getItem(keys.notified))
    if (Number.isFinite(taken) && taken >= seq) return false
    window.localStorage.setItem(keys.claim, mine)
    await new Promise((resolve) => setTimeout(resolve, CLAIM_SETTLE_MS))
    if (window.localStorage.getItem(keys.claim) !== mine) return false
    return check()
  } catch {
    return false
  }
}

/**
 * Which tab may sound the focus sound: the one the learner last pressed in. Two tabs of one
 * learner would otherwise each have consent, a running phase and a player, and sound twice. A
 * press (or turning the sound on) in a tab takes it; every other tab then falls silent when it
 * reads the change, and reads it again each time it would output. Storage that cannot be read
 * is nobody's (and consent could not be read either).
 */
export function takeAmbientOwner(keys: FocusKeys, tab: string = TAB_ID): boolean {
  try {
    if (window.localStorage.getItem(keys.owner) !== tab) window.localStorage.setItem(keys.owner, tab)
    return window.localStorage.getItem(keys.owner) === tab
  } catch {
    return false
  }
}

export function isAmbientOwner(keys: FocusKeys, tab: string = TAB_ID): boolean {
  try {
    return window.localStorage.getItem(keys.owner) === tab
  } catch {
    return false
  }
}
