import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { onLearnerStorageCleanup, readSetting, readStoredSetting, storeSetting } from '../reward/sound/soundStore.ts'
import type { Player } from './ambient.ts'
import { RETIRE_AFTER } from './fades.ts'
import { focusKeys, readMix, writeKind, writeVolume, type Mix, type SoundKind } from './storage.ts'

type AmbientModule = typeof import('./ambient.ts')

/** Said when the choice to turn the sound off could not be saved: it is off in this page, and a reload could turn it on again. */
export const FOCUS_SOUND_OFF_UNSAVED = 'This browser could not save that the focus sound is off, so it is off in this page only.'
/** Said beside the switch when the sound could not be kept: it stays off. */
export const FOCUS_SOUND_UNSAVED = 'This browser could not save the focus sound setting, so it stays off.'
/** Said when the kind or volume chosen could not be saved: it holds in this tab, and is tried again with the next change. */
export const FOCUS_SOUND_MIX_UNSAVED = 'This browser could not save the sound or volume you chose, so it holds in this tab only.'
/** Said when the synthesiser could not be fetched (offline): nothing is lost, and it tries again. */
export const FOCUS_SOUND_UNAVAILABLE = 'Focus sound could not load. It tries again with your next press.'

/**
 * The reward Sound setting, which is the master (design rules B7): the focus sound sounds only
 * while it allows sound. `on` is what the page shows (and re-runs the decision when it changes);
 * `audible` is read at the moment of output (SoundProvider's `audible`: the stored setting and
 * any off that could not be saved, never a copy).
 */
export type Master = { readonly on: boolean; readonly audible: () => boolean }

export type FocusSound = {
  /** The focus sound's own switch is on (on until the learner turns it off). Whether it sounds also needs the master, `muted` false. */
  on: boolean
  /** The master Sound setting (the speaker in the header) is off: the focus sound is silent whatever its own switch says. */
  muted: boolean
  /** A focus phase is running and the sound is allowed, but no audio is running yet: it starts with the learner's next press (a phase restored by a reload has no press of its own). */
  waiting: boolean
  mix: Mix
  unsaved: boolean
  /** Turning it off could not be saved: it stays off in this page whatever storage says. */
  unsavedOff: boolean
  mixUnsaved: boolean
  unavailable: boolean
  /** Turns it on or off. Call it from the press itself: turning it on starts the audio there, as browsers require. False when turning it on could not be saved. */
  setOn: (on: boolean) => boolean
  /** Call it from the press that starts or resumes a focus phase (Start, Resume), before the phase runs: makes or resumes the audio inside that press, as browsers require. Does nothing when the sound or the master is off. */
  prime: () => void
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
 * B7): on unless the learner turns it off, and only while the master Sound setting (the header's
 * speaker) allows sound too; kept per learner on this device, and read from the stored setting at
 * the moment of output, never from a copy in this page. It cannot fail open: sound is allowed
 * only while the stored settings can be read and say on (no stored choice reads as on, but only
 * where storage would keep an off). A setting turned off in another
 * tab, or removed by signing out, silences it at the next check; storage that cannot be read or
 * written means off, with a plain line saying so.
 *
 * It plays only while `playing` (a focus phase that is running). Pause, a break, a skip and a
 * reset fade it out; leaving the app (signing out unmounts this) closes the audio. No AudioContext
 * exists before it is needed and a press allows it: the press that starts or resumes a phase (Start,
 * Resume: `prime`), or, with a phase already running, the next press anywhere, makes or resumes it;
 * a press with no focus phase running makes nothing. The synthesiser (ambient.ts) is its own chunk, fetched
 * only once the sound is on.
 */
