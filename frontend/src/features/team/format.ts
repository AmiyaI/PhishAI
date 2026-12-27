import type { MyTraining, TeamActivityEntry, TeamMemberRecord, TeamRepeat, TeamRole, TeamTrainingPeriod, TeamTrainingStatus } from '../../api/types.ts'

type Person = Pick<TeamMemberRecord, 'id' | 'name' | 'joinedOn'>

/** Days arrive as calendar days of the team's time zone, so they are written as they are, in no zone of the reader's. */
const DAY = new Intl.DateTimeFormat('en-US', { year: 'numeric', month: 'short', day: 'numeric', timeZone: 'UTC' })
const LONG_DAY = new Intl.DateTimeFormat('en-US', { year: 'numeric', month: 'long', day: 'numeric', timeZone: 'UTC' })
const MONTH = new Intl.DateTimeFormat('en-US', { year: 'numeric', month: 'long', timeZone: 'UTC' })

function utcDay(day: string): Date {
  return new Date(`${day}T00:00:00Z`)
}

/** A date breaks across no line. */
function keep(date: string): string {
  return date.replaceAll(' ', '\u00a0')
}

export function formatDay(day: string): string {
  return keep(DAY.format(utcDay(day)))
}

export function formatLongDay(day: string): string {
  return keep(LONG_DAY.format(utcDay(day)))
}

export function formatMonth(month: string): string {
  return MONTH.format(utcDay(`${month}-01`))
}

/** An instant in the team's time zone; a zone this browser does not know reads as UTC, and says so. */
export function formatInstant(instant: string, timeZone: string): string {
  const options = { year: 'numeric', month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' } as const
  try {
    return new Intl.DateTimeFormat('en-US', { ...options, timeZone }).format(new Date(instant)).replace(' ', '\u00a0')
  } catch {
    return `${new Intl.DateTimeFormat('en-US', { ...options, timeZone: 'UTC' }).format(new Date(instant))} UTC`
  }
}

/** Today as the team counts it, YYYY-MM-DD. */
export function todayIn(timeZone: string, now = new Date()): string {
  const parts = (zone: string) => new Intl.DateTimeFormat('en-CA', { timeZone: zone, year: 'numeric', month: '2-digit', day: '2-digit' }).format(now)
  try {
    return parts(timeZone)
  } catch {
    return parts('UTC')
  }
}

export function addDays(day: string, days: number): string {
  const date = utcDay(day)
  date.setUTCDate(date.getUTCDate() + days)
  return date.toISOString().slice(0, 10)
}

/** How long is left until a due day, which still counts itself. */
export function timeLeft(today: string, dueOn: string): string {
  const days = Math.round((utcDay(dueOn).getTime() - utcDay(today).getTime()) / 86_400_000)
  if (days < 0) return 'past due'
  if (days === 0) return 'due today'
  return days === 1 ? '1 day left' : `${String(days)} days left`
}

/** Whether two typed names read as the same one. */
export function sameName(one: string, other: string): boolean {
  const plain = (name: string) => name.trim().normalize('NFKC').toLocaleLowerCase()
  return plain(one) === plain(other)
}

/** A person as a list names them: with the day they joined, when somebody else in the team has the same name. */
export function nameInTeam(member: Person, members: readonly Person[]): string {
  const taken = members.some((other) => other.id !== member.id && sameName(other.name, member.name))
  return taken ? `${member.name} (joined ${formatDay(member.joinedOn)})` : member.name
}

export function rounds(count: number): string {
  return count === 1 ? '1 round' : `${String(count)} rounds`
}

export function people(count: number): string {
  return count === 1 ? '1 person' : `${String(count)} people`
}

export const ROLE_LABELS: Record<TeamRole, string> = { owner: 'Owner', manager: 'Manager', member: 'Member' }

export const REPEAT_LABELS: Record<TeamRepeat, string> = { once: 'Once', monthly: 'Monthly', quarterly: 'Quarterly', yearly: 'Yearly' }

const EVERY: Record<Exclude<TeamRepeat, 'once'>, string> = { monthly: 'every month', quarterly: 'every 3 months', yearly: 'every year' }

export function trainingTitle({ rounds: count, repeat }: Pick<MyTraining | TeamTrainingPeriod, 'rounds' | 'repeat'>): string {
  return repeat === 'once' ? rounds(count) : `${rounds(count)} ${EVERY[repeat]}`
}

export const STATUS_LABELS: Record<TeamTrainingStatus, string> = {
  done: 'Done',
  done_late: 'Done late',
  to_do: 'To do',
  not_done: 'Not done',
  not_expected: 'Joined later',
}

/** A person's outcome for one training, as a sentence can end with it. */
export function statusWithDay(status: TeamTrainingStatus, completedOn: string | undefined): string {
  return completedOn ? `${STATUS_LABELS[status]} on ${formatDay(completedOn)}` : STATUS_LABELS[status]
}

/**
 * One line of the activity log. A name is absent once the person has left (the API keeps none). Whoever did anything
 * but join or change their own name was a manager then.
 */
export function activityLine(entry: TeamActivityEntry): string {
  const actor = entry.actor ?? 'A former manager'
  const subject = entry.subject ?? 'someone who has left'
  const training = entry.rounds ? rounds(entry.rounds) : 'training'
  switch (entry.kind) {
    case 'team_created':
      return `${actor} created the team`
    case 'team_renamed':
      return `${actor} renamed the team`
    case 'invitation_created':
      return `${actor} made an invitation link${entry.maxUses ? ` for ${people(entry.maxUses)}` : ''}`
    case 'invitation_revoked':
      return `${actor} withdrew an invitation link`
    case 'member_joined':
      return entry.actor ? `${entry.actor} joined` : 'Someone joined, and has since left'
    case 'member_renamed':
      return entry.actor ? `${entry.actor} changed their name` : 'Someone changed their name, and has since left'
    case 'member_left':
      return 'Someone left the team'
    case 'member_removed':
      return `${actor} removed someone from the team`
    case 'role_changed':
      return `${actor} made ${subject} a ${entry.role === 'manager' ? 'manager' : 'member'}`
    case 'ownership_transferred':
      return `${actor} handed the team over to ${subject}`
    case 'assignment_created':
      return `${actor} assigned ${training}${entry.dueOn ? `, due ${formatDay(entry.dueOn)}` : ''}${entry.repeat && entry.repeat !== 'once' ? `, ${REPEAT_LABELS[entry.repeat].toLowerCase()}` : ''}`
    case 'assignment_ended':
      return `${actor} ended the training of ${training}${entry.repeat && entry.repeat !== 'once' ? ` ${EVERY[entry.repeat]}` : ''}`
    default:
      // A kind added after this build (the contract's enum is open).
      return entry.actor ? `${entry.actor} changed the team` : 'Someone who has since left changed the team'
  }
}
