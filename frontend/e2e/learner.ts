// A stateful stand in for the progression API, for end to end tests: one learner whose
// rounds, answers, XP, streak and reviews change as the site calls it, so a test can play a
// whole round, reload in the middle, or come back on "another device" and see the server's
// view. Items are the backend's shipped demo scenarios (real companies, real red flags),
// served under pool ids as rounds serve them. Every body has the contract's shape: the
// fixtures it starts from are checked by src/api/contract.test.ts, and the client checks
// every response at run time, so a wrong shape fails the test that receives it.
import type { Route } from '@playwright/test'
import type {
  AchievementId,
  Practice,
  Progression,
  ReviewItem,
  Round,
  RoundAnswerResult,
  RoundSummary,
  Scenario,
  Verdict,
} from '../src/api/types.ts'
import { achievement, achievements, asItemResult, levelAt, newLearner, regularLearner, readyPractice, tierXp } from '../src/test/progression.ts'
import { graded, served, type StoredScenario } from '../src/test/served.ts'

export type Planned = { stored: StoredScenario; scenario: Scenario }

/** The element at an index that must exist; a test fixture that lacks it is a bug in the test. */
function at<T>(list: readonly T[], index: number): T {
  const value = list[index]
  if (value === undefined) throw new Error(`No element ${String(index)}`)
  return value
}

function group(match: RegExpExecArray, index: number): string {
  return decodeURIComponent(at(match, index))
}

/** Four phishing and four legitimate, across email, calls and sign in pages. */
const ROUND_ITEMS = ['demo-email-01', 'demo-voice-04', 'demo-web-01', 'demo-email-04', 'demo-voice-01', 'demo-web-03', 'demo-email-02', 'demo-email-05']

/** Where a pooled call's recording is served in tests: the site's own demo clip. */
export const POOL_AUDIO_URL = '/voiceovers/demo-voice-01.mp3'

export function plannedRound(shipped: readonly StoredScenario[], organizations: Parameters<typeof served>[1]): Planned[] {
  return ROUND_ITEMS.map((id) => {
    const stored = shipped.find((candidate) => candidate.id === id)
    if (!stored) throw new Error(`The shipped demo pool has no ${id}`)
    const view = served(stored, organizations)
    // A pooled call carries no audioUrl: its clip is fetched with createPoolItemAudio.
    const content = view.type === 'voice' ? { ...view.content, audioUrl: undefined } : view.content
    const scenario = { ...view, id: id.replace('demo-', 'pool-'), content: JSON.parse(JSON.stringify(content)) as typeof content } as Scenario
    return { stored, scenario }
  })
}

export type LearnerSetup = {
  /** Where the learner starts: a brand new one, or a level 3 regular (the default). */
  start?: 'new' | 'regular'
  totalXp?: number
  practice?: Practice
  /** Items already answered in an open round when the test begins (all correct), or no round. */
  openAnswered?: number | null
  /** The open round has expired. */
  expired?: boolean
  /** How many past misses wait for review: the round's phishing items, newest first. */
  reviews?: number
  earned?: AchievementId[]
}

const OPENED = () => new Date(Date.now() - 4 * 60_000)

export class FakeLearner {
  readonly planned: Planned[]
  base: Progression
  totalXp: number
  practice: Practice
  round: Round | null = null
  xpAtOpen = 0
  earned: Set<AchievementId>
  reviews: ReviewItem[]
  rounds = 0
  readonly calls: { method: string; path: string; body: unknown }[] = []

  constructor(planned: Planned[], setup: LearnerSetup = {}) {
    this.planned = planned
    this.base = setup.start === 'new' ? newLearner : regularLearner
    this.totalXp = setup.totalXp ?? this.base.totalXp
    this.practice = setup.practice ?? readyPractice
    this.earned = new Set(setup.earned ?? this.base.achievements.filter((entry) => entry.earned).map((entry) => entry.id))
    this.reviews = this.planned
      .filter((planned) => planned.stored.answer === 'phishing')
      .slice(0, setup.reviews ?? 0)
      .map((planned, index) => ({ scenario: planned.scenario, missedAt: new Date(Date.now() - (index + 1) * 86_400_000).toISOString() }))
    if (setup.openAnswered !== undefined && setup.openAnswered !== null) {
      this.open(`round-e2e-${String(Date.now())}`)
      for (let index = 0; index < setup.openAnswered; index++) this.answer(at(this.planned, index).scenario.id, at(this.planned, index).stored.answer)
      if (setup.expired && this.round) this.round = { ...this.round, status: 'expired', expiresAt: new Date(Date.now() - 60_000).toISOString() }
    }
  }

