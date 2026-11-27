import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import type { Step } from '../ladder.ts'
import type { Engine } from './engine.ts'
import { FeedbackContext, readOfferMade, readSetting, readStoredSetting, soundKeys, storeOfferMade, storeSetting, unsavedLine, type Feedback, type Unsaved } from './soundStore.ts'
import { stopVibration, vibrate, vibrationSupported } from './vibration.ts'

type EngineModule = typeof import('./engine.ts')
type Kind = 'sound' | 'vibration'

/** Makes a repeat of the region's words a change, so a screen reader reads them again. */
const NO_BREAK_SPACE = ' '

function audioContextClass(): typeof AudioContext | null {
  const scope = window as { AudioContext?: typeof AudioContext; webkitAudioContext?: typeof AudioContext }
  return scope.AudioContext ?? scope.webkitAudioContext ?? null
}

/** Inside a press or a key that counts as one (unknown where the browser does not say: only press handlers call this). */
function inGesture(): boolean {
  const activation = (navigator as Partial<Navigator>).userActivation
  return activation === undefined || activation.isActive
}

type Props = {
  children: ReactNode
  /** Whose settings these are: the signed in account's id (soundStore.ts, per learner on this device). */
  owner: string
  /** Where the learner is (the route): moving elsewhere cancels anything about to play. */
  place?: string
  /** Fetches the synthesiser (its own chunk). Tests replace it to make the download late or fail. */
  loadEngine?: () => Promise<EngineModule>
}

const importEngine = () => import('./engine.ts')

/**
 * The signed in app's reward sounds and vibration (design rules B7, Sound and vibration). Both
 * are off by default and have their own settings, separate from the motion controller: the tab
 * being hidden, reduced motion or the motion pause neither turn them on nor off.
 *
 * - No AudioContext before a press. It is made, or resumed, only inside a press or a key
 *   handler: the press that turns sound on, or with sound on, the learner's next press anywhere
 *   (an answer). The synthesiser (engine.ts) loads once sound or vibration is on.
 * - Consent is checked at the moment of output. Every sound and vibration, the confirmations
 *   included, reads the learner's stored setting as it is right then (`consented`), never a copy
 *   in this page: another tab's change reaches this one by a storage event, a task of its own
 *   that an inactive page gets late or not at all, so the copy may be stale. The page then
 *   follows what it read (its switches, and audio suspended when sound went off), and does so
 *   too when it is shown again (pageshow, or back from hidden). It cannot fail open: output is
 *   allowed only when the stored setting can be read at that moment and says on. Storage that
 *   cannot be read, or an on that could not be saved, is off, shown off, with a plain line that
 *   the choice could not be saved (unsavedLine), for that setting alone; nothing in memory stands in for consent. An
 *   off this page could not save stays off here until the learner turns it on again. And
 *   turning a setting off, skipping a moment, moving to another page or leaving the app cancels
 *   anything still on its way (a confirmation waiting for the synthesiser or for the audio to
 *   resume). Audio that resumes after sound was turned off is suspended again at once.
 * - Each moment's sound is tied to its playback (useMomentSound): it sounds once, when the
 *   moment starts, and stops at once when skipped.
 * - A synthesiser that cannot be fetched (offline, a failed download) is reported, never thrown:
 *   the moments stay silent, training goes on, and the next press or setting change tries again.
 * - The device's volume applies as to any page, and the app never changes the platform's audio
 *   session (`navigator.audioSession`), so it plays in the browser's default category. On an
 *   iPhone that category normally keeps Web Audio silent while the silent switch is on, but once
 *   the page has played an `<audio>` element (a call scenario's recording) iOS can treat the page
 *   as media playback, and Web Audio may then sound through the switch (WebKit bug 237322). Not
 *   verified on a device: a check for the owner.
 * - Settings are per learner on this device (soundStore.ts) and follow other tabs. Without
 *   storage they stay off: a choice that cannot be kept is not taken as consent.
 *
 * It also holds the one polite region that confirms a change the learner made to these settings.
 */
