import { ArrowLeftIcon, PrinterIcon } from '@phosphor-icons/react'
import { useId } from 'react'
import { Link, useParams } from 'react-router'
import type { TeamTrainingStatus } from '../../api/types.ts'
import { PageHeader } from '../../layout/PageHeader.tsx'
import { ROUND_ITEMS } from '../../progression/rules.ts'
import { GONE, readErrors } from './errors.ts'
import { formatLongDay, formatDay, todayIn, trainingTitle } from './format.ts'
import { useMembership } from './membership.ts'
import { Empty, Facts, LoadError, Status, TeamSkeleton } from './parts.tsx'
import { useTeamReport } from './queries.ts'

const ERRORS = readErrors('The record did not load. Try again in a moment.')

type RecordOf = {
  id: string
  name: string
  team: string
  timeZone: string
  today: string
  joinedOn: string
  rounds: number
  lastActiveOn: string | undefined
  training: readonly { id: string; title: string; dueOn: string; status: TeamTrainingStatus; completedOn: string | undefined }[]
}

/** One person's dated record: what they finished and when. It carries no score and no conclusion. */
function CompletionRecord({ record, back }: { record: RecordOf; back: { to: string; label: string } }) {
  const practiceId = useId()
  const trainingId = useId()
  return (
    <>
      <Link to={back.to} className="btn btn-ghost btn-sm -mb-4 -ms-3 self-start print:hidden">
        <ArrowLeftIcon aria-hidden size={16} weight="bold" />
        {back.label}
      </Link>
      <PageHeader title={record.name} description={`Record of phishing awareness practice in ${record.team}, as of ${formatLongDay(record.today)}.`}>
        <button
          type="button"
          className="btn btn-primary btn-sm self-start print:hidden"
          onClick={() => {
            window.print()
          }}
        >
          <PrinterIcon aria-hidden size={18} weight="bold" />
          Print or save as PDF
        </button>
      </PageHeader>
      <div className="team-sheet flex flex-col gap-10 rounded-3xl bg-surface p-6 sm:p-8">
        <section aria-labelledby={practiceId} className="flex flex-col gap-6">
          <h2 id={practiceId} className="heading-6 sm:heading-5">
            Practice
          </h2>
          <Facts
            facts={[
              ['Joined the team', formatDay(record.joinedOn)],
              ['Rounds finished', record.rounds],
              ['Last active', record.lastActiveOn ? formatDay(record.lastActiveOn) : 'Not yet'],
              ['Record reference', record.id],
            ]}
          />
        </section>
        <section aria-labelledby={trainingId} className="flex flex-col gap-6 line-above pt-8">
          <h2 id={trainingId} className="heading-6 sm:heading-5">
            Assigned training
          </h2>
          {record.training.length === 0 ? (
            <Empty title="No training has been assigned">
              <p className="body-6 text-ink-muted">Rounds finished without an assignment are counted above.</p>
            </Empty>
          ) : (
            <ul className="flex flex-col divide-y divide-line line-above">
              {record.training.map((period) => (
                <li key={period.id} className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1 py-3">
                  <span className="body-3">
                    {period.title}, due {formatDay(period.dueOn)}
                  </span>
                  <Status status={period.status} completedOn={period.completedOn} />
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>
      <p className="caption-2 max-w-[680px] text-ink-muted">
        A round is {ROUND_ITEMS} practice messages: emails, phone calls and sign in pages. The person decides whether each is phishing, then sees why. A round counts once it is finished in full. The name was typed by the person and PhishAI does not check it. Days follow the time zone of {record.timeZone.replaceAll('_', ' ')}, and PhishAI keeps two years of rounds and trainings.
      </p>
    </>
  )
}

/** The reader's own record, which every person in a team can print, manager or not. */
export function MyRecordPage() {
  const { name: team, timeZone, me, training } = useMembership()
  return (
    <CompletionRecord
      back={{ to: '/app/team', label: 'Back to the team' }}
      record={{
        id: me.id,
        name: me.name,
        team,
        timeZone,
        today: todayIn(timeZone),
        joinedOn: me.joinedOn,
        rounds: me.rounds,
        lastActiveOn: me.lastActiveOn,
        training: training.map((period) => ({ id: period.periodId, title: trainingTitle(period), dueOn: period.dueOn, status: period.status, completedOn: period.completedOn })),
      }}
    />
  )
}

/** Any person's record, for managers. */
export function MemberRecordPage() {
  const { memberId } = useParams()
  const report = useTeamReport()
  if (!report.data && !report.isError) return <TeamSkeleton label="Loading the record" />
  const member = report.data?.members.find((candidate) => candidate.id === memberId)
  if (!report.data || !member) {
    return (
      <>
        <PageHeader title="Record" description={report.data ? GONE : 'One person’s practice, dated.'} />
        {!report.data && <LoadError error={report.error} copy={ERRORS} onRetry={() => void report.refetch()} />}
        <Link to="/app/team/people" className="btn btn-secondary btn-sm self-start">
          See the people in the team
        </Link>
      </>
    )
  }
  const { name: team, timeZone, today, training } = report.data
  return (
    <CompletionRecord
      back={{ to: '/app/team/report', label: 'Back to the report' }}
      record={{
        id: member.id,
        name: member.name,
        team,
        timeZone,
        today,
        joinedOn: member.joinedOn,
        rounds: member.rounds,
        lastActiveOn: member.lastActiveOn,
        training: member.training.flatMap((entry) => {
          const period = training.find((candidate) => candidate.id === entry.periodId)
          if (!period || entry.status === 'not_expected') return []
          return [{ id: period.id, title: trainingTitle(period), dueOn: period.dueOn, status: entry.status, completedOn: entry.completedOn }]
        }),
      }}
    />
  )
}