  private open(id: string) {
    const opened = OPENED()
    this.xpAtOpen = this.totalXp
    this.round = {
      id,
      status: 'open',
      openedAt: opened.toISOString(),
      expiresAt: new Date(opened.getTime() + 30 * 60_000).toISOString(),
      timeZone: 'America/New_York',
      items: this.planned.map(({ scenario }) => ({ scenario })),
    }
  }

  progression(): Progression {
    const round = this.round
    return {
      ...this.base,
      totalXp: this.totalXp,
      level: levelAt(this.totalXp),
      practice: this.practice,
      achievements: achievements([...this.earned]),
      ...(round
        ? {
            openRound: {
              id: round.id,
              status: round.status === 'expired' ? 'expired' : 'open',
              openedAt: round.openedAt,
              expiresAt: round.expiresAt,
              itemCount: round.items.length,
              answered: round.items.filter((item) => item.result).length,
            },
          }
        : {}),
    }
  }

  /** startRound: closes any open round, then serves the planned items (or says why it cannot). */
  start(id: string): { status: number; body: unknown } {
    if (this.round?.id === id) return { status: 200, body: { round: this.round } }
    if (this.practice.status === 'preparing') return { status: 409, body: { code: 'pool_exhausted', practice: this.practice } }
    if (this.practice.status === 'out_of_practice') return { status: 409, body: { code: 'out_of_practice', practice: this.practice } }
    const closed = this.round ? this.close() : undefined
    this.open(id)
    return { status: 201, body: { round: this.round, ...(closed ? { closedRound: closed } : {}) } }
  }

  answer(itemId: string, verdict: Verdict): { status: number; body: unknown } {
    const round = this.round
    const index = round?.items.findIndex((item) => item.scenario.id === itemId) ?? -1
    if (round === null || index === -1) return { status: 404, body: { code: 'not_found' } }
    const existing = at(round.items, index).result
    if (existing) return { status: 200, body: existing }
    if (round.status !== 'open' || Date.now() >= Date.parse(round.expiresAt)) return { status: 409, body: { code: 'conflict' } }
    const planned = at(this.planned, index)
    const grade = graded(planned.stored, verdict)
    const xpAwarded = grade.correct ? tierXp(planned.scenario.difficulty) : 0
    const before = levelAt(this.totalXp).level
    this.totalXp += xpAwarded
    const level = levelAt(this.totalXp)
    const result: RoundAnswerResult = {
      ...grade,
      xpAwarded,
      level,
      levelsGained: Array.from({ length: level.level - before }, (_, at) => before + at + 1),
    }
    round.items[index] = { scenario: planned.scenario, result: asItemResult(result) }
    if (!grade.correct) this.reviews = [{ scenario: planned.scenario, missedAt: new Date().toISOString() }, ...this.reviews].slice(0, 10)
    return { status: 200, body: result }
  }

  /** completeRound, and a start that supersedes the open round. */
  close(): RoundSummary {
    const round = this.round
    if (!round) throw new Error('No round is open to close.')
    const results = round.items.map((item) => item.result)
    const all = results.every(Boolean)
    const answers = results.reduce((total, result) => total + (result?.xpAwarded ?? 0), 0)
    const counts = all && round.status === 'open'
    const first = counts && this.rounds === 0
    const bonus = (counts ? 10 : 0) + (first ? 10 : 0)
    this.totalXp += bonus
    const before = levelAt(this.xpAtOpen).level
    const level = levelAt(this.totalXp)
    const tally = (answer: Verdict, correct: boolean) =>
      results.filter((result) => result?.answer === answer && result.correct === correct).length
    const hits = tally('phishing', true)
    const misses = tally('phishing', false)
    const correctRejections = tally('legitimate', true)
    const falseAlarms = tally('legitimate', false)
    const newly: AchievementId[] = []
    if (counts && hits > 0 && !this.earned.has('first_catch')) newly.push('first_catch')
    if (counts && results.every((result) => result?.correct) && !this.earned.has('clean_round')) newly.push('clean_round')
    for (const id of newly) this.earned.add(id)
    const days = this.base.streak.days + (counts ? 1 : 0)
    if (counts) this.rounds += 1
    this.round = null
    return {
      roundId: round.id,
      status: counts ? 'counts' : 'abandoned',
      closedAt: new Date().toISOString(),
      xp: { answers, completionBonus: counts ? 10 : 0, firstRoundBonus: first ? 10 : 0, total: answers + bonus },
      totalXp: this.totalXp,
      level,
      levelsGained: Array.from({ length: level.level - before }, (_, at) => before + at + 1),
      calibration: {
        hits,
        misses,
        falseAlarms,
        correctRejections,
        ...(hits + misses > 0 ? { hitRate: hits / (hits + misses) } : {}),
        ...(falseAlarms + correctRejections > 0 ? { falseAlarmRate: falseAlarms / (falseAlarms + correctRejections) } : {}),
        ...(hits + misses > 0 && falseAlarms + correctRejections > 0 ? { bias: 'balanced' as const } : {}),
      },
      streak: counts
        ? { change: 'extended', days, longest: Math.max(days, this.base.streak.longest), ...(days === 3 || days === 7 ? { milestone: days } : {}) }
        : { change: 'not_counted', days: this.base.streak.days, longest: this.base.streak.longest },
      achievementsEarned: newly.map(achievement),
    }
  }

