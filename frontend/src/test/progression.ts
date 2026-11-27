// Contract shaped progression data for tests: rounds, graded answers, summaries, the
// learner's progression, practice states, reviews. Every value here is checked against
// api/openapi.yaml by src/api/contract.test.ts, so tests render what the API can send.
// Numbers follow docs/progression.md: 10, 15 or 20 XP a right answer by tier, a 10 XP round
// bonus and 10 more for the first round of the day, levels from 80 + 20(n - 1).
import type {
  Achievement,
  AchievementId,
  LevelProgress,
  OpenRound,
  Practice,
  Progression,
  ReviewItem,
  ReviewResult,
  Round,
  RoundAnswerResult,
  RoundItem,
  RoundSummary,
  Scenario,
  Verdict,
} from '../api/types.ts'
import { levelStart, levelStep, titleFor } from '../progression/levels.ts'
import { adp, chase, emailScenario, voiceScenario, webScenario } from './fixtures.ts'

export const ROUND_ID = 'round-7c1e2f4a-0b9d-4c55-9e1a-3f6d8a2b4c10'
/** The test round opened 4 minutes before the tests began, so it has 26 minutes left while they run. */
export const OPENED_AT = new Date(Math.floor(Date.now() / 1000) * 1000 - 4 * 60_000).toISOString()
export const EXPIRES_AT = new Date(Date.parse(OPENED_AT) + 30 * 60_000).toISOString()
export const TIME_ZONE = 'America/New_York'

/** The level a total XP is at, exactly as the API reports it (levels.py). */
export function levelAt(totalXp: number): LevelProgress {
  let level = 1
  while (level < 20 && totalXp >= levelStart(level + 1)) level++
  const into = totalXp - levelStart(level)
  if (level === 20) return { level, title: titleFor(level), totalXp, xpIntoLevel: into, fraction: 1 }
  const step = levelStep(level)
  return { level, title: titleFor(level), totalXp, xpIntoLevel: into, xpForNextLevel: step, xpToNextLevel: step - into, fraction: into / step }
}

/** `difficulty` stands in for the scenario's when the round serves it without one (contract 1.9.0, an item not answered yet). */
type Planned = { scenario: Scenario; answer: Verdict; redFlags: RoundAnswerResult['redFlags']; explanation: string; difficulty?: number }

const phishingEmail: Planned = {
  scenario: { ...emailScenario, id: 'pool-email-0001' },
  answer: 'phishing',
  redFlags: [
    { category: 'lookalike_domain', evidence: 'chase-secure-signin.test' },
    { category: 'urgency_or_threat', evidence: 'within 24 hours or your account will be suspended' },
  ],
  explanation: 'The sender domain is not the bank, and the message threatens suspension to rush you.',
}

const genuineEmail: Planned = {
  scenario: {
    ...emailScenario,
    id: 'pool-email-0002',
    difficulty: 1,
    content: {
      fromName: 'Chase',
      fromAddress: 'no.reply.alerts@chase.com',
      subject: 'Your statement is ready',
      body: 'Your November statement is ready. Sign in to the Chase app or chase.com to view it.\nWe will never ask for your password by email.',
    },
  },
  answer: 'legitimate',
  redFlags: [],
  explanation: 'The address is the bank’s own domain, and the message sends you to the app you already use instead of a link.',
}

const phishingCall: Planned = {
  scenario: { ...voiceScenario, id: 'pool-voice-0001' },
  answer: 'phishing',
  redFlags: [{ category: 'code_request', evidence: 'the six digit code we just texted you' }],
  explanation: 'A real fraud team never asks you to read back a one-time code. The code is what lets someone into your account.',
}

