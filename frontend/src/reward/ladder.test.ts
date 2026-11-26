import { describe, expect, it } from 'vitest'
import { GLINTS_PER_ROUND, LADDER, MID_ROUND_CEILING, STEPS, capped, higher, playOnce, rankOf, stepStyle } from './ladder.ts'
import { topLine as topLineOf } from './sound/sampler.ts'

describe('the intensity ladder', () => {
  it('has six steps, named for what light does in a prism, ranked from 0 to 5', () => {
    expect(STEPS.map((step) => LADDER[step].name)).toEqual(['Steady', 'Tick', 'Glint', 'Glow', 'Refraction', 'Spectrum'])
    expect(STEPS.map(rankOf)).toEqual([0, 1, 2, 3, 4, 5])
  })

  it('keeps every value fixed: the table cannot be changed at run time', () => {
    expect(Object.isFrozen(LADDER)).toBe(true)
    for (const step of STEPS) {
      expect(Object.isFrozen(LADDER[step]), step).toBe(true)
      expect(Object.isFrozen(LADDER[step].motion), step).toBe(true)
      expect(Object.isFrozen(LADDER[step].sound), step).toBe(true)
      expect(Object.isFrozen(LADDER[step].sound.notes), step).toBe(true)
    }
    expect(() => {
      ;(LADDER.tick.motion as { duration: number }).duration = 900
    }).toThrow()
  })

  it('is small for common and big for rare: no step moves less than the one below it', () => {
    for (let index = 1; index < STEPS.length; index++) {
      const below = LADDER[STEPS[index - 1] ?? 'steady'].motion
      const step = LADDER[STEPS[index] ?? 'steady'].motion
      expect(step.total, STEPS[index]).toBeGreaterThanOrEqual(below.total)
    }
  })

  /**
   * Each step's own limits, from the approved reward proposal (sections 2 and 3), and only two
   * owner decisions on top (design rules B4): the round complete and level peak may run to about
   * 1.8 s (the proposal said 900 ms) and a new title to 2 s (the proposal said 700 ms), for
   * stronger peaks. Every other number is the proposal's, and each step is held to its own.
   */
  const APPROVED: Record<string, { duration: number; stagger: number; countUp: number; total: number }> = {
    // A wrong answer: the panel fades in, 200 ms.
    steady: { duration: 200, stagger: 0, countUp: 0, total: 200 },
    // A right answer: 180 ms, and the counter counts up 300 ms.
    tick: { duration: 180, stagger: 0, countUp: 300, total: 180 + 300 },
    // A hard one caught, a run mark: the light sweeps once in 300 ms; the answer's count up is the tick's.
    glint: { duration: 300, stagger: 0, countUp: 300, total: 300 + 300 },
    // Round complete: the panel 900 ms, parts 70 ms apart, XP counts up 400 to 600 ms. Owner decision: about 1.8 s in all.
    glow: { duration: 900, stagger: 70, countUp: 600, total: 1800 },
    // A new title: the seal forms in 700 ms. Owner decision: up to 2 s in all.
    refraction: { duration: 700, stagger: 70, countUp: 600, total: 2000 },
    // Mastered, a certificate (later): up to 1.6 s, the motes gone by 2 s.
    spectrum: { duration: 1600, stagger: 70, countUp: 600, total: 2000 },
  }

  it('holds every step to its own approved limits, not one shared ceiling', () => {
    expect(Object.keys(APPROVED)).toEqual([...STEPS])
    for (const step of STEPS) {
      const motion = LADDER[step].motion
      const approved = APPROVED[step]
      if (!approved) throw new Error(`No approved limits for ${step}`)
      expect(motion.duration, `${step} duration`).toBeLessThanOrEqual(approved.duration)
      expect(motion.stagger, `${step} stagger`).toBeLessThanOrEqual(approved.stagger)
      expect(motion.countUp, `${step} count up`).toBeLessThanOrEqual(approved.countUp)
      expect(motion.total, `${step} total`).toBeLessThanOrEqual(approved.total)
      expect(Math.max(motion.duration, motion.countUp), step).toBeLessThanOrEqual(motion.total)
    }
  })

  it('counts XP up for 400 to 600 ms in the summary, and never past two seconds anywhere', () => {
    for (const step of ['glow', 'refraction', 'spectrum'] as const) {
      expect(LADDER[step].motion.countUp, step).toBeGreaterThanOrEqual(400)
      expect(LADDER[step].motion.countUp, step).toBeLessThanOrEqual(600)
    }
    for (const step of STEPS) expect(LADDER[step].motion.total, step).toBeLessThanOrEqual(2000)
  })

  /**
   * Each step's sound and vibration. The vibrations are the approved proposal's (sections 2 and
   * 8). The sounds were redesigned in #32's first review round, at the owner's request for a
   * stronger, more satisfying reward feel (design rules B7): each sound may ring for as long as
   * its step's own motion (its `total`), not the proposal's shorter lengths (120 ms to 1.2 s), so
   * round complete can resolve and the rare steps can bloom. They are played on recordings of real
   * instruments (an owner decision after a blind listening test rated the synthesised set about 5
   * of 10): the instruments and note counts below are that approved set.
   */
  const SOUND: Record<string, { notes: number; instruments: readonly string[]; haptic: readonly number[] | null }> = {
    // A frosted glass knock falling a third over a soft low felt thump; no vibration for a miss.
    steady: { notes: 3, instruments: ['felt', 'frost'], haptic: null },
    // One glass tap; a 10 ms tap.
    tick: { notes: 1, instruments: ['glass'], haptic: [10] },
    // Two notes, the second higher: a marimba, then the glass tap on the marimba, lit by a glockenspiel; a 15 ms tap.
    glint: { notes: 4, instruments: ['glass', 'glock', 'marimba'], haptic: [15] },
    // Three notes rising about 150 ms apart, glockenspiel doubled by marimba, over a marimba root and fifth; 15, pause 40, 15.
    glow: { notes: 10, instruments: ['felt', 'glock', 'marimba'], haptic: [15, 40, 15] },
    // A marimba chord, then the glockenspiel sweep onto a high note, with the wind chimes' ascent; 15, 40, 25.
    refraction: { notes: 12, instruments: ['chimes', 'glock', 'marimba'], haptic: [15, 40, 25] },
    // A tubular bell swelling in under a soft marimba chord, the glockenspiel blooming, the slow chimes; 20, 50, 20, 50, 40.
    spectrum: { notes: 9, instruments: ['bell', 'chimesSlow', 'glock', 'marimba'], haptic: [20, 50, 20, 50, 40] },
  }

  it('gives every step exactly one sound and one vibration, each within the step’s own length', () => {
    expect(Object.keys(SOUND)).toEqual([...STEPS])
    for (const step of STEPS) {
      const { sound, haptic, motion } = LADDER[step]
      const approved = SOUND[step]
      if (!approved) throw new Error(`No approved sound for ${step}`)
      // Never longer than the step's own motion: a sound never outlasts what it marks.
      expect(sound.duration, `${step} sound length`).toBeLessThanOrEqual(motion.total)
      expect(sound.notes, `${step} notes`).toHaveLength(approved.notes)
      expect([...new Set(sound.notes.map((note) => note.instrument))].sort(), `${step} instruments`).toEqual([...approved.instruments].sort())
      expect(haptic, `${step} vibration`).toEqual(approved.haptic)
      for (const note of sound.notes) {
        // Every note starts, swells and has faded out inside the step's length (sampler.ts ends each one by its length).
        expect(note.at, step).toBeGreaterThanOrEqual(0)
        expect(note.at + note.length, `${step} note at ${String(note.at)}`).toBeLessThanOrEqual(sound.duration)
        expect(note.fade, step).toBeGreaterThan(0)
        expect(note.fade, step).toBeLessThanOrEqual(note.length)
        expect((note.swell ?? 0) + note.fade, step).toBeLessThanOrEqual(note.length)
        expect(note.level, step).toBeLessThanOrEqual(0)
        expect(note.level, step).toBeGreaterThanOrEqual(-18)
      }
      // In the order they start.
      const times = sound.notes.map((note) => note.at)
      expect(times, step).toEqual([...times].sort((a, b) => a - b))
      // The phrase's level stays in a sane range; the master and the soft ceiling do the rest (the offline render measures it).
      expect(sound.gain, step).toBeGreaterThanOrEqual(-20)
      expect(sound.gain, step).toBeLessThanOrEqual(6)
      // A vibration is a few short taps, never a buzz.
      for (const [index, part] of (haptic ?? []).entries()) if (index % 2 === 0) expect(part, step).toBeLessThanOrEqual(40)
    }
    // Small for common, big for rare: no step's sound is shorter than the one below it.
    for (let index = 1; index < STEPS.length; index++) {
      const below = LADDER[STEPS[index - 1] ?? 'steady'].sound
      const sound = LADDER[STEPS[index] ?? 'steady'].sound
      expect(sound.duration, STEPS[index]).toBeGreaterThanOrEqual(below.duration)
    }
  })

  it('sounds like what it is: a success rises, a miss falls and stays low, and only the rare steps shimmer (how loud each is, as heard, is measured by the offline render in e2e/reward-sound.spec.ts)', () => {
    /** The phrase's top line: the highest note of each strike (sampler.ts; the chimes, which stay put, aside). */
    const topLine = (step: (typeof STEPS)[number]) => topLineOf(LADDER[step].sound)
    // A miss: every note at or under G4 (392 Hz), its top line falling.
    const miss = topLine('steady')
    expect(Math.max(...LADDER.steady.sound.notes.map((note) => note.pitch))).toBeLessThanOrEqual(67)
    expect(miss).toEqual([...miss].sort((a, b) => b - a))
    expect(miss.at(-1) ?? Infinity).toBeLessThan(miss[0] ?? -Infinity)
    for (const step of STEPS.filter((name) => name !== 'steady')) {
      const line = topLine(step)
      // The top line never falls: each moment's highest note at or above the one before, so it ends on its highest.
      expect(line, step).toEqual([...line].sort((a, b) => a - b))
      // Where it lands is above anything a miss plays.
      expect(line.at(-1) ?? -Infinity, step).toBeGreaterThan(Math.max(...miss))
    }
    // Only the two rare peaks shimmer (the chimes stay where they are when a phrase is lifted); only a run's sounds climb.
    expect(STEPS.filter((step) => LADDER[step].sound.notes.some((note) => note.instrument.startsWith('chimes')))).toEqual(['refraction', 'spectrum'])
    for (const step of STEPS) for (const note of LADDER[step].sound.notes) expect(note.fixed === true, `${step} ${note.instrument}`).toBe(note.instrument.startsWith('chimes'))
    expect(STEPS.filter((step) => LADDER[step].sound.climb > 0)).toEqual(['tick', 'glint'])
    // Only what closes something rings past a second.
    expect(STEPS.filter((step) => LADDER[step].sound.duration > 1000)).toEqual(['glow', 'refraction', 'spectrum'])
  })

  it('caps a round at three glints and keeps steps 3 and up for when something closes', () => {
    expect(GLINTS_PER_ROUND).toBe(3)
    expect(MID_ROUND_CEILING).toBe('glint')
    expect(capped('glow', MID_ROUND_CEILING)).toBe('glint')
    expect(capped('spectrum', MID_ROUND_CEILING)).toBe('glint')
    expect(capped('tick', MID_ROUND_CEILING)).toBe('tick')
    expect(higher('tick', 'glint')).toBe('glint')
  })

  it('plays one step per screen: the highest plays once, and every other thing is still said in words', () => {
    const played = playOnce([
      { step: 'glow', line: 'Round complete.' },
      { step: 'glow', line: 'Level 6 reached.' },
      { step: 'refraction', line: 'New title: Investigator.' },
      { step: 'glow', line: 'Achievement earned: Clean round.' },
    ])
    expect(played.step).toBe('refraction')
    expect(played.lines).toEqual(['New title: Investigator.', 'Round complete.', 'Level 6 reached.', 'Achievement earned: Clean round.'])
    expect(playOnce([])).toEqual({ step: 'steady', lines: [] })
  })

  it('hands every moment its own step’s timing, and only that', () => {
    expect(stepStyle('tick')).toEqual({ '--step-duration': `${String(LADDER.tick.motion.duration)}ms`, '--step-stagger': `${String(LADDER.tick.motion.stagger)}ms`, '--step-count': `${String(LADDER.tick.motion.countUp)}ms` })
    expect(stepStyle('glow')).not.toEqual(stepStyle('tick'))
  })
})
