import { useRef, useState, type SubmitEvent } from 'react'
import { describeError } from '../../api/errorMessage.ts'
import type { CreateTeamAssignmentRequest, TeamRepeat, TeamReport, TeamTrainingPeriod } from '../../api/types.ts'
import { ErrorMessage } from '../../components/ErrorMessage.tsx'
import { Field } from '../../components/Field.tsx'
import { Message } from '../../components/Message.tsx'
import { SegmentedRadio } from '../../components/SegmentedRadio.tsx'
import { PageHeader } from '../../layout/PageHeader.tsx'
import { ROUND_ABOUT_MINUTES, ROUND_ITEMS } from '../../progression/rules.ts'
import { changeErrors, readErrors } from './errors.ts'
import { REPEAT_LABELS, addDays, formatDay, people, rounds, todayIn, trainingTitle } from './format.ts'
import { useMembership } from './membership.ts'
import { Bar, ConfirmAction, Empty, LoadError, Section, TeamSkeleton } from './parts.tsx'
import { asReport, useTeamChange, useTeamReport } from './queries.ts'
import { byAssignment } from './training.ts'

const ERRORS = readErrors('The team’s training did not load. Try again in a moment.')
const ASSIGN_ERRORS = changeErrors('We could not tell if that training was assigned. Reload the page and look for it below before trying again.', {
  validation_error: 'Pick a due date from today to a year ahead, and 1 to 20 rounds.',
  conflict: 'This team has as much training running as it can have. End one that is over first.',
})
const END_ERRORS = changeErrors('We could not tell if that training was ended. Reload the page to check.')

const REPEATS = (['once', 'monthly', 'quarterly', 'yearly'] as const).map((value) => ({ value, label: REPEAT_LABELS[value] }))
/** The contract's limits (CreateTeamAssignmentRequest). */
const MAX_ROUNDS = 20
const MAX_DUE_DAYS = 366

const THEN: Record<Exclude<TeamRepeat, 'once'>, string> = {
  monthly: 'Then the same again by that day of every month.',
  quarterly: 'Then the same again every 3 months, by that day.',
  yearly: 'Then the same again every year, by that day.',
}

function AssignForm({ today }: { today: string }) {
  const [count, setCount] = useState('3')
  const [dueOn, setDueOn] = useState(() => addDays(today, 30))
  const [repeat, setRepeat] = useState<TeamRepeat>('once')
  const [errors, setErrors] = useState<{ count?: string | null; dueOn?: string | null }>({})
  const countRef = useRef<HTMLInputElement>(null)
  const dueRef = useRef<HTMLInputElement>(null)
  const last = addDays(today, MAX_DUE_DAYS)
  const assign = useTeamChange({ change: (api, body: CreateTeamAssignmentRequest) => api.createTeamAssignment(body), answer: asReport })
  const wanted = /^\d{1,2}$/.test(count.trim()) ? Number(count) : 0
  const validCount = wanted >= 1 && wanted <= MAX_ROUNDS
  const validDue = /^\d{4}-\d{2}-\d{2}$/.test(dueOn) && dueOn >= today && dueOn <= last

  function onSubmit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault()
    if (assign.isPending) return
    setErrors({
      count: validCount ? null : `Enter a number from 1 to ${String(MAX_ROUNDS)}.`,
      dueOn: validDue ? null : `Pick a day from today to ${formatDay(last)}.`,
    })
    const invalid = !validCount ? countRef.current : !validDue ? dueRef.current : null
    if (invalid) {
      invalid.focus()
      return
    }
    assign.mutate({ rounds: wanted, dueOn, repeat })
  }

  return (
    <form noValidate onSubmit={onSubmit} aria-busy={assign.isPending} className="flex flex-col gap-4">
      <div className="grid max-w-md gap-4 sm:grid-cols-2">
        <Field
          ref={countRef}
          label="Rounds each"
          name="rounds"
          type="number"
          inputMode="numeric"
          min={1}
          max={MAX_ROUNDS}
          value={count}
          error={errors.count ?? null}
          hint={`${String(ROUND_ITEMS)} messages a round, about ${String(ROUND_ABOUT_MINUTES)} minutes.`}
          onChange={(event) => {
            setCount(event.target.value)
          }}
        />
        <Field
          ref={dueRef}
          label={repeat === 'once' ? 'Due date' : 'First due date'}
          name="due-on"
          type="date"
          min={today}
          max={last}
          value={dueOn}
          error={errors.dueOn ?? null}
          onChange={(event) => {
            setDueOn(event.target.value)
          }}
        />
      </div>
      <SegmentedRadio legend="Repeat" name="repeat" options={REPEATS} value={repeat} onChange={setRepeat} wrap />
      {validCount && validDue && (
        <p className="body-6 text-ink-muted">
          Everyone in the team finishes {rounds(wanted)} by {formatDay(dueOn)}. {repeat === 'once' ? '' : `${THEN[repeat]} `}Someone who joins before a due date is asked to meet it.
        </p>
      )}
      {assign.isError && <ErrorMessage error={describeError(assign.error, ASSIGN_ERRORS)} />}
      {assign.isSuccess && <Message tone="success">Assigned. Your team sees it on Home and on their team page. PhishAI does not email them, so tell them it is there.</Message>}
      <button type="submit" className="btn btn-primary self-start" disabled={assign.isPending} aria-busy={assign.isPending}>
        {assign.isPending ? 'Assigning' : 'Assign training'}
      </button>
    </form>
  )
}

