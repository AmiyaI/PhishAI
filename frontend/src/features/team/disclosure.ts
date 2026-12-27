import type { TeamDisclosureVersion, TeamMemberRecord } from '../../api/types.ts'

/**
 * What a team's managers will and will not see, as a person reads it before joining and on
 * their team page after. The version is stored with their membership, so it is always known
 * what each of them was told.
 *
 * The text of a version is never edited in a way that changes its meaning: a manager seeing one
 * thing more is a new version, added to the contract first (TeamDisclosureVersion).
 * scripts/team-disclosure.test.ts holds `covers` to the fields a report has about a person, so a
 * field cannot be added to the report without a line here.
 */
type Line = { text: string; covers: readonly (keyof TeamMemberRecord)[] }

export type Disclosure = {
  version: TeamDisclosureVersion
  sees: readonly Line[]
  neverSees: readonly string[]
  leaving: readonly string[]
}

export const DISCLOSURE: Disclosure = {
  version: '2026-12-27',
  sees: [
    { text: 'The name you type, and whether you are a manager.', covers: ['id', 'name', 'role'] },
    { text: 'The day you joined.', covers: ['joinedOn'] },
    { text: 'How many full practice rounds you have finished since joining, up to two years back.', covers: ['rounds'] },
    { text: 'The last day you finished one.', covers: ['lastActiveOn'] },
    { text: 'For each training they assign: whether you did it, and the day you did.', covers: ['training'] },
    { text: 'When you join or change your name, in the team’s activity log.', covers: [] },
    { text: 'One accuracy figure a month for the whole team together, and only for a month in which at least 5 people practised.', covers: [] },
  ],
  neverSees: [
    'Which messages you got right or wrong.',
    'Your own accuracy.',
    'Anything from before you joined.',
    'Your email address.',
    'Messages you check with the analyzer.',
    'Your XP, level, streak or achievements.',
  ],
  leaving: [
    'You can leave at any time. You disappear from the team’s reports at once, and your name from its activity log.',
    'A report someone printed or downloaded before that stays with them, and the team’s accuracy for a month that is over does not change.',
  ],
}
