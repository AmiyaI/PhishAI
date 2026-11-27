// A stateful stand in for the progression API, for end to end tests: one learner whose
// rounds, answers, XP, streak and reviews change as the site calls it, so a test can play a
// whole round, reload in the middle, or come back on "another device" and see the server's
// view. Items are the backend's shipped demo scenarios (real companies, real red flags),
// served under pool ids as rounds serve them. Every body has the contract's shape: the
// fixtures it starts from are checked by src/api/contract.test.ts, and the client checks
// every response at run time, so a wrong shape fails the test that receives it.
import type {
  Analysis,
  AchievementId,
  Practice,
  Problem,
  Progression,
  ReviewItem,
  Revisit,
  Round,
  RoundAnswerResult,
  RoundSummary,
  Scenario,
  ScenarioType,
  Verdict,
} from '../src/api/types.ts'
import { analysisWithXp } from '../src/test/fixtures.ts'
import { achievement, achievements, asItemResult, levelAt, newLearner, regularLearner, plannedDifficulty, readyPractice, tierXp } from '../src/test/progression.ts'
import { graded, served, type StoredScenario } from '../src/test/served.ts'

export type Planned = { stored: StoredScenario; scenario: Scenario }

/** One graded round answer, as progression's statistics count it. */
type Counted = { answer: Verdict; verdict: Verdict; channel: ScenarioType; categories: readonly string[] }

/** The calibration window: progression's lean is over the learner's last 40 round answers (api/openapi.yaml). */
const CALIBRATION_WINDOW = 40

/** Answers in signal detection terms, by the backend's rule (domain/progression/rounds.py, calibration_of_calls). */
function calibrationOf(calls: readonly Pick<Counted, 'answer' | 'verdict'>[]): Progression['calibration'] {
  const phishing = calls.filter((call) => call.answer === 'phishing')
  const legitimate = calls.filter((call) => call.answer === 'legitimate')
  const hits = phishing.filter((call) => call.verdict === 'phishing').length
  const falseAlarms = legitimate.filter((call) => call.verdict === 'phishing').length
  const misses = phishing.length - hits
  const correctRejections = legitimate.length - falseAlarms
  const calibration: Progression['calibration'] = { hits, misses, falseAlarms, correctRejections }
  if (phishing.length > 0) calibration.hitRate = hits / phishing.length
  if (legitimate.length > 0) calibration.falseAlarmRate = falseAlarms / legitimate.length
  if (phishing.length > 0 && legitimate.length > 0) {
    // Flags genuine messages more often than it misses phishing, or the reverse, by more than a third.
    const lean = falseAlarms / legitimate.length - misses / phishing.length
    calibration.bias = lean > 1 / 3 ? 'cautious' : lean < -1 / 3 ? 'trusting' : 'balanced'
  }
  return calibration
}

/** The answers a calibration counts, oldest first, as (true answer, verdict) pairs: for a fixture that only gives the counts. */
function callsOf({ hits, misses, falseAlarms, correctRejections }: Progression['calibration']): Pick<Counted, 'answer' | 'verdict'>[] {
  const repeat = (count: number, answer: Verdict, verdict: Verdict) => Array.from({ length: count }, () => ({ answer, verdict }))
  return [...repeat(hits, 'phishing', 'phishing'), ...repeat(misses, 'phishing', 'legitimate'), ...repeat(falseAlarms, 'legitimate', 'phishing'), ...repeat(correctRejections, 'legitimate', 'legitimate')]
}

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
export const ROUND_ITEMS = ['demo-email-01', 'demo-voice-04', 'demo-web-01', 'demo-email-04', 'demo-voice-01', 'demo-web-03', 'demo-email-02', 'demo-email-05']

/** Where a pooled call's recording is served in tests: the site's own demo clip. */
export const POOL_AUDIO_URL = '/voiceovers/demo-voice-01.mp3'

/** The same mix with hard items (difficulty 4 and 5) at 2, 3, 5 and 6: for the "Hard" tag after the answer and the hard catch. */
export const HARD_ROUND_ITEMS = ['demo-email-01', 'demo-voice-04', 'demo-email-03', 'demo-web-05', 'demo-voice-01', 'demo-voice-03', 'demo-web-04', 'demo-email-05']

