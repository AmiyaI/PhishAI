import { createContext, use } from 'react'
import type { Step } from '../ladder.ts'

/**
 * The learner's sound and vibration settings, kept on this device only (like the motion pause),
 * never on the server: no new personal data. Reward sound is ON for a learner who never chose
 * (the owner's decision of 2026-12-10) and vibration is off. A choice is a stored value, `on` or
 * `off`; no stored value means the default. An explicit off is always honoured, and whatever
 * cannot be read or kept is silence (see `readStoredSetting`).
 *
 * Per learner on this device: each signed in account has its own entries, so on a shared
 * computer the next learner starts from the defaults, never from what the last chose. Every
 * entry but the signed in account's is removed when another signs in, and all of them on sign
 * out (AuthProvider, with the app's other per account device storage). The public demo has no
 * account and no sounds; were it given them, it would use the device's own scope (`DEVICE`),
 * which never carries into an account.
 */
export const PREFIX = 'phishai-sound:'
/** The scope of a page without an account. */
export const DEVICE = 'device'

/** The kinds of entry the sound store writes under a learner's prefix (the focus timer's are in focus/storage.ts); the privacy page names each (browserStorage.test.ts). `:offer` is only ever read and removed. */
export const SOUND_ENTRY_SUFFIXES = ['sound', 'vibration', 'migrated'] as const
/** A setting's tab only record is its own key with this suffix, in session storage. */
export const HELD_OFF_SUFFIX = ':held-off'
/** Written and removed at once to find out whether a write works; nothing of it is ever kept. */
export const PROBE_KEY = `${PREFIX}${DEVICE}:probe`

export type SoundKeys = { readonly sound: string; readonly vibration: string }

/** The two entries of one learner (their account's id), or of the device without one. */
export function soundKeys(owner: string): SoundKeys {
  return { sound: `${PREFIX}${owner}:sound`, vibration: `${PREFIX}${owner}:vibration` }
}

/** What each setting is when the learner has not chosen. */
export const SOUND_ON_BY_DEFAULT = true
export const VIBRATION_ON_BY_DEFAULT = false
/** The default of a setting, by kind. */
export const ON_BY_DEFAULT = { sound: SOUND_ON_BY_DEFAULT, vibration: VIBRATION_ON_BY_DEFAULT } as const

/** This tab's own storage, where a choice that localStorage refused is kept (see `heldOffKey`). */
function tabStore(): Storage | null {
  try {
    return window.sessionStorage
  } catch {
    return null
  }
}

/** This tab's record that an off could not be saved: read with the setting, so a stored `on` (or the default) never outvotes it. */
function heldOffKey(key: string): string {
  return `${key}${HELD_OFF_SUFFIX}`
}

/** Set once a write has been seen to work; cleared by any failed write. A failed probe is never cached, so storage coming back is noticed. */
let keepsChoices = false

/** Offs this page could not save anywhere: held for as long as the page lives, over whatever storage says. */
const heldInPage = new Set<string>()

/** For tests: a fresh page has not probed yet and holds nothing. */
export function forgetStorageProbe(): void {
  keepsChoices = false
  heldInPage.clear()
}

/**
 * Whether this browser can keep a choice at all: it takes a write. Probed on the first read of a
 * page and again only after a write failed (never on every read); each probe writes and removes one
 * device scope key, which other tabs hear as storage events. A default of
 * "on" is only taken where it can be: with storage that refuses writes, a learner's off could not
 * be kept, so nothing stands in for their consent and the answer is no. A probe key that could not
 * be removed again is a failure too.
 */
function canKeepChoices(): boolean {
  if (keepsChoices) return true
  try {
    window.localStorage.setItem(PROBE_KEY, '1')
    window.localStorage.removeItem(PROBE_KEY)
    keepsChoices = true
  } catch {
    keepsChoices = false
  }
  return keepsChoices
}

/**
 * The setting as stored now, or null when it cannot be known: storage cannot be read (blocked), or
 * nothing is stored for a setting that is on by default and storage would not keep an off. A
 * stored value that is not `on` or `off` is off, and so is a setting whose off this tab could not
 * save (it holds, whatever else is stored). Null is never on: nobody can say what the learner
 * chose, so the answer is silence.
 */
export function readStoredSetting(key: string, onByDefault = false): boolean | null {
  if (heldInPage.has(key)) return false
  try {
    if (tabStore()?.getItem(heldOffKey(key)) === '1') return false
  } catch {
    // The tab's record cannot be read: the setting's own value decides.
  }
  try {
    const value = window.localStorage.getItem(key)
    if (value === null) return onByDefault ? (canKeepChoices() ? true : null) : false
    return value === 'on'
  } catch {
    return null
  }
}

export function readSetting(key: string, onByDefault = false): boolean {
  return readStoredSetting(key, onByDefault) === true
}

