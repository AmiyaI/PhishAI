import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { readSetting, readStoredSetting, storeSetting } from '../reward/sound/soundStore.ts'
import type { Player } from './ambient.ts'
import { RETIRE_AFTER } from './fades.ts'
import { ownerShared } from './shared.ts'
import { focusKeys, readMix, writeMix, type Mix, type SoundKind } from './storage.ts'
import type { FocusStore } from './store.ts'

type AmbientModule = typeof import('./ambient.ts')

/** Said beside the switch when the sound could not be kept: it stays off. */
export const FOCUS_SOUND_UNSAVED = 'This browser could not save the focus sound setting, so it stays off.'
/** Said when the synthesiser could not be fetched (offline): nothing is lost, and it tries again. */
export const FOCUS_SOUND_UNAVAILABLE = 'Focus sound could not load. It tries again with your next press.'

export type FocusSound = {
  /** The learner turned focus sound on (off until they do). */
  on: boolean
  mix: Mix
  unsaved: boolean
  unavailable: boolean
  /** This tab is the one the sound comes from (the one pressed in last). False while the sound is on and another tab has it, or none does since the owner closed: one press here takes it. */
  owned: boolean
  /** Turns it on or off. Call it from the press itself: turning it on starts the audio there, as browsers require. False when turning it on could not be saved. */
  setOn: (on: boolean) => boolean
  setKind: (kind: SoundKind) => void
  setVolume: (volume: number) => void
}

function audioContextClass(): typeof AudioContext | null {
  const scope = window as { AudioContext?: typeof AudioContext; webkitAudioContext?: typeof AudioContext }
  return scope.AudioContext ?? scope.webkitAudioContext ?? null
}

/** Inside a press or a key that counts as one (unknown where the browser does not say: only press handlers call this). */
function inGesture(): boolean {
  const activation = (navigator as Partial<Navigator>).userActivation
  return activation === undefined || activation.isActive
}

const importAmbient = () => import('./ambient.ts')

/**
 * Ambient sound for a focus phase, under the same consent rule as the reward sounds (design rules
 * B7): off until the learner turns it on, kept per learner on this device, and read from the stored
 * setting at the moment of output, never from a copy in this page. It cannot fail open: sound is
 * allowed only while the stored setting can be read and says on. A setting turned off in another
 * tab, or removed by signing out, silences it at the next check; storage that cannot be read or
 * written means off, with a plain line saying so.
 *
 * It plays only while `playing` (a focus phase that is running). Pause, a break, a skip and a
 * reset fade it out; leaving the app (signing out unmounts this) closes the audio. No AudioContext
 * exists before a press: the press that turns the sound on, or with it on the next press anywhere
 * (Start, or Resume), makes or resumes it. The synthesiser (ambient.ts) is its own chunk, fetched
 * only once the sound is on.
 */
