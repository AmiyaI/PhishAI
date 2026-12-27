import { DownloadSimpleIcon, PrinterIcon } from '@phosphor-icons/react'
import { useId, type ReactNode } from 'react'
import { Link } from 'react-router'
import type { TeamReport, TeamTrainingPeriod } from '../../api/types.ts'
import { Segments } from '../../components/TrainingProgress.tsx'
import { PageHeader } from '../../layout/PageHeader.tsx'
import { ROUND_ITEMS } from '../../progression/rules.ts'
import { readErrors } from './errors.ts'
import { ROLE_LABELS, formatDay, formatInstant, formatLongDay, formatMonth, nameInTeam, trainingTitle } from './format.ts'
import { Empty, Facts, LoadError, Status, TeamSkeleton } from './parts.tsx'
import { useTeamReport } from './queries.ts'
import { downloadCsv, reportCsv, reportFileName } from './reportFile.ts'

const ERRORS = readErrors('The report did not load. Try again in a moment.')

/** A part of the sheet the report is written on. */
function Part({ title, children }: { title: string; children: ReactNode }) {
  const id = useId()
  return (
    <section aria-labelledby={id} className="flex flex-col gap-6 line-above pt-8">
      <h2 id={id} className="heading-6 sm:heading-5">
        {title}
      </h2>
      {children}
    </section>
  )
}

const CELL = 'py-3 pe-4 text-start align-top last:pe-0'