export function useFocusSound(owner: string, playing: boolean, master: Master): FocusSound {
  const keys = useMemo(() => focusKeys(owner), [owner])
  const [on, setOnState] = useState(() => readSetting(keys.ambient, true))
  const [mix, setMixState] = useState(() => readMix(keys))
  const [unsaved, setUnsaved] = useState(false)
  const [unsavedOff, setUnsavedOff] = useState(false)
  const [mixUnsaved, setMixUnsaved] = useState(false)
  const [unavailable, setUnavailable] = useState(false)
  const [waiting, setWaiting] = useState(false)
  /** An unlock is under way (made or resuming the audio in a press): the sound is on its way, not waiting for one. */
  const starting = useRef(false)
  const playingNow = useRef(playing)
  const audibleNow = useRef(master.audible)
  const mixNow = useRef(mix)
  const context = useRef<AudioContext | null>(null)
  const player = useRef<Player | null>(null)
  const loading = useRef<Promise<AmbientModule | null> | null>(null)
  /** The switch as this page chose it, while storage has refused it: an off holds here over a stored on, and nothing of it is written again until tried. */
  const pendingOn = useRef<boolean | null>(null)
  /** The kind and volume this page chose and storage has refused. */
  const pendingMix = useRef<{ kind?: SoundKind; volume?: number }>({})
  /** Set when the learner goes (signing out, another account): no handler writes anything for them after. */
  const closed = useRef(false)
  /** Puts the audio to sleep once the sound has faded out and nothing should sound. */
  const sleep = useRef<ReturnType<typeof setTimeout> | null>(null)

  /** Whether sound is wanted now, as the learner left it in any page: the stored setting, read at this moment. */
  const consented = useCallback((): boolean => {
    const stored = readStoredSetting(keys.ambient, true)
    const allowed = stored === true && pendingOn.current !== false
    setOnState((current) => (current === allowed ? current : allowed))
    return allowed
  }, [keys])

  /** Whether this tab should sound right now: a focus phase is running and the learner allowed it. Each tab's sound is its own. */
  const soundsNow = useCallback((): boolean => {
    // Read first, playing or not, so the switch always shows what is stored.
    const allowed = consented()
    // Both must say yes at this moment: the focus sound's own switch and the master, each read as it is now (an unreadable one is no).
    return playingNow.current && allowed && audibleNow.current()
  }, [consented])

  /** Starts, adjusts or fades out the sound to match what is wanted right now. Whenever nothing should sound, the audio is also suspended once the fade is over: a page that is quiet holds no running audio. */
  const apply = useCallback(() => {
    const wanted = soundsNow()
    setWaiting(wanted && context.current?.state !== 'running' && !starting.current)
    if (!wanted) {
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
    closed.current = false
    const stopSleep = () => {
      if (sleep.current !== null) clearTimeout(sleep.current)
      sleep.current = null
    }
    const off = onLearnerStorageCleanup((kept) => {
      if (kept === owner) return
      closed.current = true
      stopSleep()
    })
    return () => {
      off()
      closed.current = true
      stopSleep()
    }
  }, [owner])

  /** Tries again every choice storage has refused, field by field, and says what is still unsaved. */
  const flush = useCallback(() => {
    if (closed.current) return
    if (pendingOn.current !== null && storeSetting(keys.ambient, pendingOn.current) && readStoredSetting(keys.ambient, true) === pendingOn.current) pendingOn.current = null
    if (pendingMix.current.kind !== undefined && writeKind(keys, pendingMix.current.kind)) delete pendingMix.current.kind
    if (pendingMix.current.volume !== undefined && writeVolume(keys, pendingMix.current.volume)) delete pendingMix.current.volume
    setUnsaved(pendingOn.current === true)
    setUnsavedOff(pendingOn.current === false)
    setMixUnsaved(pendingMix.current.kind !== undefined || pendingMix.current.volume !== undefined)
  }, [keys])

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
    // Before anything is made or resumed: a page whose off has not reached it yet creates nothing.
    if (!consented() || !audibleNow.current()) return
    starting.current = true
    try {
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
      if (context.current !== audio || !consented() || !audibleNow.current()) {
        if (audio.state === 'running' && !playingNow.current) void audio.suspend().catch(() => undefined)
        return
      }
      if (!resumed || !loaded) return
      player.current ??= loaded.createPlayer(audio)
    } finally {
      starting.current = false
      apply()
    }
  }, [load, consented, apply])

  useEffect(() => {
    playingNow.current = playing
    mixNow.current = mix
    audibleNow.current = master.audible
    apply()
  }, [playing, mix, on, master.on, master.audible, apply])

  // While a focus phase runs with the sound on, the learner's next press anywhere starts (or wakes) the audio: a phase restored by a reload has no press of its own. Gated on `playing` on purpose: with no focus phase running, a press makes no audio (the press that starts a phase calls `prime`). Only the events that grant a user activation can.
  useEffect(() => {
    if (!on || !master.on || !playing) return
    const press = () => {
      // The audio is not put to sleep under a press that may be about to start a phase (it is, again, after this press, if nothing starts).
      if (sleep.current !== null) {
        clearTimeout(sleep.current)
        sleep.current = null
      }
      if (context.current?.state !== 'running' || !player.current) void unlock()
      else apply()
    }
    const events = ['pointerdown', 'pointerup', 'click', 'keydown'] as const
    for (const name of events) window.addEventListener(name, press, { capture: true })
    return () => {
      for (const name of events) window.removeEventListener(name, press, { capture: true })
    }
  }, [on, master.on, playing, unlock, apply])

  // The setting is read again while it plays, when another tab changes it, and when this page is shown again.
  useEffect(() => {
    const changed = (event: StorageEvent) => {
      if (event.key === keys.ambient || event.key === null) apply()
    }
    const returned = () => {
      if (document.visibilityState !== 'hidden') apply()
    }
    window.addEventListener('storage', changed)
    window.addEventListener('pageshow', returned)
    document.addEventListener('visibilitychange', returned)
    const check = playing
      ? window.setInterval(() => {
          flush()
          apply()
        }, 2000)
      : null
    return () => {
      window.removeEventListener('storage', changed)
      window.removeEventListener('pageshow', returned)
      document.removeEventListener('visibilitychange', returned)
      if (check !== null) window.clearInterval(check)
    }
  }, [keys, playing, apply, flush])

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

  /** Whether the switch as chosen is saved (flush clears the pending choice once storage takes it). */
  const switchSaved = () => pendingOn.current === null

  const setOn = useCallback(
    (next: boolean): boolean => {
      if (closed.current) return false
      pendingOn.current = next
      flush()
      const saved = switchSaved()
      const taken = next && saved
      setOnState(taken)
      // Audio is made only when there is something to play: a phase running now.
      if (taken && playingNow.current) void unlock()
      else apply()
      return !next || saved
    },
    [flush, unlock, apply],
  )

  const prime = useCallback(() => {
    if (closed.current) return
    void unlock()
  }, [unlock])

  /** A change to the sound's kind or volume: only that field is written; a refusal is said, and the field is tried again with any later change. */
  const setKind = useCallback(
    (kind: SoundKind) => {
      if (closed.current) return
      mixNow.current = { ...mixNow.current, kind }
      setMixState(mixNow.current)
      pendingMix.current.kind = kind
      flush()
    },
    [flush],
  )
  const setVolume = useCallback(
    (volume: number) => {
      if (closed.current) return
      mixNow.current = { ...mixNow.current, volume }
      setMixState(mixNow.current)
      pendingMix.current.volume = volume
      flush()
    },
    [flush],
  )

  return { on, muted: !master.on, waiting, mix, unsaved, unsavedOff, mixUnsaved, unavailable, setOn, prime, setKind, setVolume }
}