export function plannedRound(shipped: readonly StoredScenario[], organizations: Parameters<typeof served>[1], ids: readonly string[] = ROUND_ITEMS): Planned[] {
  return ids.map((id) => {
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
  /** The first fills answer 503 with a Retry-After, as when another request is generating what the learner needs. */
  busyFills?: number
  /** Every item of the rounds served is a spaced revisit (contract 1.10.0): its graded result says so, as a round of revisits is all revisits. */
  revisits?: Revisit
}

/** What the fake answers: the status and body, with the problem's quota when the contract names one (a 503 carries its Retry-After in support.ts). */
export type Answer = { status: number; body: unknown; quota?: NonNullable<Problem['quota']> }

/** One request the site made, recorded as it arrived and before anything answered it. */
export type ApiCall = { method: string; path: string; body: unknown }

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
  /** Real rounds finished today (the first one earns the first round bonus). */
  rounds = 0
  /** Whether a round has already counted for today's streak. */
  countedToday: boolean
  busyFills: number
  /** Every round the learner was served, by id: a repeated start or answer finds it, open or closed. */
  readonly served = new Map<string, Round>()
  /** The summary recorded when each round closed: a repeated completion returns it. */
  readonly summaries = new Map<string, RoundSummary>()
  /** The graded answers as the answer endpoint returned them, for repeats of an answer. */
  readonly answers = new Map<string, RoundAnswerResult>()
  /** Correct reviews as answerReviewItem recorded them: a repeat returns the recorded result and pays nothing more. */
  readonly reviewed = new Map<string, Record<string, unknown>>()
  /** Every round answer graded here, oldest first: progression's accuracy and lean move with them. */
  readonly counted: Counted[] = []
  /** Every request the site made to the API, in order, including ones nothing here knows how to answer. */
  readonly calls: ApiCall[] = []
  /** Requests no route answers: a test that makes one fails (see mockApi). */
  readonly unrecognised: ApiCall[] = []
  /** What makes every served item a revisit, when the rounds are of revisits. */
  readonly revisit: Revisit | null

  constructor(planned: Planned[], setup: LearnerSetup = {}) {
    this.planned = planned
    this.base = setup.start === 'new' ? newLearner : regularLearner
    this.totalXp = setup.totalXp ?? this.base.totalXp
    this.practice = setup.practice ?? readyPractice
    this.busyFills = setup.busyFills ?? 0
    this.revisit = setup.revisits ?? null
    this.countedToday = this.base.streak.status === 'done_today'
    this.earned = new Set(setup.earned ?? this.base.achievements.filter((entry) => entry.earned).map((entry) => entry.id))
    this.reviews = this.planned
      .filter((planned) => planned.stored.answer === 'phishing')
      .slice(0, setup.reviews ?? 0)
      .map((planned, index) => ({ scenario: planned.scenario, missedAt: new Date(Date.now() - (index + 1) * 86_400_000).toISOString() }))
    if (setup.openAnswered !== undefined && setup.openAnswered !== null) {
      this.open(`round-e2e-${String(Date.now())}`)
      for (let index = 0; index < setup.openAnswered; index++) this.answer(this.round?.id ?? '', at(this.planned, index).scenario.id, at(this.planned, index).stored.answer)
      if (setup.expired && this.round) this.put({ ...this.round, status: 'expired', expiresAt: new Date(Date.now() - 60_000).toISOString() })
    }
  }

  /** Records a request as it arrives. */
  record(call: ApiCall) {
    this.calls.push(call)
  }

  /** Makes this the open round, keeping it findable by id. */
  private put(round: Round) {
    this.round = round
    this.served.set(round.id, round)
  }

  private open(id: string) {
    const opened = OPENED()
    this.xpAtOpen = this.totalXp
    this.put({
      id,
      status: 'open',
      openedAt: opened.toISOString(),
      expiresAt: new Date(opened.getTime() + 30 * 60_000).toISOString(),
      timeZone: 'America/New_York',
      items: this.planned.map(({ scenario }) => ({ scenario })),
    })
  }

  /** Accuracy by channel and by red flag category, and the lean, as the fixture began plus every answer since. */
  private statistics(): Pick<Progression, 'byChannel' | 'byCategory' | 'calibration'> {
    const byChannel = structuredClone(this.base.byChannel)
    const byCategory = new Map(this.base.byCategory.map((entry) => [entry.category, { ...entry }]))
    for (const call of this.counted) {
      byChannel[call.channel].answered += 1
      if (call.verdict === call.answer) byChannel[call.channel].correct += 1
      // Phishing items only: a category counts the items carrying it that were seen, and caught.
      if (call.answer !== 'phishing') continue
      for (const category of call.categories) {
        const entry = byCategory.get(category) ?? { category, seen: 0, caught: 0 }
        entry.seen += 1
        if (call.verdict === 'phishing') entry.caught += 1
        byCategory.set(category, entry)
      }
    }
    // Weakest first.
    const categories = [...byCategory.values()].sort((a, b) => a.caught / a.seen - b.caught / b.seen)
    const calibration = calibrationOf([...callsOf(this.base.calibration), ...this.counted].slice(-CALIBRATION_WINDOW))
    return { byChannel, byCategory: categories, calibration }
  }

  progression(): Progression {
    const round = this.round
    return {
      ...this.base,
      ...this.statistics(),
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

  /** The round runs past its expiry on the server, while a page that has it open does not know yet. */
  expire() {
    if (this.round) this.put({ ...this.round, status: 'expired', expiresAt: new Date(Date.now() - 60_000).toISOString() })
  }

  /** startRound: closes any open round, then serves the planned items (or says why it cannot). */
  start(id: string): Answer {
    // Safe to retry: an id the learner already used returns that round, whatever became of it, and changes nothing.
    const known = this.served.get(id)
    if (known) return { status: 200, body: { round: known } }
    if (this.practice.status === 'preparing') return { status: 409, body: { code: 'pool_exhausted', practice: this.practice } }
    if (this.practice.status === 'out_of_practice') return { status: 409, body: { code: 'out_of_practice', practice: this.practice } }
    const closed = this.round ? this.close() : undefined
    this.open(id)
    // The round used up what the pool had for this learner: the next start may find nothing new left.
    const left = Math.max(0, this.practice.freshRoundsLeft - 1)
    this.practice = left === 0 ? { ...this.practice, status: 'out_of_practice', itemsNeeded: 0, freshRoundsLeft: 0 } : { ...this.practice, freshRoundsLeft: left }
    return { status: 201, body: { round: this.round, ...(closed ? { closedRound: closed } : {}) } }
  }

  /** answerRoundItem: the first verdict per item is recorded and paid; a repeat returns it, also after the round closed. */
  answer(roundId: string, itemId: string, verdict: Verdict): Answer {
    const round = this.served.get(roundId)
    const index = round?.items.findIndex((item) => item.scenario.id === itemId) ?? -1
    if (round === undefined || index === -1) return { status: 404, body: { code: 'not_found' } }
    const recorded = this.answers.get(`${roundId}/${itemId}`)
    if (recorded) return { status: 200, body: { ...recorded, level: levelAt(this.totalXp), levelsGained: [] } }
    // Expired or closed before this item was answered: nothing is recorded.
    if (round.status !== 'open' || Date.now() >= Date.parse(round.expiresAt)) return { status: 409, body: { code: 'conflict' } }
    const planned = at(this.planned, index)
    const grade = graded(planned.stored, verdict)
    const difficulty = plannedDifficulty(planned)
    const xpAwarded = grade.correct ? tierXp(difficulty) : 0
    const before = levelAt(this.totalXp).level
    this.totalXp += xpAwarded
    const level = levelAt(this.totalXp)
    const result: RoundAnswerResult = {
      ...grade,
      xpAwarded,
      difficulty,
      level,
      levelsGained: Array.from({ length: level.level - before }, (_, at) => before + at + 1),
      ...(this.revisit ? { revisit: this.revisit } : {}),
    }
    this.answers.set(`${roundId}/${itemId}`, result)
    this.counted.push({ answer: planned.stored.answer, verdict, channel: planned.scenario.type, categories: [...new Set(planned.stored.redFlags.map((flag) => flag.category))] })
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
    // Every item answered counts whenever the completion arrives: the answers were all taken before the expiry.
    const counts = all
    // The streak counts one round a day; the first real round of the day pays 10 more.
    const first = counts && !this.countedToday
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
    const days = this.base.streak.days + (first ? 1 : 0)
    const longest = Math.max(days, this.base.streak.longest)
    if (counts) this.rounds += 1
    if (first) {
      // What the next progression read must show: the streak moved and today counts.
      this.base = { ...this.base, streak: { ...this.base.streak, days, longest, status: 'done_today' } }
      this.countedToday = true
    }
    // Closed, but still findable by id: a repeated answer or completion gets the recorded outcome.
    this.served.set(round.id, { ...round, status: 'closed' })
    this.round = null
    const summary: RoundSummary = {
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
      streak: first
        ? { change: 'extended', days, longest, ...(days === 3 || days === 7 ? { milestone: days } : {}) }
        : { change: counts ? 'already_counted' : 'not_counted', days, longest },
      achievementsEarned: newly.map(achievement),
    }
    this.summaries.set(round.id, summary)
    return summary
  }

  /** completeRound: closes the open round now, or returns the summary recorded when it closed. */
  complete(roundId: string): Answer {
    if (this.round?.id === roundId) return { status: 200, body: this.close() }
    const recorded = this.summaries.get(roundId)
    return recorded ? { status: 200, body: recorded } : { status: 404, body: { code: 'not_found' } }
  }

  /** addPracticePoolItem: one more scenario; ready once none are needed. Refused as the contract says before anything is counted. */
  fill(): Answer {
    if (this.practice.status === 'out_of_practice') return { status: 409, body: { code: 'out_of_practice' } }
    if (this.practice.status === 'ready') return { status: 409, body: { code: 'conflict' } }
    // Today's limits allow no more fills, for this learner or for everyone.
    if (this.practice.fillsAvailable <= 0) return { status: 429, body: { code: 'quota_exceeded' }, quota: { kind: 'pool', scope: 'user' } }
    // Another request is generating what the learner needs.
    if (this.busyFills > 0) {
      this.busyFills -= 1
      return { status: 503, body: { code: 'service_unavailable' } }
    }
    const itemsNeeded = Math.max(0, this.practice.itemsNeeded - 1)
    const fillsAvailable = this.practice.fillsAvailable - 1
    this.practice = itemsNeeded === 0 ? { ...readyPractice, fillsAvailable, freshRoundsLeft: this.practice.freshRoundsLeft } : { ...this.practice, itemsNeeded, fillsAvailable }
    return { status: 201, body: { itemsNeeded } }
  }

  /** analyzeMessage: pays the day's first analyses, and the next progression read shows it. */
  analyze(): Analysis {
    const left = this.base.today.analysisXpLeft
    const xpAwarded = left > 0 ? 10 : 0
    const before = levelAt(this.totalXp).level
    this.totalXp += xpAwarded
    if (xpAwarded > 0) this.base = { ...this.base, today: { ...this.base.today, analysisXpLeft: left - 1 } }
    const level = levelAt(this.totalXp)
    return {
      ...analysisWithXp,
      progression: { xpAwarded, achievementsEarned: [], level, levelsGained: Array.from({ length: level.level - before }, (_, index) => before + index + 1) },
    }
  }

  /** answerReviewItem: a correct review is recorded once, and a repeat returns it and pays nothing more; a wrong one leaves the item to review again. */
  reviewAnswer(itemId: string, verdict: Verdict): Answer {
    const recorded = this.reviewed.get(itemId)
    if (recorded) return { status: 200, body: { ...recorded, level: levelAt(this.totalXp), levelsGained: [] } }
    const item = this.reviews.find((candidate) => candidate.scenario.id === itemId)
    const planned = this.planned.find((candidate) => candidate.scenario.id === itemId)
    if (!item || !planned) return { status: 404, body: { code: 'not_found' } }
    const grade = graded(planned.stored, verdict)
    const left = this.base.today.reviewXpLeft
    const xpAwarded = grade.correct && left > 0 ? 5 : 0
    if (xpAwarded > 0) this.base = { ...this.base, today: { ...this.base.today, reviewXpLeft: left - 1 } }
    this.totalXp += xpAwarded
    const result = { ...grade, xpAwarded, level: levelAt(this.totalXp), levelsGained: [] }
    if (grade.correct) {
      this.reviews = this.reviews.filter((candidate) => candidate !== item)
      this.reviewed.set(itemId, result)
    }
    return { status: 200, body: result }
  }

  /** The answer a planned item expects, for tests that play a round right or wrong on purpose. */
  answerOf(index: number): Verdict {
    return at(this.planned, index).stored.answer
  }

  /** The answer for a progression request, or null when this is not one the fake knows. */
  route(call: ApiCall): Answer | null {
    const { method, path, body } = call
    if (method === 'GET' && path === '/v1/me/progression') return { status: 200, body: this.progression() }
    if (method === 'GET' && path === '/v1/rounds/current') {
      return this.round ? { status: 200, body: this.round } : { status: 404, body: { code: 'not_found' } }
    }
    if (method === 'POST' && path === '/v1/rounds') return this.start((body as { roundId: string }).roundId)
    let match = /^\/v1\/rounds\/([^/]+)\/items\/([^/]+)\/answer$/.exec(path)
    if (method === 'POST' && match) return this.answer(group(match, 1), group(match, 2), (body as { verdict: Verdict }).verdict)
    match = /^\/v1\/rounds\/([^/]+)\/completion$/.exec(path)
    if (method === 'POST' && match) return this.complete(group(match, 1))
    if (method === 'POST' && path === '/v1/practice-pool/items') return this.fill()
    if (method === 'POST' && /^\/v1\/practice-pool\/items\/[^/]+\/audio$/.test(path)) return { status: 200, body: { url: POOL_AUDIO_URL, expiresInSeconds: 300 } }
    if (method === 'GET' && path === '/v1/me/reviews') return { status: 200, body: { items: this.reviews } }
    match = /^\/v1\/me\/reviews\/([^/]+)\/answer$/.exec(path)
    if (method === 'POST' && match) return this.reviewAnswer(group(match, 1), (body as { verdict: Verdict }).verdict)
    return null
  }
}