function PeopleTable({ report }: { report: TeamReport }) {
  return (
    <>
      <p className="caption-2 text-ink-muted sm:hidden print:hidden">Swipe the table sideways to see every column.</p>
      {/* The table scrolls on its own on a narrow screen; the region can take focus, so the keyboard scrolls it too. */}
      {/* eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex */}
      <div role="region" aria-label="People, as a table" tabIndex={0} className="overflow-x-auto">
        <table className="w-full min-w-xl border-collapse body-6 wrap-normal">
          <thead>
            <tr className="caption-1 text-ink-muted">
              <th scope="col" className={CELL}>Person</th>
              <th scope="col" className={CELL}>Role</th>
              <th scope="col" className={CELL}>Joined</th>
              <th scope="col" className={CELL}>Rounds finished</th>
              <th scope="col" className={CELL}>Last active</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-line line-above">
            {report.members.map((member) => (
              <tr key={member.id}>
                <th scope="row" className={`${CELL} body-5 wrap-anywhere`}>
                  <Link to={`/app/team/report/${member.id}`} className="text-link print:no-underline">
                    {member.name}
                  </Link>
                </th>
                <td className={CELL}>{ROLE_LABELS[member.role]}</td>
                <td className={`${CELL} whitespace-nowrap tabular-nums`}>{formatDay(member.joinedOn)}</td>
                <td className={`${CELL} tabular-nums`}>{member.rounds}</td>
                <td className={`${CELL} whitespace-nowrap tabular-nums`}>{member.lastActiveOn ? formatDay(member.lastActiveOn) : 'Not yet'}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  )
}

function Period({ period, report }: { period: TeamTrainingPeriod; report: TeamReport }) {
  const records = report.members.flatMap((member) => {
    const record = member.training.find((candidate) => candidate.periodId === period.id)
    return record && record.status !== 'not_expected' ? [{ member, record }] : []
  })
  return (
    <li className="print-together flex flex-col gap-3">
      <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
        <h3 className="title-1">
          {trainingTitle(period)}, due {formatDay(period.dueOn)}
        </h3>
        <p className="body-3 tabular-nums">
          {period.done} of {period.expected} done
        </p>
      </div>
      <Segments done={period.done} of={period.expected} />
      <ul className="grid gap-x-8 sm:grid-cols-2">
        {records.map(({ member, record }) => (
          <li key={member.id} className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1 line-above py-2">
            <span className="body-3 min-w-0">{nameInTeam(member, report.members)}</span>
            <Status status={record.status} completedOn={record.completedOn} />
          </li>
        ))}
      </ul>
    </li>
  )
}

function AccuracySection({ report }: { report: TeamReport }) {
  const { months, minimumPeople } = report.accuracy
  return (
    <Part title="The team’s accuracy">
      <p className="max-w-prose body-6 text-ink-muted">
        How often people judged a message right the first time: the average of everyone who practised that month, each person counting the same. A month is shown once it is over, and only if at least {minimumPeople} people practised in it.
      </p>
      {months.length === 0 ? (
        <Empty title="No month is over yet">
          <p className="body-6 text-ink-muted">The first figure comes after the team’s first full month ends.</p>
        </Empty>
      ) : (
        <ul className="flex flex-col divide-y divide-line line-above">
          {months.map((month) => (
            <li key={month.month} className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1 py-3">
              <span className="body-5">{formatMonth(month.month)}</span>
              <span className="body-6 text-ink-muted tabular-nums">{month.percent === undefined ? `Fewer than ${String(minimumPeople)} people practised` : `${String(month.percent)}% right the first time`}</span>
            </li>
          ))}
        </ul>
      )}
    </Part>
  )
}

/** The team's report: on screen, printed, or as a file. It says what was done and when, and draws no conclusion from it. */
export function ReportPage() {
  const report = useTeamReport()
  if (!report.data && !report.isError) return <TeamSkeleton label="Loading the report" />
  if (!report.data) {
    return (
      <>
        <PageHeader title="Report" description="What the team has done, on one page." />
        <LoadError error={report.error} copy={ERRORS} onRetry={() => void report.refetch()} />
      </>
    )
  }
  const { data } = report
  return (
    <>
      <PageHeader title={`Phishing awareness training: ${data.name}`} description={`Practice done on PhishAI from ${formatLongDay(data.since)} to ${formatLongDay(data.today)}.`}>
        <div className="flex flex-wrap gap-2 print:hidden">
          <button
            type="button"
            className="btn btn-primary btn-sm"
            onClick={() => {
              window.print()
            }}
          >
            <PrinterIcon aria-hidden size={18} weight="bold" />
            Print or save as PDF
          </button>
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={() => {
              downloadCsv(reportFileName(data), reportCsv(data))
            }}
          >
            <DownloadSimpleIcon aria-hidden size={18} weight="bold" />
            Download as CSV
          </button>
        </div>
      </PageHeader>
      <div className="team-sheet flex flex-col gap-10 rounded-3xl bg-surface p-6 sm:p-8">
        <Facts
          facts={[
            ['People in the team', String(data.members.length)],
            ['Rounds finished', String(data.members.reduce((sum, member) => sum + member.rounds, 0))],
            ['Trainings assigned', String(data.training.length)],
            ['Report made', formatInstant(data.generatedAt, data.timeZone)],
          ]}
        />
        <Part title="Training">
          {data.training.length === 0 ? (
            <Empty title="No training has been assigned">
              <Link to="/app/team/training" className="btn btn-secondary btn-sm print:hidden">
                Assign training
              </Link>
            </Empty>
          ) : (
            <ul className="flex flex-col gap-8">
              {data.training.map((period) => (
                <Period key={period.id} period={period} report={data} />
              ))}
            </ul>
          )}
        </Part>
        <Part title="People">
          <PeopleTable report={data} />
        </Part>
        <AccuracySection report={data} />
        <Part title="About this report">
          <ul className="flex max-w-prose list-disc flex-col gap-1 ps-4 body-6 text-ink-muted">
            <li>A round is {ROUND_ITEMS} practice messages: emails, phone calls and sign in pages. The person decides whether each is phishing, then sees why. A round counts once it is finished in full.</li>
            <li>It lists the people in the team on the day it was made, and what they did since they joined. People who left are not in it.</li>
            <li>Names are typed by the people themselves. PhishAI does not check them.</li>
            <li>Days follow the time zone of {data.timeZone.replaceAll('_', ' ')}. PhishAI keeps two years of rounds and trainings.</li>
          </ul>
        </Part>
      </div>
    </>
  )
}
