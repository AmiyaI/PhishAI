// The demo's own messages, as a file of the site's, so a guide shows them in its built HTML with no request.
// examples.test.ts holds every one to the pool the API serves (backend/src/phishai/data/demo_scenarios.json).
import type { RedFlag, Scenario, Verdict } from '../../api/types.ts'
import type { PoolId } from './guide.ts'
import pool from './data/scenarios.json' with { type: 'json' }

type PoolItem = Scenario & { answer: Verdict; redFlags: RedFlag[]; explanation: string }

export type PoolExample = { scenario: Scenario; answer: Verdict; flags: readonly RedFlag[]; explanation: string }

export function poolExample(id: PoolId): PoolExample {
  const { answer, redFlags, explanation, ...scenario } = pool[id] as PoolItem
  return { scenario, answer, flags: redFlags, explanation }
}
