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
  /** XP, level, streak, achievements, practice state and the open round's outline. */
  progression: (userId: string) => [ACCOUNT, userId, 'progression'] as const,
  /** The open round with its items (null when none is open). */
  currentRound: (userId: string) => [ACCOUNT, userId, 'current-round'] as const,
  /** Round items missed and not yet reviewed correctly. */
  reviews: (userId: string) => [ACCOUNT, userId, 'reviews'] as const,
  /** Everything about the account's team, for a change that touches several of the reads below. */
  allTeam: (userId: string) => [ACCOUNT, userId, 'team'] as const,
  /** The team the account is in, with its own part of it. */
  team: (userId: string) => [ACCOUNT, userId, 'team', 'mine'] as const,
  teamReport: (userId: string) => [ACCOUNT, userId, 'team', 'report'] as const,
  teamInvitations: (userId: string) => [ACCOUNT, userId, 'team', 'invitations'] as const,
  teamActivity: (userId: string) => [ACCOUNT, userId, 'team', 'activity'] as const,
}