const genuineCall: Planned = {
  scenario: {
    ...voiceScenario,
    id: 'pool-voice-0002',
    difficulty: 1,
    content: {
      callerId: '+1 555 0142',
      claimedIdentity: 'Card services, Chase',
      transcript: 'Hi, this is Sam from Chase card services, calling back about the card you reported lost this morning. Your new card is on its way. You do not need to do anything, and we will never ask you for a code or your PIN.',
    },
  },
  answer: 'legitimate',
  redFlags: [],
  explanation: 'The call follows up on something you started, asks for nothing and tells you what it will never ask for.',
}

const phishingWeb: Planned = {
  scenario: { ...webScenario, id: 'pool-web-0001' },
  answer: 'phishing',
  redFlags: [
    { category: 'lookalike_domain', evidence: 'adp.com.payroll-session.test' },
    { category: 'credential_request', evidence: 'Password' },
  ],
  explanation: 'The address only starts with adp.com. The real site is the part just before the first single slash.',
}

const genuineWeb: Planned = {
  scenario: {
    ...webScenario,
    id: 'pool-web-0002',
    difficulty: 1,
    content: {
      url: 'https://online.adp.com/signin',
      pageTitle: 'ADP sign in',
      brandName: 'ADP',
      formFields: ['User ID', 'Password'],
      submitLabel: 'Next',
    },
  },
  answer: 'legitimate',
  redFlags: [],
  explanation: 'The address is ADP’s own domain over https, and you opened it yourself.',
}

const phishingEmail2: Planned = {
  scenario: {
    ...emailScenario,
    id: 'pool-email-0003',
    organization: adp,
    difficulty: 3,
    content: {
      fromName: 'ADP Payroll',
      fromAddress: 'payroll@adp-employee-update.test',
      subject: 'Action needed: confirm your direct deposit',
      body: 'We could not process your next payment.\nConfirm your bank details today to avoid a delay.',
      linkText: 'Confirm details',
      linkUrl: 'https://adp-employee-update.test/deposit',
    },
  },
  answer: 'phishing',
  redFlags: [
    { category: 'sender_mismatch', evidence: 'adp-employee-update.test' },
    { category: 'personal_information_request', evidence: 'Confirm your bank details today' },
  ],
  explanation: 'Payroll changes are made in the portal you already use, never through a link in an email from another domain.',
}

const genuineEmail2: Planned = {
  scenario: {
    ...emailScenario,
    id: 'pool-email-0004',
    organization: chase,
    difficulty: 2,
    content: {
      fromName: 'Chase',
      fromAddress: 'alerts@chase.com',
      subject: 'You set up a new payee',
      body: 'You added a new payee in the Chase app today.\nIf this was not you, call the number on the back of your card.',
    },
  },
  answer: 'legitimate',
  redFlags: [],
  explanation: 'It reports something you did, from the bank’s own domain, and points you to the number on your card.',
}

/** The eight items of the test round, in order: four phishing and four legitimate across the channels. */
export const PLANNED: readonly Planned[] = [phishingEmail, genuineCall, phishingWeb, genuineEmail, phishingCall, genuineWeb, phishingEmail2, genuineEmail2]

/** The first planned item: phishing, by email, tier 1. */
export const FIRST_PLANNED: Planned = phishingEmail

/** XP a right answer pays for a scenario's difficulty (tier 1, 2 or 3: 10, 15, 20). */
export function tierXp(difficulty: number): number {
  return difficulty <= 2 ? 10 : difficulty === 3 ? 15 : 20
}

/** A planned item's difficulty: every test item has one, as the API stores it, on the item or on its scenario. */
export function plannedDifficulty(planned: { scenario: { difficulty?: number }; difficulty?: number }): number {
  const difficulty = planned.difficulty ?? planned.scenario.difficulty
  if (difficulty === undefined) throw new Error('a planned test item has a difficulty')
  return difficulty
}

