import type { LevelProgress } from '../api/types.ts'

/**
 * The level ladder as docs/progression.md (Levels) states it and the API computes it
 * (backend levels.py): from level n to n + 1 takes 80 + 20(n - 1) XP, there are 20 levels,
 * and a title belongs to a band of levels. The API's LevelProgress is the truth for the
 * learner's own level; this table only draws the ladder. levels.test.ts reads the table in
 * docs/progression.md and fails if the two disagree.
 */
export const MAX_LEVEL = 20

/** XP needed to go from `level` to the next one. */
export function levelStep(level: number): number {
  return 80 + 20 * (level - 1)
}

/** Total XP at which `level` starts. */
export function levelStart(level: number): number {
  let total = 0
  for (let n = 1; n < level; n++) total += levelStep(n)
  return total
}

/** Each title with the first level that carries it, lowest first. */
const TITLE_STARTS: readonly { title: string; from: number }[] = [
  { title: 'Trainee', from: 1 },
  { title: 'Observer', from: 3 },
  { title: 'Analyst', from: 5 },
  { title: 'Investigator', from: 8 },
  { title: 'Specialist', from: 11 },
  { title: 'Hunter', from: 14 },
  { title: 'Sentinel', from: 17 },
  { title: 'Guardian', from: 20 },
]

export type TitleBand = { title: string; from: number; to: number; startsAt: number }

/** The title bands, each with its levels and the XP its first level starts at. */
export const TITLE_BANDS: readonly TitleBand[] = TITLE_STARTS.map(({ title, from }, index) => {
  const next = TITLE_STARTS[index + 1]
  return { title, from, to: next ? next.from - 1 : MAX_LEVEL, startsAt: levelStart(from) }
})

export function titleFor(level: number): string {
  return TITLE_BANDS.find((band) => level >= band.from && level <= band.to)?.title ?? 'Trainee'
}

const COUNT = new Intl.NumberFormat('en-US')

/** "1,440 XP" */
export function formatXp(xp: number): string {
  return `${COUNT.format(xp)} XP`
}

/** "+10 XP", for an award. */
export function formatAward(xp: number): string {
  return `+${formatXp(xp)}`
}

/** What is left to the next level, in words: "80 XP to level 4", or the top of the ladder. */
export function nextLevelLine(level: LevelProgress): string {
  if (level.xpToNextLevel === undefined) return `Top level reached. ${formatXp(level.totalXp)} in total.`
  return `${formatXp(level.xpToNextLevel)} to level ${String(level.level + 1)}`
}

/** "220 of 300 XP" into the current level, or the total at the top. */
export function levelProgressLine(level: LevelProgress): string {
  if (level.xpForNextLevel === undefined) return formatXp(level.totalXp)
  return `${COUNT.format(level.xpIntoLevel)} of ${formatXp(level.xpForNextLevel)}`
}

/** "Level 4" for one level gained, "Levels 3 and 4" for two, and so on. */
export function levelsGainedLine(levels: readonly number[]): string | null {
  if (levels.length === 0) return null
  if (levels.length === 1) return `Level ${String(levels[0])}`
  const head = levels.slice(0, -1).map(String).join(', ')
  return `Levels ${head} and ${String(levels.at(-1))}`
}

/** "Level 3" with its title, as a heading or a plain line. */
export function levelName(level: Pick<LevelProgress, 'level' | 'title'>): string {
  return `Level ${String(level.level)} · ${level.title}`
}
