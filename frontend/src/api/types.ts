import type { components, operations } from './schema.d.ts'

type Schemas = components['schemas']

export type ScenarioType = Schemas['ScenarioType']
export type Verdict = Schemas['Verdict']
export type IndicatorCategory = Schemas['IndicatorCategory']
export type Scenario = Schemas['Scenario']
export type EmailScenario = Schemas['EmailScenario']
export type VoiceScenario = Schemas['VoiceScenario']
export type WebScenario = Schemas['WebScenario']
export type EmailContent = Schemas['EmailContent']
export type VoiceContent = Schemas['VoiceContent']
export type WebContent = Schemas['WebContent']
export type RedFlag = Schemas['RedFlag']
export type AttemptResult = Schemas['AttemptResult']
export type Progress = Schemas['Progress']
export type Analysis = Schemas['Analysis']
export type Problem = Schemas['Problem']
export type ProblemCode = Problem['code']
export type GatewayError = Schemas['GatewayError']
export type ScenarioAudio = operations['createScenarioAudio']['responses'][200]['content']['application/json']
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
}

export function isProblemCode(value: unknown): value is ProblemCode {
  return typeof value === 'string' && Object.hasOwn(PROBLEM_CODE_SET, value)
}

/** The `type` URN the contract pairs with each problem code. */
export function problemType(code: ProblemCode): string {
  return `urn:phishai:problem:${code}`
}