/**
 * Stores the choice, on or off, as a value of its own; false when storage refused it. An off that
 * could not be saved is held by the page, and also recorded in this tab's session storage, so a
 * reload of the tab does not bring back an earlier stored on or the default. Where neither storage
 * can be written, it is held only while the page lives: after a reload an earlier stored on is read
 * again (a known limit, pinned by a test; the learner is told the choice could not be saved).
 */
export function storeSetting(key: string, on: boolean): boolean {
  try {
    window.localStorage.setItem(key, on ? 'on' : 'off')
  } catch {
    keepsChoices = false
    if (!on) heldInPage.add(key)
    if (!on) {
      try {
        tabStore()?.setItem(heldOffKey(key), '1')
      } catch {
        // Nothing can be written: the page's own record is all there is.
      }
    }
    return false
  }
  heldInPage.delete(key)
  try {
    tabStore()?.removeItem(heldOffKey(key))
  } catch {
    // Nothing to clear.
  }
  return true
}

const legacyOfferKey = (owner: string) => `${PREFIX}${owner}:offer`
const migratedKey = (owner: string) => `${PREFIX}${owner}:migrated`
const ambientKey = (owner: string) => `${PREFIX}${owner}:focus-ambient`

/**
 * Before sound was on by default an off was an ABSENT entry and only `on` was written, so absence
 * must not be read as on for a learner who has used that build. Run once per learner on this
 * device (where the provider first reads their settings): when anything of theirs is already
 * stored (the one time offer `made`, a focus preference, a sound or vibration setting), a missing
 * sound or focus sound entry is written as an explicit `off`, the dead offer entry is removed, and
 * a marker says it is done, and only when every off it needed was saved. A learner with no trace
 * gets the default. Idempotent; an off that could not be saved is held (storeSetting) and the
 * migration is tried again at the next mount. A tab of the old build left open across the deploy is
 * not handled: its removal of an entry reads as the default in a new-build tab.
 */
export function migrateLegacyChoices(owner: string): void {
  try {
    const store = window.localStorage
    const marker = migratedKey(owner)
    if (store.getItem(marker) !== null) return
    const mine = `${PREFIX}${owner}:`
    const traced = store.getItem(legacyOfferKey(owner)) === 'made' || Object.keys(store).some((key) => key.startsWith(mine) && key !== marker)
    let complete = true
    if (traced) {
      for (const key of [soundKeys(owner).sound, ambientKey(owner)]) if (store.getItem(key) === null && !storeSetting(key, false)) complete = false
    }
    // Done only when every off it needed was saved: otherwise the offer entry and the missing marker make the next mount try again, and meanwhile the unsaved off is held (storeSetting).
    if (!complete) return
    store.removeItem(legacyOfferKey(owner))
    store.setItem(marker, '1')
  } catch {
    // Not done: tried again next time.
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

/** An explicit off of the sound or the focus sound: what survives a sign out. */
function isKeptOff(store: Storage, key: string): boolean {
  return /:(sound|focus-ambient)$/.test(key) && store.getItem(key) === 'off'
}

/**
 * Removes every learner's entries but those of `owner`. Signed out (`owner` null), what stays is
 * each account's explicit off of the sound and of the focus sound, and the marker that goes with
 * them, so a learner who turned sound off still has it off when they sign in again; another
 * account signing in removes all of the others' entries, those included. The device's own scope
 * stays. The ONE cleanup for the learner's device storage: it visits localStorage (the sound and
 * focus preferences) and this tab's sessionStorage (the focus timer), and tells what holds the same
 * in memory, in the same call, so nothing of a learner outlives them in this tab.
 */
export function keepSoundSettingsOf(owner: string | null): void {
  const kept = owner === null ? null : `${PREFIX}${owner}:`
  const device = `${PREFIX}${DEVICE}:`
  for (const open of [() => window.localStorage, () => window.sessionStorage]) {
    try {
      const store = open()
      const local = store === window.localStorage
      for (const key of Object.keys(store)) {
        if (!key.startsWith(PREFIX) || key.startsWith(device) || (kept !== null && key.startsWith(kept))) continue
        if (kept === null && local) {
          if (isKeptOff(store, key)) continue
          const marked = key.endsWith(':migrated') && [`${key.slice(0, -'migrated'.length)}sound`, `${key.slice(0, -'migrated'.length)}focus-ambient`].some((entry) => isKeptOff(store, entry))
          if (marked) continue
        }
        store.removeItem(key)
      }
    } catch {
      // Nothing to remove.
    }
  }
  // What the page holds in memory of an unsaved off goes with the learner's other entries (the tab's record, in session storage, went above); the signed in learner's own stays.
  for (const key of [...heldInPage]) if (key.startsWith(PREFIX) && !key.startsWith(device) && (kept === null || !key.startsWith(kept))) heldInPage.delete(key)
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
  /** Reward sounds are on. On by default; an explicit off is kept. */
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
  /**
   * Whether sound is allowed at this moment: the setting as stored now (never a copy) and no off
   * this page could not save. The master for every other sound (the focus sound, the timer's
   * chime): they play only while this says yes.
   */
  audible: () => boolean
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