export function SoundProvider({ children, owner, place = '', loadEngine = importEngine }: Props) {
  const keys = useMemo(() => soundKeys(owner), [owner])
  const [sound, setSoundOn] = useState(() => readSetting(keys.sound))
  const [vibration, setVibrationOn] = useState(() => readSetting(keys.vibration))
  const [canVibrate] = useState(vibrationSupported)
  const [unavailable, setUnavailable] = useState(false)
  const [offerFor, setOfferFor] = useState<string | null>(null)
  const offerMade = useRef(readOfferMade(keys.offer))
  const [said, setSaid] = useState('')
  /** The settings as they are now, for output decided later than the render that asked for it. */
  const soundOn = useRef(sound)
  const vibrationOn = useRef(vibration)
  /** An off this page chose and could not save: it holds here, whatever storage says, until the learner turns the setting on again. Never an on. */
  const unsavedOff = useRef<Record<Kind, boolean>>({ sound: false, vibration: false })
  /**
   * Why each setting is shown as not saved, if it is: its stored value could not be read when it
   * was needed (cleared by the next read that succeeds), or an on could not be saved (cleared by
   * the next save that succeeds, an off, or a read that finds it on after all). Each setting is
   * said for itself (unsavedLine), and only while it is off (`unsaved`).
   */
  const [failures, setFailures] = useState<Record<Kind, 'read' | 'write' | null>>({ sound: null, vibration: null })
  const fail = useCallback((kind: Kind, reason: 'read' | 'write' | null, only?: 'read' | 'write') => {
    setFailures((current) => (current[kind] === reason || (only !== undefined && current[kind] !== only) ? current : { ...current, [kind]: reason }))
  }, [])
  // Said only of a setting that is off: the line says it stays off, so it can never stand beside a switch that is on.
  const unsaved = useMemo<Unsaved>(() => ({ sound: failures.sound !== null && !sound, vibration: failures.vibration !== null && !vibration }), [failures, sound, vibration])
  /** Bumped by everything that cancels what is on its way: a setting turned off, a skip, a move, leaving. */
  const epoch = useRef(0)
  const context = useRef<AudioContext | null>(null)
  const engine = useRef<Engine | null>(null)
  const engineModule = useRef<EngineModule | null>(null)
  const loading = useRef<Promise<EngineModule | null> | null>(null)

  const cancel = useCallback(() => {
    epoch.current += 1
  }, [])

  /** Sound off: what plays stops, and the audio is suspended until a press turns it on again. */
  const quiet = useCallback(() => {
    cancel()
    engine.current?.stop()
    if (context.current?.state === 'running') void context.current.suspend().catch(() => undefined)
  }, [cancel])

  /**
   * Whether a setting is on at this moment, as the learner left it in any page: on only when the
   * stored setting can be read now and says on (and this page holds no off of its own it could
   * not save). Followed here: the switch, and the audio suspended when sound went off. A read that
   * fails turns it off and says why.
   */
  const consented = useCallback(
    (kind: Kind): boolean => {
      const stored = readStoredSetting(keys[kind])
      const on = stored === true && !unsavedOff.current[kind]
      const held = kind === 'sound' ? soundOn : vibrationOn
      if (stored === null && held.current) fail(kind, 'read')
      // Read and on: what the learner asked for is kept after all (saved here once storage came back, or in another tab), so nothing failed stands.
      if (on) fail(kind, null)
      // Read: storage works again, so a failed read no longer stands (a failed save of an on stays until that on is kept).
      else if (stored !== null) fail(kind, null, 'read')
      if (held.current === on) return on
      held.current = on
      if (kind === 'sound') setSoundOn(on)
      else setVibrationOn(on)
      // Turned off elsewhere: what plays stops and what is on its way is cancelled, as if turned off here.
      if (!on && kind === 'sound') quiet()
      if (!on && kind === 'vibration') {
        cancel()
        stopVibration()
      }
      return on
    },
    [keys, quiet, cancel, fail],
  )

  const say = useCallback((text: string) => {
    setSaid((previous) => (previous === text ? `${text}${NO_BREAK_SPACE}` : text))
  }, [])

  /** The synthesiser, fetched once. Never rejects: a failed fetch resolves null, is reported, and the next call tries again. */
  const load = useCallback((): Promise<EngineModule | null> => {
    loading.current ??= loadEngine().then(
      (loaded) => {
        engineModule.current = loaded
        setUnavailable(false)
        return loaded
      },
      () => {
        loading.current = null
        setUnavailable(true)
        return null
      },
    )
    return loading.current
  }, [loadEngine])

  /** Only inside a press or a key: makes the AudioContext the first time, resumes it after that. Resolves true once it runs and sound is still wanted. */
  const unlock = useCallback((): Promise<boolean> => {
    if (!inGesture()) return Promise.resolve(false)
    if (!context.current) {
      const Context = audioContextClass()
      if (!Context) return Promise.resolve(false)
      try {
        context.current = new Context({ latencyHint: 'interactive' })
      } catch {
        return Promise.resolve(false)
      }
    }
    const audio = context.current
    // Resumed in the press itself, as Safari requires.
    const running = audio.state === 'running' ? Promise.resolve() : audio.resume()
    return Promise.all([running.then(() => true, () => false), load()]).then(([resumed, loaded]) => {
      // Turned off (here or in another page) or the app left while it resumed: suspended again, nothing plays.
      if (context.current !== audio || !consented('sound')) {
        if (audio.state === 'running') void audio.suspend().catch(() => undefined)
        return false
      }
      if (!resumed || !loaded) return false
      // A sound held while the recordings decode asks for consent again as it plays.
      engine.current ??= loaded.createEngine(audio, { allowed: () => consented('sound') })
      return audio.state === 'running'
    })
  }, [load, consented])

  // With sound on, the learner's next press anywhere starts (or resumes) the audio: an answer is
  // such a press. Only the events that grant the page a user activation can: a touch's
  // pointerdown does not (its pointerup and click do), a mouse's pointerdown does, and so do keys.
  useEffect(() => {
    if (!sound) return
    const press = () => {
      if (context.current?.state !== 'running' || !engine.current) void unlock()
    }
    const events = ['pointerdown', 'pointerup', 'click', 'keydown'] as const
    for (const name of events) window.addEventListener(name, press, { capture: true })
    return () => {
      for (const name of events) window.removeEventListener(name, press, { capture: true })
    }
  }, [sound, unlock])

  // The patterns and the synthesiser arrive once either is on, ahead of the first moment.
  useEffect(() => {
    if (sound || (vibration && canVibrate)) void load()
  }, [sound, vibration, canVibrate, load])

  // Another tab changed a setting: this one follows, when the event comes. Output never waits for
  // it (consented reads storage as it plays); a page shown again (from the back/forward cache, or
  // a hidden tab, which may have missed the event) reads its settings again as it returns.
  useEffect(() => {
    const changed = (event: StorageEvent) => {
      if (event.key === keys.sound || event.key === null) consented('sound')
      if (event.key === keys.vibration || event.key === null) consented('vibration')
      if (event.key === keys.offer || event.key === null) offerMade.current ||= readOfferMade(keys.offer)
    }
    const returned = () => {
      if (document.visibilityState === 'hidden') return
      consented('sound')
      consented('vibration')
      offerMade.current ||= readOfferMade(keys.offer)
    }
    window.addEventListener('storage', changed)
    window.addEventListener('pageshow', returned)
    document.addEventListener('visibilitychange', returned)
    return () => {
      window.removeEventListener('storage', changed)
      window.removeEventListener('pageshow', returned)
      document.removeEventListener('visibilitychange', returned)
    }
  }, [keys, consented])

  // Another page: whatever was on its way for the last one is cancelled.
  useEffect(() => {
    cancel()
  }, [place, cancel])

  // Signed out (the layout goes): anything on its way is cancelled and the audio is closed.
  useEffect(
    () => () => {
      cancel()
      engine.current?.stop()
      if (canVibrate && vibrationOn.current) stopVibration()
      void context.current?.close().catch(() => undefined)
      context.current = null
      engine.current = null
    },
    [cancel, canVibrate],
  )

  const stop = useCallback(() => {
    cancel()
    engine.current?.stop()
    if (vibrationOn.current && canVibrate) stopVibration()
  }, [cancel, canVibrate])

  const play = useCallback(
    (step: Step, lift: number, harmony: readonly number[] = []) => {
      const hearing = consented('sound')
      const feeling = canVibrate && consented('vibration')
      if (hearing) engine.current?.play(step, lift, harmony)
      const pattern = feeling ? engineModule.current?.hapticOf(step) : null
      if (pattern) vibrate(pattern)
      // Neither ready yet (the first moment after a reload, before any press): fetched for the next.
      if ((hearing || feeling) && !engineModule.current) void load()
    },
    [canVibrate, load, consented],
  )

  const madeOffer = useCallback(() => {
    if (offerMade.current) return
    offerMade.current = true
    storeOfferMade(keys.offer)
  }, [keys])

  /**
   * Saves a setting the learner chose here. An on counts only once storage holds it and reads it
   * back; an on it cannot keep is off, and an off it cannot save holds here (unsavedOff). Returns
   * whether the setting is now as asked.
   */
  const choose = useCallback(
    (kind: Kind, on: boolean): boolean => {
      const saved = storeSetting(keys[kind], on) && readStoredSetting(keys[kind]) === on
      unsavedOff.current[kind] = !on && !saved
      const now = on && saved
      const held = kind === 'sound' ? soundOn : vibrationOn
      held.current = now
      if (kind === 'sound') setSoundOn(now)
      else setVibrationOn(now)
      // A save that worked clears what was said of this setting; an on that could not be kept says so; an off holds here regardless.
      fail(kind, on && !saved ? 'write' : null)
      return !on || saved
    },
    [keys, fail],
  )

  const setSound = useCallback(
    (on: boolean, { said }: { said?: string } = {}) => {
      const taken = choose('sound', on)
      // The learner chose: the offer has nothing left to ask.
      madeOffer()
      if (!taken) {
        quiet()
        // The words go where the learner chose (the offer's own line), or to the region.
        if (said !== '') say(unsavedLine({ sound: true, vibration: false }) ?? '')
        return false
      }
      // An empty `said` leaves the words to the caller (the offer's own line says what changed).
      if (said !== '') say(said ?? (on ? 'Sound on.' : 'Sound off.'))
      if (!on) {
        quiet()
        return true
      }
      // In the press: the audio starts here, and a tick says what sound is now on, unless sound
      // was turned off, or the moment skipped or left, before it could play.
      const asked = epoch.current
      void unlock().then((running) => {
        if (running && epoch.current === asked && consented('sound')) engine.current?.play('tick', 0)
      })
      return true
    },
    [choose, madeOffer, say, unlock, quiet, consented],
  )

  const setVibration = useCallback(
    (on: boolean, { said }: { said?: string } = {}) => {
      const taken = choose('vibration', on)
      madeOffer()
      if (!taken) {
        cancel()
        stopVibration()
        // The words go where the learner chose (the offer's own line), or to the region.
        if (said !== '') say(unsavedLine({ sound: false, vibration: true }) ?? '')
        return false
      }
      // An empty `said` leaves the words to the caller (the offer says both settings at once).
      if (said !== '') say(said ?? (on ? 'Vibration on.' : 'Vibration off.'))
      if (!on) {
        cancel()
        stopVibration()
        return true
      }
      // One tap, so the learner feels what is now on: only if it is still on when the patterns arrive.
      const asked = epoch.current
      void load().then((loaded) => {
        const pattern = loaded?.hapticOf('tick') ?? null
        if (pattern && canVibrate && epoch.current === asked && consented('vibration')) vibrate(pattern)
      })
      return true
    },
    [choose, madeOffer, say, load, cancel, canVibrate, consented],
  )

  const claimOffer = useCallback((event: string) => {
    if (offerMade.current) return
    setOfferFor((current) => current ?? event)
  }, [])

  const offerSeen = useCallback(
    (event: string) => {
      setOfferFor((current) => current ?? event)
      madeOffer()
    },
    [madeOffer],
  )

  const releaseOffer = useCallback((event: string) => {
    // Seen or answered, it stays made; unseen, the next right answer may show it.
    if (offerMade.current) return
    setOfferFor((current) => (current === event ? null : current))
  }, [])

  const value = useMemo<Feedback>(
    () => ({ sound, vibration, canVibrate, unsaved, unavailable, setSound, setVibration, offerFor, claimOffer, offerSeen, releaseOffer, play, stop }),
    [sound, vibration, canVibrate, unsaved, unavailable, setSound, setVibration, offerFor, claimOffer, offerSeen, releaseOffer, play, stop],
  )
  return (
    <FeedbackContext value={value}>
      {children}
      <p className="sr-only" role="status" aria-live="polite" data-sound-status="">
        {said}
      </p>
    </FeedbackContext>
  )
}
