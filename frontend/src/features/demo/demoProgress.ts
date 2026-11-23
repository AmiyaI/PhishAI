import type { AttemptResult, ScenarioType } from '../../api/types.ts'

/** Where the visitor is in one channel of the demo. */
export type ChannelProgress = {
  index: number
  /** Results by scenario position. results[index] is set while its feedback is showing. */
  results: AttemptResult[]
  finished: boolean
}

export type DemoState = Record<ScenarioType, ChannelProgress>

export type DemoAction =
  | { type: 'answered'; channel: ScenarioType; result: AttemptResult }
  | { type: 'next'; channel: ScenarioType; total: number }
  | { type: 'restart'; channel: ScenarioType }

const fresh = (): ChannelProgress => ({ index: 0, results: [], finished: false })

export const initialDemoState: DemoState = { email: fresh(), voice: fresh(), web: fresh() }

export function demoReducer(state: DemoState, action: DemoAction): DemoState {
  const progress = state[action.channel]
  switch (action.type) {
    case 'answered': {
      const results = [...progress.results]
      results[progress.index] = action.result
      return { ...state, [action.channel]: { ...progress, results } }
    }
    case 'next': {
      const last = progress.index >= action.total - 1
      return {
        ...state,
        [action.channel]: last ? { ...progress, finished: true } : { ...progress, index: progress.index + 1 },
      }
    }
    case 'restart':
      return { ...state, [action.channel]: fresh() }
  }
}

export function score(progress: ChannelProgress): number {
  return progress.results.filter((result) => result.correct).length
}
