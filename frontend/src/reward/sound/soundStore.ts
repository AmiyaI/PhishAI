import { createContext, use } from 'react'
import type { Step } from '../ladder.ts'

/**
 * The learner's sound and vibration settings, kept on this device only (like the motion pause),
 * never on the server: no new personal data. Both are off unless turned on. The one time offer
 * is remembered once it was made, whatever the answer, so it is never made again.
 */
export const SOUND_STORAGE_KEY = 'phishai-sound'
export const VIBRATION_STORAGE_KEY = 'phishai-vibration'
export const OFFER_STORAGE_KEY = 'phishai-sound-offer'

export function readSetting(key: string): boolean {
  try {
    return window.localStorage.getItem(key) === 'on'
  } catch {
    // Storage can be blocked: off, the default.
    return false
  }
}

export function storeSetting(key: string, on: boolean): void {
  try {
    if (on) window.localStorage.setItem(key, 'on')
    else window.localStorage.removeItem(key)
  } catch {
    // The choice still applies for this visit.
  }
}

export function readOfferMade(): boolean {
  try {
    return window.localStorage.getItem(OFFER_STORAGE_KEY) === 'made'
  } catch {
    return false
  }
}

export function storeOfferMade(): void {
  try {
    window.localStorage.setItem(OFFER_STORAGE_KEY, 'made')
  } catch {
    // Made for this visit only: the provider remembers it until the page closes.
  }
}

export type Feedback = {
  /** Reward sounds are on. Off by default. */
  sound: boolean
  /** Vibration is on (and only ever acts where `canVibrate`). Off by default. */
  vibration: boolean
  /** This device can vibrate (vibration.ts): the setting is offered only then. */
  canVibrate: boolean
  /** Turns sound on or off. Call it from the press itself: turning it on starts the audio there, as browsers require. `said` replaces the confirmation's words. */
  setSound: (on: boolean, options?: { said?: string }) => void
  /** Turns vibration on or off. `said` replaces the confirmation's words; empty, it says nothing. */
  setVibration: (on: boolean, options?: { said?: string }) => void
  /** The earned event the one time offer belongs to, once claimed; null before and on any device it was made on before. */
  offerFor: string | null
  /** Claims the one time offer for this event (the learner's first right answer here). Once only, ever, on this device. */
  claimOffer: (event: string) => void
  /** Plays a step's sound and vibration, each only if it is on. */
  play: (step: Step, lift: number) => void
  /** Stops what is playing, at once. */
  stop: () => void
}

export const FeedbackContext = createContext<Feedback | null>(null)

/** The signed in app's sound and vibration, or null outside it (the public demo has none). */
export function useFeedback(): Feedback | null {
  return use(FeedbackContext)
}
