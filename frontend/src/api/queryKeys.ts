import type { ScenarioType } from './types.ts'

/**
 * Root of every cached query whose data belongs to one signed in account. Each
 * key carries the account's user id (the token's `sub`), so one account's data
 * can never answer another account's query, and AuthProvider drops the whole
 * root whenever the account changes or the session ends.
 */
const ACCOUNT = 'account'

export const queryKeys = {
  /** Public: the curated demo pool is the same for every visitor. */
  demoScenarios: (type: ScenarioType) => ['demo-scenarios', type] as const,
  /** Every query of every account, for clearing on a session change. */
  allAccounts: [ACCOUNT] as const,
  progress: (userId: string) => [ACCOUNT, userId, 'progress'] as const,
}
