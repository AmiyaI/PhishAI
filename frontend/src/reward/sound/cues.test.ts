import { describe, expect, it } from 'vitest'
import { LADDER, STEPS, type Step } from '../ladder.ts'
import { answerHarmony, answerLift, soundKey, varied } from './cues.ts'
import { liftSemitones, notesOf, topLine } from './sampler.ts'

/** A sounding MIDI pitch in Hz. */
const hz = (pitch: number) => 440 * 2 ** ((pitch - 69) / 12)

describe('the sound of an answer', () => {
  /** The pitch an answer's sound lands on: its melody's last note, lifted. */
  const landing = (step: Step, lift: number) => {
    const melody = LADDER[step].sound.notes.filter((note) => note.fixed !== true)
    return (melody.at(-1)?.pitch ?? 0) + liftSemitones(lift)
  }

  it('climbs the notes of C major a degree per right answer in a row, D5 to D6 over eight, its marks landing on the run’s note (F5, A5, D6), and round complete starts where the run ends and resolves onto C', () => {
    const run = [1, 2, 3, 4, 5, 6, 7, 8].map((count) => {
      const mark = [3, 5, 8].includes(count) ? count : null
      const step: Step = mark === null ? 'tick' : 'glint'
      return { step, lift: answerLift({ step, run: count, mark }) }
    })
    const landed = run.map((sound) => landing(sound.step, sound.lift))
    // Every answer of the run a degree higher than the one before (a whole tone, or a semitone from E to F and from B to C): never a jump away and back.
    expect(landed.map((pitch, index) => pitch - (landed[index - 1] ?? pitch))).toEqual([0, 2, 1, 2, 2, 2, 1, 2])
    expect(landed.map((pitch) => Math.round(hz(pitch)))).toEqual([587, 659, 698, 784, 880, 988, 1047, 1175])
    // A longer run stays at the top of the climb.
    expect(answerLift({ step: 'tick', run: 12, mark: null })).toBe(answerLift({ step: 'tick', run: 9, mark: null }))
    // Round complete starts at or above where the longest run ends, and its phrase ends higher still, on C.
    // Where it starts: the highest note of its first strike (sampler.ts `topLine`; the marimba under it doubles it an octave down).
    const opening = topLine(LADDER.glow.sound)[0] ?? 0
    expect(opening).toBeGreaterThanOrEqual(Math.max(...landed))
    expect(landing('glow', 0)).toBeGreaterThan(Math.max(...landed))
    expect(landing('glow', 0) % 12).toBe(0)
  })

  it('makes each run mark richer than the last: plain, then the octave under it, then the chord round complete resolves', () => {
    const marks = [3, 5, 8].map((mark) => notesOf(LADDER.glint.sound, answerLift({ step: 'glint', run: mark, mark }), answerHarmony({ step: 'glint', mark })))
    const plain = LADDER.glint.sound.notes.length
    expect(marks.map((notes) => notes.length)).toEqual([plain, plain + 1, plain + 2])
    // 8 in a row: D6 over B5 and G5, the G major chord (the dominant) that round complete resolves.
    expect(landing('glint', answerLift({ step: 'glint', run: 8, mark: 8 })) % 12).toBe(2)
    expect(marks[2]?.slice(plain).map((note) => note.pitch % 12).sort((a, b) => a - b)).toEqual([7, 11])
    expect(answerHarmony({ step: 'tick', mark: null })).toEqual([])
  })

  it('plays a hard catch’s glint and a miss where they are', () => {
    expect(answerLift({ step: 'glint', run: 2, mark: null })).toBe(0)
    expect(answerLift({ step: 'steady', run: 0, mark: null })).toBe(0)
  })

  it('never plays the same sound more than twice in a row', () => {
    for (const step of STEPS) {
      const recent: string[] = []
      for (let at = 0; at < 12; at++) {
        const lift = varied(recent, step, 0)
        recent.push(soundKey(step, lift))
        const last = recent.slice(-3)
        expect(last.length < 3 || new Set(last).size > 1, `${step} at ${String(at)}`).toBe(true)
      }
    }
    // A third right answer of the same sound is a degree higher; a fourth is back where it was.
    expect(varied(['glint:0', 'glint:0'], 'glint', 0)).toBe(1)
    expect(varied(['glint:0', 'glint:1'], 'glint', 0)).toBe(0)
  })

  it('never lets a run of misses rise: a third miss in a row goes a degree lower, never higher (the independent review of #32)', () => {
    expect(varied(['steady:0', 'steady:0'], 'steady', 0)).toBe(-1)
    expect(varied(['steady:0', 'steady:-1'], 'steady', 0)).toBe(0)
    const recent: string[] = []
    const lifts: number[] = []
    for (let miss = 0; miss < 9; miss++) {
      const lift = varied(recent, 'steady', 0)
      lifts.push(lift)
      recent.push(soundKey('steady', lift))
    }
    expect(Math.max(...lifts)).toBe(0)
    // The lowered miss is lower in pitch, not only in name.
    expect(notesOf(LADDER.steady.sound, -1, [])[0]?.pitch).toBeLessThan(LADDER.steady.sound.notes[0]?.pitch ?? 0)
  })

  it('keeps every note in a comfortable band: a miss low, the frequent sounds landing under about 1.4 kHz, nothing above 3 kHz', () => {
    // The highest each step is ever played: a tick at the top of its climb, a glint at the 8 mark, the rest a degree up at most (varied); a miss never higher.
    const highest: Record<Step, number> = { steady: 0, tick: 7, glint: 7, glow: 1, refraction: 1, spectrum: 1 }
    const top = (step: Step) => Math.max(...notesOf(LADDER[step].sound, highest[step], []).filter(({ note }) => note.fixed !== true).map(({ pitch }) => hz(pitch)))
    for (const step of ['tick', 'glint'] as const) expect(hz(landing(step, highest[step])), step).toBeLessThan(1400)
    for (const step of STEPS) expect(top(step), step).toBeLessThan(3000)
    expect(top('steady')).toBeLessThan(400)
  })
})