/** What answerRoundItem returns for a verdict on a planned item, given the learner's XP before it. */
export function gradedAnswer(planned: Planned, verdict: Verdict, xpBefore: number, { withLevel = true } = {}): RoundAnswerResult {
  const correct = verdict === planned.answer
  const difficulty = plannedDifficulty(planned)
  const xpAwarded = correct ? tierXp(difficulty) : 0
  const base = { verdict, correct, answer: planned.answer, redFlags: planned.redFlags, explanation: planned.explanation, xpAwarded, difficulty }
  if (!withLevel) return base
  const before = levelAt(xpBefore).level
  const after = levelAt(xpBefore + xpAwarded)
  const gained = Array.from({ length: after.level - before }, (_, index) => before + index + 1)
  return { ...base, level: after, levelsGained: gained }
}

/** A round as getCurrentRound returns it, with the first `answered` items answered as given (all correct by default). */
export function roundWith({
  answered = 0,
  verdicts,
  status = 'open',
  items = PLANNED,
}: { answered?: number; verdicts?: readonly Verdict[]; status?: Round['status']; items?: readonly Planned[] } = {}): Round {
  return {
    id: ROUND_ID,
    status,
    openedAt: OPENED_AT,
    expiresAt: EXPIRES_AT,
    timeZone: TIME_ZONE,
    items: items.map((planned, index): RoundItem => {
      if (index >= answered) return { scenario: planned.scenario }
      const verdict = verdicts?.[index] ?? planned.answer
      return { scenario: planned.scenario, result: gradedAnswer(planned, verdict, 0, { withLevel: false }) }
    }),
  }
}

export const openRound: OpenRound = { id: ROUND_ID, status: 'open', openedAt: OPENED_AT, expiresAt: EXPIRES_AT, itemCount: 8, answered: 3 }

export const readyPractice: Practice = { status: 'ready', itemsNeeded: 0, fillsAvailable: 4, freshRoundsLeft: 17 }
export const preparingPractice: Practice = { status: 'preparing', itemsNeeded: 3, fillsAvailable: 4, freshRoundsLeft: 17 }
export const noFillsPractice: Practice = { status: 'preparing', itemsNeeded: 3, fillsAvailable: 0, freshRoundsLeft: 17 }
export const outOfPractice: Practice = { status: 'out_of_practice', itemsNeeded: 0, fillsAvailable: 4, freshRoundsLeft: 0 }

const CATALOG: readonly Omit<Achievement, 'earned'>[] = [
  { id: 'first_catch', name: 'First catch', criterion: 'Identify a phishing message correctly.' },
  { id: 'clean_round', name: 'Clean round', criterion: 'Answer every item in a full round correctly.' },
  { id: 'steady', name: 'Steady', criterion: 'Keep a 3 day streak.' },
  { id: 'week', name: 'Week', criterion: 'Keep a 7 day streak.' },
  { id: 'month', name: 'Month', criterion: 'Keep a 30 day streak.' },
  { id: 'level_head', name: 'Level head', criterion: 'Correctly identify 5 hard legitimate messages in a row.' },
  { id: 'no_overreach', name: 'No overreach', criterion: 'Finish a round with at least 3 legitimate messages and no false alarms, catching most of the phishing.' },
  { id: 'triple_channel', name: 'Triple channel', criterion: 'Make 5 correct calls in each channel: email, voice and web.' },
  { id: 'domain_eye', name: 'Domain eye', criterion: 'Catch 9 in 10 recent lookalike domains while clearing 8 in 10 recent legitimate ones.' },
  { id: 'cool_under_pressure', name: 'Cool under pressure', criterion: 'Catch 9 in 10 recent urgent or threatening messages while clearing 8 in 10 recent legitimate ones.' },
  { id: 'credential_guard', name: 'Credential guard', criterion: 'Catch 9 in 10 recent requests for credentials while clearing 8 in 10 recent legitimate ones.' },
  { id: 'sender_check', name: 'Sender check', criterion: 'Catch 9 in 10 recent sender mismatches while clearing 8 in 10 recent legitimate ones.' },
  { id: 'comeback', name: 'Comeback', criterion: 'Master a red flag category that was once one of your weakest.' },
  { id: 'reporter', name: 'Reporter', criterion: 'Check 5 real messages with the analyzer.' },
  { id: 'certificate_earned', name: 'Certificate earned', criterion: 'Pass a certificate assessment.' },
]