function Progress({ period, report }: { period: TeamTrainingPeriod; report: TeamReport }) {
  const waiting = report.members.filter((member) => member.training.some((record) => record.periodId === period.id && (record.status === 'to_do' || record.status === 'not_done')))
  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
        <p className="body-6">Due {formatDay(period.dueOn)}</p>
        <p className="body-6 text-ink-muted tabular-nums">
          {period.done} of {period.expected} done
        </p>
      </div>
      <Bar done={period.done} of={period.expected} />
      {waiting.length > 0 && (
        <details className="body-6">
          <summary className="cursor-pointer text-ink-muted">{waiting.length === 1 ? '1 person has' : `${String(waiting.length)} people have`} not done it</summary>
          <ul className="mt-2 flex flex-col gap-1">
            {waiting.map((member) => (
              <li key={member.id} className="wrap-anywhere">
                {member.name}
              </li>
            ))}
          </ul>
        </details>
      )}
    </div>
  )
}

function Assignment({ periods, report }: { periods: TeamTrainingPeriod[]; report: TeamReport }) {
  const end = useTeamChange({ change: (api, id: string) => api.endTeamAssignment(id), answer: asReport })
  const [first, ...before] = periods
  if (!first) return null
  return (
    <li className="flex flex-col gap-4 rounded-xl border border-line p-4">
      <h3 className="title-3">{trainingTitle(first)}</h3>
      <Progress period={first} report={report} />
      {before.length > 0 && (
        <details className="body-6">
          <summary className="cursor-pointer text-ink-muted">Earlier due dates ({before.length})</summary>
          <div className="mt-3 flex flex-col gap-4">
            {before.map((period) => (
              <Progress key={period.id} period={period} report={report} />
            ))}
          </div>
        </details>
      )}
      {!first.ended && (
        <ConfirmAction
          action="End this training"
          actionLabel={`End this training: ${trainingTitle(first)}, due ${formatDay(first.dueOn)}`}
          question="End this training?"
          confirm="End it"
          pendingLabel="Ending"
          keep="Keep it"
          pending={end.isPending}
          error={end.error}
          copy={END_ERRORS}
          onOpen={end.reset}
          onConfirm={() => {
            end.mutate(first.assignmentId)
          }}
        >
          <p>The part due {formatDay(first.dueOn)} is withdrawn: nobody is asked for it, and it leaves the report. {first.repeat === 'once' ? '' : 'It does not come back. Due dates that have passed stay in the report.'}</p>
        </ConfirmAction>
      )}
    </li>
  )
}

export function TrainingPage() {
  const { timeZone } = useMembership()
  const report = useTeamReport()
  if (!report.data && !report.isError) return <TeamSkeleton label="Loading the team’s training" />
  const assignments = byAssignment(report.data?.training ?? [])
  const running = assignments.filter(([first]) => first?.ended === false)
  const over = assignments.filter(([first]) => first?.ended === true)
  const today = report.data?.today ?? todayIn(timeZone)
  return (
    <>
      <PageHeader title="Training" description="Ask everyone to finish some practice rounds by a date, once or again and again." />
      <Section title="Assign training">
        <AssignForm today={today} />
      </Section>
      {!report.data ? (
        <LoadError error={report.error} copy={ERRORS} onRetry={() => void report.refetch()} />
      ) : (
        <>
          <Section title="Running now">
            {running.length === 0 ? (
              <Empty title="No training is running">
                <p className="body-6 text-ink-muted">Assign some above. {people(report.data.members.length)} will see it.</p>
              </Empty>
            ) : (
              <ul className="flex flex-col gap-4">
                {running.map((periods) => (
                  <Assignment key={periods[0]?.assignmentId} periods={periods} report={report.data} />
                ))}
              </ul>
            )}
          </Section>
          {over.length > 0 && (
            <Section title="Over">
              <ul className="flex flex-col gap-4">
                {over.map((periods) => (
                  <Assignment key={periods[0]?.assignmentId} periods={periods} report={report.data} />
                ))}
              </ul>
            </Section>
          )}
        </>
      )}
    </>
  )
}
