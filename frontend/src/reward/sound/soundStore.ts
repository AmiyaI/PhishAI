import { createContext, use } from 'react'
import type { Step } from '../ladder.ts'

/**
 * The learner's sound and vibration settings, kept on this device only (like the motion pause),
 * never on the server: no new personal data. Both are off unless turned on. The one time offer
 * is remembered once it was seen or answered, so it is never made again.
 *
 * Per learner on this device: each signed in account has its own entries, so on a shared
 * computer the next learner hears nothing they did not turn on and is offered the choice
 * themselves. Every entry but the signed in account's is removed when another signs in, and all
 * of them on sign out (AuthProvider, with the app's other per account device storage). The
 * public demo has no account and no sounds; were it given them, it would use the device's own
 * scope (`DEVICE`), which never carries into an account.
 */
export const PREFIX = 'phishai-sound:'
/** The scope of a page without an account. */
export const DEVICE = 'device'

export type SoundKeys = { readonly sound: string; readonly vibration: string; readonly offer: string }

/** The three entries of one learner (their account's id), or of the device without one. */
export function soundKeys(owner: string): SoundKeys {
  return { sound: `${PREFIX}${owner}:sound`, vibration: `${PREFIX}${owner}:vibration`, offer: `${PREFIX}${owner}:offer` }
}

export function readSetting(key: string): boolean {
  return readStoredSetting(key) === true
}

/** The setting as stored now, or null when storage cannot be read (blocked): then nobody can say what another page chose. */
export function readStoredSetting(key: string): boolean | null {
  try {
    return window.localStorage.getItem(key) === 'on'
  } catch {
    return null
  }
}

/** Stores the setting; false when storage refused it (the choice then holds for this page's visit only). */
export function storeSetting(key: string, on: boolean): boolean {
  try {
    if (on) window.localStorage.setItem(key, 'on')
    else window.localStorage.removeItem(key)
    return true
  } catch {
    return false
  }
}

export function readOfferMade(key: string): boolean {
  try {
    return window.localStorage.getItem(key) === 'made'
  } catch {
    return false
  }
}

export function storeOfferMade(key: string): void {
  try {
    window.localStorage.setItem(key, 'made')
  } catch {
    // Made for this visit only: the provider remembers it until the page closes.
  }
}

/** What else holds a learner's entries and must let go when they are removed (the focus timer's memory): told which learner's stay. */
const onCleanup = new Set<(kept: string | null) => void>()

/** Registers a listener for the cleanup below; returns how to take it off again. */
export function onLearnerStorageCleanup(listener: (kept: string | null) => void): () => void {
  onCleanup.add(listener)
  return () => {
    onCleanup.delete(listener)
  }
}

/**
 * Removes every learner's entries but those of `owner`: all of them when it is null (signed out). The
 * device's own scope stays. The ONE cleanup for the learner's device storage: it visits localStorage
 * (the sound and focus preferences) and this tab's sessionStorage (the focus timer), and tells what
 * holds the same in memory, in the same call, so nothing of a learner outlives them in this tab.
 */
export function keepSoundSettingsOf(owner: string | null): void {
  const kept = owner === null ? null : `${PREFIX}${owner}:`
  const device = `${PREFIX}${DEVICE}:`
  for (const open of [() => window.localStorage, () => window.sessionStorage]) {
    try {
      const store = open()
      for (const key of Object.keys(store)) if (key.startsWith(PREFIX) && !key.startsWith(device) && (kept === null || !key.startsWith(kept))) store.removeItem(key)
    } catch {
      // Nothing to remove.
    }
  }
  for (const listener of [...onCleanup]) listener(owner)
}

/** Which settings could not be kept on this device (storage blocked or full), or read back as they played: each stays off. */
export type Unsaved = { readonly sound: boolean; readonly vibration: boolean }

/** Said beside the settings (and where the learner chose) for the settings that could not be saved, naming only those; null when none. */
export function unsavedLine(failed: Unsaved): string | null {
  const names = (['sound', 'vibration'] as const).filter((name) => failed[name])
  const [one] = names
  if (one === undefined) return null
  const both = names.length > 1
  return `This browser could not save the ${names.join(' and ')} setting${both ? 's' : ''} on this device, so ${both ? 'both stay' : `${one} stays`} off.`
}

/** Said where sound is set when the synthesiser could not be downloaded (offline): nothing is lost, and it tries again. */
export const SOUND_UNAVAILABLE = 'Sound could not load. It tries again with your next press.'

export type Feedback = {
  /** Reward sounds are on. Off by default. */
  sound: boolean
  /** Vibration is on (and only ever acts where `canVibrate`). Off by default. */
  vibration: boolean
  /** This device can vibrate (vibration.ts): the setting is offered only then. */
  canVibrate: boolean
  /**
   * Each setting that could not be saved, or read back when it was needed: it is off, and the
   * settings say why, for that setting alone (unsavedLine). Cleared once storage works for it
   * again: a failed read by the next read that succeeds, a failed save by the next save that does.
   */
  unsaved: Unsaved
  /** The synthesiser could not be fetched (offline, a failed download). It is tried again on the next press or setting change; training is never held up. */
  unavailable: boolean
  /** Turns sound on or off. Call it from the press itself: turning it on starts the audio there, as browsers require. `said` replaces the confirmation's words; empty, it says nothing. False when turning it on could not be saved: it stays off. */
  setSound: (on: boolean, options?: { said?: string }) => boolean
  /** Turns vibration on or off. `said` replaces the confirmation's words; empty, it says nothing. False when turning it on could not be saved: it stays off. */
  setVibration: (on: boolean, options?: { said?: string }) => boolean
  /** The earned event the one time offer is shown with; null when none is. */
  offerFor: string | null
  /** Shows the one time offer with this event (the learner's first right answer here), unless it was already made or is shown with another. */
  claimOffer: (event: string) => void
  /** The offer was seen (in view) or answered: it is never made again. */
  offerSeen: (event: string) => void
  /** The offer left the screen unseen: the next eligible event may show it. */
  releaseOffer: (event: string) => void
  /** Plays a step's sound (`lift` degrees up, with `harmony` under its last note) and vibration, each only if it is on at this moment. */
  play: (step: Step, lift: number, harmony?: readonly number[]) => void
  /** Stops what is playing, at once, and anything about to play (a confirmation still loading). */
  stop: () => void
}

export const FeedbackContext = createContext<Feedback | null>(null)

/** The signed in app's sound and vibration, or null outside it (the public demo has none). */
export function useFeedback(): Feedback | null {
  return use(FeedbackContext)
}
