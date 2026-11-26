import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import type { Step } from '../ladder.ts'
import type { Engine } from './engine.ts'
import { FeedbackContext, OFFER_STORAGE_KEY, readOfferMade, readSetting, SOUND_STORAGE_KEY, storeOfferMade, storeSetting, VIBRATION_STORAGE_KEY, type Feedback } from './soundStore.ts'
import { stopVibration, vibrate, vibrationSupported } from './vibration.ts'

type EngineModule = typeof import('./engine.ts')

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

/**
 * The signed in app's reward sounds and vibration (design rules B7, Sound and vibration). Both
 * are off by default and have their own settings, separate from the motion controller: the tab
 * being hidden, reduced motion or the motion pause neither turn them on nor off.
 *
 * - No AudioContext before a press. It is made, or resumed, only inside a press or a key
 *   handler: the press that turns sound on, or with sound on, the learner's next press anywhere
 *   (an answer). The synthesiser (engine.ts) loads once sound or vibration is on.
 * - Nothing plays unless its setting is on, and each moment's sound is tied to its playback
 *   (useMomentSound): it sounds once, when the moment starts, and stops at once when skipped.
 * - The device's volume and mute apply as to any page; the app never asks the platform to play
 *   over a silent switch (no audio session change), so a muted iPhone stays silent.
 * - Settings live on the device (soundStore.ts), follow other tabs, and work without storage.
 *
 * It also holds the one polite region that confirms a change the learner made to these settings.
 */
export function SoundProvider({ children }: { children: ReactNode }) {
  const [sound, setSoundOn] = useState(() => readSetting(SOUND_STORAGE_KEY))
  const [vibration, setVibrationOn] = useState(() => readSetting(VIBRATION_STORAGE_KEY))
  const [canVibrate] = useState(vibrationSupported)
  const [offerFor, setOfferFor] = useState<string | null>(null)
  const offerMade = useRef(readOfferMade())
  const [said, setSaid] = useState('')
  const context = useRef<AudioContext | null>(null)
  const engine = useRef<Engine | null>(null)
  const engineModule = useRef<EngineModule | null>(null)
  const loading = useRef<Promise<EngineModule> | null>(null)

  /** Sound off: what plays stops, and the audio is suspended until a press turns it on again. */
  const quiet = useCallback(() => {
    engine.current?.stop()
    if (context.current?.state === 'running') void context.current.suspend().catch(() => undefined)
  }, [])

  const say = useCallback((text: string) => {
    setSaid((previous) => (previous === text ? `${text}${NO_BREAK_SPACE}` : text))
  }, [])

  const load = useCallback((): Promise<EngineModule> => {
    loading.current ??= import('./engine.ts').then((loaded) => {
      engineModule.current = loaded
      return loaded
    })
    return loading.current
  }, [])

  /** Only inside a press or a key: makes the AudioContext the first time, resumes it after that. Resolves true once it runs. */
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
    return Promise.all([running, load()])
      .then(([, loaded]) => {
        engine.current ??= loaded.createEngine(audio)
        return audio.state === 'running'
      })
      .catch(() => false)
  }, [load])

  // With sound on, the learner's next press anywhere starts (or resumes) the audio: an answer is
  // such a press. Only the events that grant the page a user activation can: a touch's
  // pointerdown does not (its pointerup and click do), a mouse's pointerdown does, and so do keys.
  useEffect(() => {
    if (!sound) return
    const press = () => {
      if (context.current?.state !== 'running') void unlock()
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

  // Another tab changed a setting: this one follows.
  useEffect(() => {
    const changed = (event: StorageEvent) => {
      if (event.key === SOUND_STORAGE_KEY || event.key === null) {
        const on = readSetting(SOUND_STORAGE_KEY)
        setSoundOn(on)
        if (!on) quiet()
      }
      if (event.key === VIBRATION_STORAGE_KEY || event.key === null) {
        const on = readSetting(VIBRATION_STORAGE_KEY)
        setVibrationOn(on)
        if (!on) stopVibration()
      }
      if (event.key === OFFER_STORAGE_KEY || event.key === null) offerMade.current ||= readOfferMade()
    }
    window.addEventListener('storage', changed)
    return () => {
      window.removeEventListener('storage', changed)
    }
  }, [quiet])

  // Signed out (the layout goes): the audio is closed.
  useEffect(
    () => () => {
      engine.current?.stop()
      void context.current?.close().catch(() => undefined)
      context.current = null
      engine.current = null
    },
    [],
  )

  const stop = useCallback(() => {
    engine.current?.stop()
    if (vibration && canVibrate) stopVibration()
  }, [vibration, canVibrate])

  const play = useCallback(
    (step: Step, lift: number) => {
      if (sound) engine.current?.play(step, lift)
      const pattern = vibration && canVibrate ? engineModule.current?.hapticOf(step) : null
      if (pattern) vibrate(pattern)
    },
    [sound, vibration, canVibrate],
  )

  const setSound = useCallback(
    (on: boolean, { said }: { said?: string } = {}) => {
      storeSetting(SOUND_STORAGE_KEY, on)
      setSoundOn(on)
      say(said ?? (on ? 'Sound on.' : 'Sound off.'))
      if (!on) {
        quiet()
        return
      }
      // In the press: the audio starts here, and a tick says what sound is now on.
      void unlock().then((running) => {
        if (running) engine.current?.play('tick', 0)
      })
    },
    [say, unlock, quiet],
  )

  const setVibration = useCallback(
    (on: boolean, { said }: { said?: string } = {}) => {
      storeSetting(VIBRATION_STORAGE_KEY, on)
      setVibrationOn(on)
      // An empty `said` leaves the words to the caller (the offer says both settings at once).
      if (said !== '') say(said ?? (on ? 'Vibration on.' : 'Vibration off.'))
      if (!on) {
        stopVibration()
        return
      }
      // One tap, so the learner feels what is now on.
      void load().then((loaded) => {
        const pattern = loaded.hapticOf('tick')
        if (pattern) vibrate(pattern)
      })
    },
    [say, load],
  )

  const claimOffer = useCallback((event: string) => {
    if (offerMade.current) return
    offerMade.current = true
    storeOfferMade()
    setOfferFor(event)
  }, [])

  const value = useMemo<Feedback>(() => ({ sound, vibration, canVibrate, setSound, setVibration, offerFor, claimOffer, play, stop }), [sound, vibration, canVibrate, setSound, setVibration, offerFor, claimOffer, play, stop])
  return (
    <FeedbackContext value={value}>
      {children}
      <p className="sr-only" role="status" aria-live="polite" data-sound-status="">
        {said}
      </p>
    </FeedbackContext>
  )
}
