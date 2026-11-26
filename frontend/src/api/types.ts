import type { components, operations } from './schema.d.ts'

type Schemas = components['schemas']

export type ScenarioType = Schemas['ScenarioType']
export type Verdict = Schemas['Verdict']
/**
 * A red flag category as the API sends it. The contract's enum is open (x-open-enum): a
 * newer API may send a category this build does not know, so this is the known values or
 * any other string, and code that reads one must handle an unknown value.
 */
export type IndicatorCategory = Schemas['IndicatorCategory']
/** The categories this build knows, from the contract it was generated from. */
export type KnownIndicatorCategory = KnownValues<IndicatorCategory>
/** The literal members of an open enum's type, without the "any other string" member. */
export type KnownValues<T> = T extends string ? (string extends T ? never : T) : never
export type Scenario = Schemas['Scenario']
export type EmailScenario = Schemas['EmailScenario']
export type VoiceScenario = Schemas['VoiceScenario']
export type WebScenario = Schemas['WebScenario']
export type EmailContent = Schemas['EmailContent']
export type VoiceContent = Schemas['VoiceContent']
export type WebContent = Schemas['WebContent']
/** The company a scenario is about, the same for its phishing and legitimate scenarios. */
export type Organization = Schemas['Organization']
export type RedFlag = Schemas['RedFlag']
export type AttemptResult = Schemas['AttemptResult']
export type Analysis = Schemas['Analysis']
/** The XP and achievements an analysis earned; absent when the award could not be recorded. */
export type AnalysisProgression = NonNullable<Analysis['progression']>
export type Round = Schemas['Round']
export type RoundItem = Schemas['RoundItem']
export type RoundAnswerResult = Schemas['RoundAnswerResult']
export type Revisit = Schemas['Revisit']
export type RoundSummary = Schemas['RoundSummary']
export type RoundStatus = Schemas['RoundStatus']
export type RoundStart = Schemas['RoundStart']
export type StreakChange = RoundSummary['streak']['change']
export type LevelProgress = Schemas['LevelProgress']
export type Calibration = Schemas['Calibration']
export type CalibrationBias = NonNullable<Calibration['bias']>
export type Achievement = Schemas['Achievement']
export type AchievementId = Schemas['AchievementId']
export type Progression = Schemas['Progression']
export type ProgressionStreak = Progression['streak']
export type StreakStatus = ProgressionStreak['status']
export type ChannelAccuracy = Schemas['ChannelAccuracy']
export type CategoryAccuracy = Progression['byCategory'][number]
export type Practice = Schemas['Practice']
export type OpenRound = Schemas['OpenRound']
export type PoolFillResult = Schemas['PoolFillResult']
export type ReviewItem = Schemas['ReviewItem']
export type ReviewResult = Schemas['ReviewResult']
/** What every graded answer carries, from a demo attempt, a round item or a review. */
export type GradedAnswer = Pick<AttemptResult, 'verdict' | 'correct' | 'answer' | 'redFlags' | 'explanation'>
export type Problem = Schemas['Problem']
export type ProblemCode = Problem['code']
/** Which daily limit refused a call (Problem.quota, on quota_exceeded only). */
export type ProblemQuota = NonNullable<Problem['quota']>
export type QuotaKind = ProblemQuota['kind']
export type QuotaScope = ProblemQuota['scope']
export type GatewayError = Schemas['GatewayError']
export type ScenarioAudio = operations['createPoolItemAudio']['responses'][200]['content']['application/json']
export type AnalysisRequest = operations['analyzeMessage']['requestBody']['content']['application/json']
export type AnalysisKind = AnalysisRequest['kind']

export const SCENARIO_TYPES = ['email', 'voice', 'web'] as const satisfies readonly ScenarioType[]

// A Record keyed by the generated union, so adding a code to the contract fails
// the type check here until the client knows about it.
const PROBLEM_CODE_SET: Record<ProblemCode, true> = {
  validation_error: true,
  unauthenticated: true,
  not_found: true,
  conflict: true,
  content_blocked: true,
  quota_exceeded: true,
  upstream_error: true,
  internal_error: true,
  service_unavailable: true,
  pool_exhausted: true,
  out_of_practice: true,
  corrections_pending: true,
  attempt_out_of_step: true,
  open_round_mismatch: true,
}

// Records keyed by the generated unions, as for PROBLEM_CODE_SET.
const QUOTA_KIND_SET: Record<QuotaKind, true> = { model: true, audio: true, pool: true }
const QUOTA_SCOPE_SET: Record<QuotaScope, true> = { user: true, global: true }

export function isQuotaKind(value: unknown): value is QuotaKind {
  return typeof value === 'string' && Object.hasOwn(QUOTA_KIND_SET, value)
}

export function isQuotaScope(value: unknown): value is QuotaScope {
  return typeof value === 'string' && Object.hasOwn(QUOTA_SCOPE_SET, value)
}

/** Every problem code the contract defines. */
export const PROBLEM_CODES = Object.keys(PROBLEM_CODE_SET) as readonly ProblemCode[]

export function isProblemCode(value: unknown): value is ProblemCode {
  return typeof value === 'string' && Object.hasOwn(PROBLEM_CODE_SET, value)
}

/** The `type` URN the contract pairs with each problem code. */
export function problemType(code: ProblemCode): string {
  return `urn:phishai:problem:${code}`
}