/** The catalog as getProgression returns it: earned ones marked, Comeback (hidden) only once earned. */
export function achievements(earned: readonly AchievementId[] = []): Achievement[] {
  return CATALOG.filter((entry) => entry.id !== 'comeback' || earned.includes('comeback')).map((entry) => ({ ...entry, earned: earned.includes(entry.id) }))
}

export function achievement(id: AchievementId): Achievement {
  const entry = CATALOG.find((candidate) => candidate.id === id)
  if (!entry) throw new Error(`No achievement ${id}`)
  return { ...entry, earned: true }
}

const MODULE_NAMES = { email: 'Email', voice: 'Phone calls', web: 'Sign-in pages' } as const

/**
 * The three module scores (contract 1.7.0) of a learner with no answer counted in a module
 * yet, as getProgression sends them. The site does not show modules yet, so the learners
 * below carry these whatever they have played.
 */
export const untestedModules: Progression['modules'] = (['email', 'voice', 'web'] as const).map((module) => ({
  module,
  name: MODULE_NAMES[module],
  status: 'not_shown',
  passMark: 80,
  answersToShow: 8,
  record: { phishing: [], genuine: [] },
  history: { phishingAnswered: 0, phishingCaught: 0, genuineAnswered: 0, genuineFlagged: 0 },
  historyBarMet: false,
  capped: false,
  capReasons: ['record_not_full', 'harder_items_needed', 'history_below_bar'],
  missing: { phishingAnswers: 8, genuineAnswers: 8, phishingMistakes: 0, genuineMistakes: 0, harderPhishing: 2, harderGenuine: 2 },
  openFixIts: 0,
  rulesVersion: 1,
}))

/** No open fix-it. */
export const noFixIts: Progression['fixIts'] = { open: 0, seeWhy: 0, ready: 0 }

/** A learner who has never played: level 1, no streak, nothing earned. */
export const newLearner: Progression = {
  totalXp: 0,
  level: levelAt(0),
  practice: readyPractice,
  streak: { days: 0, longest: 0, status: 'not_started', freezeAvailableThisWeek: true },
  achievements: achievements(),
  byChannel: { email: { answered: 0, correct: 0 }, voice: { answered: 0, correct: 0 }, web: { answered: 0, correct: 0 } },
  byCategory: [],
  calibration: { hits: 0, misses: 0, falseAlarms: 0, correctRejections: 0 },
  today: { reviewXpLeft: 3, analysisXpLeft: 2 },
  timeZone: TIME_ZONE,
  modules: untestedModules,
  fixIts: noFixIts,
}

/** A learner a few days in: level 3, a 4 day streak due today, a few achievements, a cautious lean. */
export const regularLearner: Progression = {
  totalXp: 262,
  level: levelAt(262),
  practice: readyPractice,
  streak: { days: 4, longest: 6, status: 'due_today', freezeAvailableThisWeek: true },
  achievements: achievements(['first_catch', 'steady', 'no_overreach']),
  byChannel: { email: { answered: 14, correct: 12 }, voice: { answered: 9, correct: 6 }, web: { answered: 9, correct: 8 } },
  byCategory: [
    { category: 'code_request', seen: 5, caught: 2 },
    { category: 'lookalike_domain', seen: 9, caught: 6 },
    { category: 'urgency_or_threat', seen: 11, caught: 10 },
    { category: 'credential_request', seen: 6, caught: 6 },
  ],
  calibration: { hits: 15, misses: 2, falseAlarms: 4, correctRejections: 11, hitRate: 15 / 17, falseAlarmRate: 4 / 15, bias: 'cautious' },
  today: { reviewXpLeft: 3, analysisXpLeft: 2 },
  timeZone: TIME_ZONE,
  modules: untestedModules,
  fixIts: noFixIts,
}