  /** addPracticePoolItem: one more scenario; ready once none are needed. */
  fill(): { status: number; body: unknown } {
    if (this.practice.status === 'out_of_practice') return { status: 409, body: { code: 'out_of_practice' } }
    if (this.practice.status === 'ready') return { status: 409, body: { code: 'conflict' } }
    const itemsNeeded = Math.max(0, this.practice.itemsNeeded - 1)
    const fillsAvailable = Math.max(0, this.practice.fillsAvailable - 1)
    this.practice = itemsNeeded === 0 ? { ...readyPractice, fillsAvailable } : { ...this.practice, itemsNeeded, fillsAvailable }
    return { status: 201, body: { itemsNeeded } }
  }

  reviewAnswer(itemId: string, verdict: Verdict): { status: number; body: unknown } {
    const item = this.reviews.find((candidate) => candidate.scenario.id === itemId)
    const planned = this.planned.find((candidate) => candidate.scenario.id === itemId)
    if (!item || !planned) return { status: 404, body: { code: 'not_found' } }
    const grade = graded(planned.stored, verdict)
    const left = this.base.today.reviewXpLeft
    const xpAwarded = grade.correct && left > 0 ? 5 : 0
    if (xpAwarded > 0) this.base = { ...this.base, today: { ...this.base.today, reviewXpLeft: left - 1 } }
    this.totalXp += xpAwarded
    if (grade.correct) this.reviews = this.reviews.filter((candidate) => candidate !== item)
    return { status: 200, body: { ...grade, xpAwarded, level: levelAt(this.totalXp), levelsGained: [] } }
  }

  /** The answer a planned item expects, for tests that play a round right or wrong on purpose. */
  answerOf(index: number): Verdict {
    return at(this.planned, index).stored.answer
  }

  route(route: Route): { status: number; body: unknown } | null {
    const request = route.request()
    const path = new URL(request.url()).pathname
    const method = request.method()
    const body: unknown = method === 'POST' ? request.postDataJSON() : null
    this.calls.push({ method, path, body })
    if (method === 'GET' && path === '/v1/me/progression') return { status: 200, body: this.progression() }
    if (method === 'GET' && path === '/v1/rounds/current') {
      return this.round ? { status: 200, body: this.round } : { status: 404, body: { code: 'not_found' } }
    }
    if (method === 'POST' && path === '/v1/rounds') return this.start((body as { roundId: string }).roundId)
    let match = /^\/v1\/rounds\/([^/]+)\/items\/([^/]+)\/answer$/.exec(path)
    if (method === 'POST' && match) return this.answer(group(match, 2), (body as { verdict: Verdict }).verdict)
    match = /^\/v1\/rounds\/([^/]+)\/completion$/.exec(path)
    if (method === 'POST' && match) {
      if (this.round?.id !== group(match, 1)) return { status: 404, body: { code: 'not_found' } }
      return { status: 200, body: this.close() }
    }
    if (method === 'POST' && path === '/v1/practice-pool/items') return this.fill()
    if (method === 'POST' && /^\/v1\/practice-pool\/items\/[^/]+\/audio$/.test(path)) return { status: 200, body: { url: POOL_AUDIO_URL, expiresInSeconds: 300 } }
    if (method === 'GET' && path === '/v1/me/reviews') return { status: 200, body: { items: this.reviews } }
    match = /^\/v1\/me\/reviews\/([^/]+)\/answer$/.exec(path)
    if (method === 'POST' && match) return this.reviewAnswer(group(match, 1), (body as { verdict: Verdict }).verdict)
    return null
  }
}
