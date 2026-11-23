import type { components, operations } from './schema.d.ts'

type Schemas = components['schemas']

export type ScenarioType = Schemas['ScenarioType']
export type Verdict = Schemas['Verdict']
export type IndicatorCategory = Schemas['IndicatorCategory']
export type Scenario = Schemas['Scenario']
export type EmailContent = Schemas['EmailContent']
export type VoiceContent = Schemas['VoiceContent']
export type WebContent = Schemas['WebContent']
export type RedFlag = Schemas['RedFlag']
export type AttemptResult = Schemas['AttemptResult']
export type Progress = Schemas['Progress']
export type TypeStats = Schemas['TypeStats']
export type Analysis = Schemas['Analysis']
export type AnalysisIndicator = Analysis['indicators'][number]
export type Problem = Schemas['Problem']
export type AnalysisRequest = operations['analyzeMessage']['requestBody']['content']['application/json']
export type AnalysisKind = AnalysisRequest['kind']

export const SCENARIO_TYPES = ['email', 'voice', 'web'] as const satisfies readonly ScenarioType[]