/** The summary of the test round answered all right, as the learner's first round of the day. */
export function summaryOf({
  xpBefore = 0,
  right = 8,
  status = 'counts',
  streak = { change: 'extended', days: 1, longest: 1 },
  earned = ['first_catch', 'clean_round'],
  calibration,
}: {
  xpBefore?: number
  right?: number
  status?: RoundSummary['status']
  streak?: RoundSummary['streak']
  earned?: readonly AchievementId[]
  /** The round's calibration in place of the one the planned items give, for a round that held one kind of message only. */
  calibration?: RoundSummary['calibration']
} = {}): RoundSummary {
  const answers = PLANNED.slice(0, right).reduce((total, planned) => total + tierXp(plannedDifficulty(planned)), 0)
  const counts = status === 'counts'
  const completionBonus = counts ? 10 : 0
  const firstRoundBonus = counts && streak.change !== 'already_counted' ? 10 : 0
  const total = answers + completionBonus + firstRoundBonus
  const before = levelAt(xpBefore).level
  const level = levelAt(xpBefore + total)
  const wrong = PLANNED.slice(right)
  return {
    roundId: ROUND_ID,
    status,
    closedAt: '2026-11-24T14:03:12.000Z',
    xp: { answers, completionBonus, firstRoundBonus, total },
    totalXp: xpBefore + total,
    level,
    levelsGained: Array.from({ length: level.level - before }, (_, index) => before + index + 1),
    calibration: calibration ?? {
      hits: PLANNED.slice(0, right).filter((planned) => planned.answer === 'phishing').length,
      misses: wrong.filter((planned) => planned.answer === 'phishing').length,
      falseAlarms: wrong.filter((planned) => planned.answer === 'legitimate').length,
      correctRejections: PLANNED.slice(0, right).filter((planned) => planned.answer === 'legitimate').length,
      hitRate: PLANNED.slice(0, right).filter((planned) => planned.answer === 'phishing').length / 4,
      falseAlarmRate: wrong.filter((planned) => planned.answer === 'legitimate').length / 4,
      bias: 'balanced',
    },
    streak: counts ? streak : { change: 'not_counted', days: streak.days, longest: streak.longest },
    achievementsEarned: counts ? earned.map(achievement) : [],
  }
}

/** Two past misses to review, newest first. */
export const reviewItems: ReviewItem[] = [
  { scenario: { ...phishingCall.scenario, id: 'pool-voice-0009' }, missedAt: '2026-11-23T18:12:40.000Z' },
  { scenario: { ...phishingWeb.scenario, id: 'pool-web-0009' }, missedAt: '2026-11-22T09:41:05.000Z' },
]

/** What answerReviewItem returns: 5 XP for a right review while the day's 3 last. */
export function reviewResult(planned: 'call' | 'web', verdict: Verdict, { xpBefore = 262, paid = true } = {}): ReviewResult {
  const source = planned === 'call' ? phishingCall : phishingWeb
  const correct = verdict === source.answer
  const xpAwarded = correct && paid ? 5 : 0
  return {
    verdict,
    correct,
    answer: source.answer,
    redFlags: source.redFlags,
    explanation: source.explanation,
    xpAwarded,
    level: levelAt(xpBefore + xpAwarded),
    levelsGained: [],
  }
}

/** An answer that crosses into level 4: a regular learner 5 XP short of it answering the first item right. */
export const withLevelUp: RoundAnswerResult = gradedAnswer(phishingEmail, 'phishing', levelStart(4) - 5)

/** An answer as a round's items carry it (getCurrentRound): the result without the level, which only the answer response has. */
export function asItemResult({ verdict, correct, answer, redFlags, explanation, xpAwarded, difficulty }: RoundAnswerResult): RoundAnswerResult {
  return { verdict, correct, answer, redFlags, explanation, xpAwarded, ...(difficulty === undefined ? {} : { difficulty }) }
}