export function useFocusSound(owner: string, store: FocusStore, playing: boolean): FocusSound {
  const keys = useMemo(() => focusKeys(owner), [owner])
  const [on, setOnState] = useState(() => readSetting(keys.ambient))
  const [mix, setMixState] = useState(() => readMix(keys))
  const [unsaved, setUnsaved] = useState(false)
  const [unavailable, setUnavailable] = useState(false)
  const [owned, setOwned] = useState(() => store.owns())
  const playingNow = useRef(playing)
  const mixNow = useRef(mix)
  const context = useRef<AudioContext | null>(null)
  const player = useRef<Player | null>(null)
  const loading = useRef<Promise<AmbientModule | null> | null>(null)
  /** An off this page chose and could not save holds here until the learner turns it on again. */
  const heldOff = useRef(false)
  /** Puts the audio to sleep once the sound has faded out and nothing should sound. */
  const sleep = useRef<ReturnType<typeof setTimeout> | null>(null)

  /** Whether sound is wanted now, as the learner left it in any page: the stored setting, read at this moment. */
  const consented = useCallback((): boolean => {
    const stored = readStoredSetting(keys.ambient)
    const allowed = stored === true && !heldOff.current
    setOnState((current) => (current === allowed ? current : allowed))
    return allowed
  }, [keys])

  /** Whether this tab should sound right now: a focus phase is running, the learner allowed it, and this is the tab they last pressed in. */
  const soundsNow = useCallback((): boolean => {
    // Read first, playing or not, so the switch always shows what is stored.
    const allowed = consented()
    return playingNow.current && allowed && store.owns()
  }, [consented, store])

  const applyRef = useRef<() => void>(() => undefined)
  /** This tab takes the sound: a transition inside the lock, so two tabs never both hold it. Played once it is granted. */
  const claim = useCallback(() => {
    if (store.owns()) return
    void store.transact((state) => ({ state: ownerShared(state, store.tab) })).then((done) => {
      if (!done) return
      setOwned(store.owns())
      applyRef.current()
    })
  }, [store])

  /** Starts, adjusts or fades out the sound to match what is wanted right now. Whenever nothing should sound, the audio is also suspended once the fade is over: a page that is quiet holds no running audio. */
  const apply = useCallback(() => {
    if (!soundsNow()) {
      player.current?.stop()
      sleep.current ??= setTimeout(() => {
        sleep.current = null
        const audio = context.current
        if (audio && audio.state !== 'closed' && !soundsNow()) void audio.suspend().catch(() => undefined)
      }, RETIRE_AFTER * 1000 + 50)
      return
    }
    if (sleep.current !== null) {
      clearTimeout(sleep.current)
      sleep.current = null
    }
    if (context.current?.state === 'running') player.current?.start(mixNow.current.kind, mixNow.current.volume)
  }, [soundsNow])
  useEffect(() => {
    applyRef.current = apply
  }, [apply])

  const load = useCallback((): Promise<AmbientModule | null> => {
    loading.current ??= importAmbient().then(
      (loaded) => {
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
  }, [])

  /** Only inside a press or a key: makes the AudioContext the first time, resumes it after that, then plays if sound is still wanted. */
  const unlock = useCallback(async () => {
    if (!inGesture()) return
    if (!context.current) {
      const Context = audioContextClass()
      if (!Context) return
      try {
        context.current = new Context({ latencyHint: 'playback' })
      } catch {
        return
      }
    }
    const audio = context.current
    // Resumed in the press itself, as Safari requires.
    const running = audio.state === 'running' ? Promise.resolve() : audio.resume()
    const [resumed, loaded] = await Promise.all([running.then(() => true, () => false), load()])
    // Turned off, or the app left, while it resumed: nothing plays.
    if (context.current !== audio || !consented()) {
      if (audio.state === 'running' && !playingNow.current) void audio.suspend().catch(() => undefined)
      return
    }
    if (!resumed || !loaded) return
    player.current ??= loaded.createPlayer(audio)
    apply()
  }, [load, consented, apply])

  useEffect(() => {
    playingNow.current = playing
    mixNow.current = mix
    apply()
  }, [playing, mix, on, apply])

  // With sound on, the learner's next press anywhere starts the audio: Start and Resume are such presses. Only the events that grant a user activation can.
  useEffect(() => {
    if (!on) return
    const press = () => {
      // A press is the learner saying where they are: this tab sounds, every other falls silent. The audio is not put to sleep under a press that may be about to start a phase (it is, again, after this press, if nothing starts).
      if (sleep.current !== null) {
        clearTimeout(sleep.current)
        sleep.current = null
      }
      claim()
      if (context.current?.state !== 'running' || !player.current) void unlock()
      else apply()
    }
    const events = ['pointerdown', 'pointerup', 'click', 'keydown'] as const
    for (const name of events) window.addEventListener(name, press, { capture: true })
    return () => {
      for (const name of events) window.removeEventListener(name, press, { capture: true })
    }
  }, [on, claim, unlock, apply])

  // The setting is read again while it plays, when another tab changes it, and when this page is shown again.
  useEffect(() => {
    const changed = (event: StorageEvent) => {
      if (event.key === keys.ambient || event.key === keys.state || event.key === null) {
        setOwned(store.owns())
        apply()
      }
      if (event.key === keys.mix || event.key === null) {
        const next = readMix(keys)
        mixNow.current = next
        setMixState(next)
      }
    }
    const returned = () => {
      if (document.visibilityState !== 'hidden') apply()
    }
    window.addEventListener('storage', changed)
    window.addEventListener('pageshow', returned)
    document.addEventListener('visibilitychange', returned)
    const check = playing ? window.setInterval(apply, 2000) : null
    return () => {
      window.removeEventListener('storage', changed)
      window.removeEventListener('pageshow', returned)
      document.removeEventListener('visibilitychange', returned)
      if (check !== null) window.clearInterval(check)
    }
  }, [keys, store, playing, apply])

  // Leaving the app (signing out unmounts this): silence at once and close the audio.
  useEffect(
    () => () => {
      player.current?.dispose()
      player.current = null
      void context.current?.close().catch(() => undefined)
      context.current = null
    },
    [],
  )

  const setOn = useCallback(
    (next: boolean): boolean => {
      const saved = storeSetting(keys.ambient, next) && readStoredSetting(keys.ambient) === next
      heldOff.current = !next && !saved
      const taken = next && saved
      setOnState(taken)
      setUnsaved(next && !saved)
      if (taken) {
        claim()
        void unlock()
      }
      else apply()
      return !next || saved
    },
    [keys, claim, unlock, apply],
  )

  const choose = useCallback(
    (next: Mix) => {
      claim()
      mixNow.current = next
      setMixState(next)
      writeMix(keys, next)
    },
    [keys, claim],
  )
  const setKind = useCallback(
    (kind: SoundKind) => {
      choose({ ...mixNow.current, kind })
    },
    [choose],
  )
  const setVolume = useCallback(
    (volume: number) => {
      choose({ ...mixNow.current, volume })
    },
    [choose],
  )

  return { on, mix, unsaved, unavailable, owned, setOn, setKind, setVolume }
}
