import type { AttemptResult, ScenarioType } from '../../api/types.ts'

/** Where the visitor is in one channel of the demo. */
export type ChannelProgress = {
  index: number
  /** Results by scenario id, so a late response can only ever land on the scenario it graded. */
  results: Record<string, AttemptResult>
  finished: boolean
  /** Bumped on every restart, so an answer sent before it cannot count in the new run. */
  round: number
}

export type DemoState = Record<ScenarioType, ChannelProgress>

export type DemoAction =
  | { type: 'answered'; channel: ScenarioType; scenarioId: string; round: number; result: AttemptResult }
  | { type: 'next'; channel: ScenarioType; total: number }
  | { type: 'restart'; channel: ScenarioType }

const fresh = (round = 0): ChannelProgress => ({ index: 0, results: {}, finished: false, round })

export const initialDemoState: DemoState = { email: fresh(), voice: fresh(), web: fresh() }

export function demoReducer(state: DemoState, action: DemoAction): DemoState {
  const progress = state[action.channel]
  switch (action.type) {
    case 'answered': {
      // A response from before a restart, or a repeat answer to a scenario already graded, changes nothing.
      if (action.round !== progress.round || action.scenarioId in progress.results) return state
      return {
        ...state,
        [action.channel]: { ...progress, results: { ...progress.results, [action.scenarioId]: action.result } },
      }
    }
    case 'next': {
      const last = progress.index >= action.total - 1
      return {
        ...state,
        [action.channel]: last ? { ...progress, finished: true } : { ...progress, index: progress.index + 1 },
      }
    }
    case 'restart':
      return { ...state, [action.channel]: fresh(progress.round + 1) }
  }
}

export function score(progress: ChannelProgress): number {
  return Object.values(progress.results).filter((result) => result.correct).length
}
