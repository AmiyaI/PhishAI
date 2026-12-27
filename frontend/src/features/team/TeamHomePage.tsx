import { ArrowRightIcon, CheckCircleIcon, CircleIcon, PlayIcon } from '@phosphor-icons/react'
import { useRef, useState, type ReactNode, type SubmitEvent } from 'react'
import { Link, useNavigate } from 'react-router'
import { describeError } from '../../api/errorMessage.ts'
import type { MyTraining, TeamMembership, TeamReport } from '../../api/types.ts'
import { ErrorMessage } from '../../components/ErrorMessage.tsx'
import { Field } from '../../components/Field.tsx'
import { Message } from '../../components/Message.tsx'
import { PageHeader } from '../../layout/PageHeader.tsx'
import { DisclosureLists } from './DisclosureLists.tsx'
import { changeErrors, readErrors } from './errors.ts'
import { ROLE_LABELS, formatDay, formatLongDay, people, trainingTitle } from './format.ts'
import { NAME_REFUSED, isManager, isOwner, nameError, useMembership } from './membership.ts'
import { Notice } from './Notice.tsx'
import { Bar, ConfirmAction, Empty, LoadError, Section, Status } from './parts.tsx'
import { asTeam, useTeamChange, useTeamReport } from './queries.ts'
import { openTraining } from './training.ts'

const REPORT_ERRORS = readErrors('The team’s numbers did not load. Try again in a moment.')
const NAME_ERRORS = changeErrors('We could not tell if your name was saved. Reload the page to check.', {
  validation_error: NAME_REFUSED,
  conflict: 'You have changed your name as often as you can today. Try again tomorrow.',
})
const LEAVE_ERRORS = changeErrors('We could not tell if you left. Reload the page to check.', {
  conflict: 'You own this team now, so you cannot leave it. Hand it to a manager first, in Settings.',
})

function DueTraining({ period }: { period: MyTraining }) {
  return (
    <li className="flex flex-col gap-3 rounded-xl border border-line p-4">
      <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
        <p className="title-3">{trainingTitle(period)}</p>
        <p className="body-6">Due {formatDay(period.dueOn)}</p>
      </div>
      <Bar done={period.roundsDone} of={period.rounds} />
      <p className="caption-2 text-ink-muted tabular-nums">
        {period.roundsDone} of {period.rounds} done since {formatDay(period.startsOn)}
      </p>
    </li>
  )
}

function MyTrainingSection({ training }: { training: readonly MyTraining[] }) {
  const open = openTraining(training)
  const past = training.filter((period) => period.status !== 'to_do')
  return (
    <Section title="Your training">
      {training.length === 0 ? (
        <Empty title="No training is assigned to you yet">
          <p className="body-6 text-ink-muted">When a manager assigns some, it shows here and on Home. Rounds you finish now count toward your total.</p>
        </Empty>
      ) : (
        <>
          {open.length === 0 ? (
            <p className="flex items-start gap-2 body-5">
              <CheckCircleIcon aria-hidden size={20} weight="fill" className="mt-0.5 shrink-0 text-success" />
              Nothing is due right now.
            </p>
          ) : (
            <>
              <ul className="flex flex-col gap-3">
                {open.map((period) => (
                  <DueTraining key={period.periodId} period={period} />
                ))}
              </ul>
              <Link to="/app/round" state={{ start: true }} className="btn btn-primary self-start">
                <PlayIcon aria-hidden size={18} weight="fill" />
                Start a round
              </Link>
            </>
          )}
          {past.length > 0 && (
            <div className="flex flex-col gap-2">
              <h3 className="title-3">Done or past due</h3>
              <ul className="flex flex-col gap-2">
                {past.map((period) => (
                  <li key={period.periodId} className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
                    <span className="body-6">
                      {trainingTitle(period)}, due {formatDay(period.dueOn)}
                    </span>
                    <Status status={period.status} completedOn={period.completedOn} />
                  </li>
                ))}
              </ul>
            </div>
          )}
        </>
      )}
      <p className="caption-2 text-ink-muted">Every full round you finish counts, on the day you finish it.</p>
    </Section>
  )
}

function Fact({ term, children }: { term: string; children: ReactNode }) {
  return (
    <div className="flex flex-col gap-1">
      <dt className="caption-2 text-ink-muted">{term}</dt>
      <dd className="body-4 tabular-nums">{children}</dd>
    </div>
  )
}

/** The name the managers see, which only the person can change. */
function NameForm({ name }: { name: string }) {
  const [value, setValue] = useState(name)
  const [invalid, setInvalid] = useState<string | null>(null)
  const input = useRef<HTMLInputElement>(null)
  const save = useTeamChange({ change: (api, displayName: string) => api.setTeamDisplayName(displayName), answer: asTeam, onDone: (data) => { setValue(data.team?.me.name ?? name) } })

  function onSubmit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault()
    if (save.isPending) return
    const problem = nameError(value, 'your name')
    setInvalid(problem)
    if (problem) {
      input.current?.focus()
      return
    }
    save.mutate(value.trim())
  }

  return (
    <form noValidate onSubmit={onSubmit} aria-busy={save.isPending} className="flex max-w-md flex-col gap-3">
      <Field
        ref={input}
        label="Your name in this team"
        name="display-name"
        autoComplete="name"
        maxLength={60}
        value={value}
        error={invalid}
        hint="It is on your record. Use the name your team knows you by."
        onChange={(event) => {
          setValue(event.target.value)
        }}
      />
      {save.isError && <ErrorMessage error={describeError(save.error, NAME_ERRORS)} />}
      {save.isSuccess && <Message tone="success">Your name is saved.</Message>}
      <button type="submit" className="btn btn-secondary btn-sm self-start" disabled={save.isPending || value.trim() === name} aria-busy={save.isPending}>
        {save.isPending ? 'Saving' : 'Save name'}
      </button>
    </form>
  )
}

function AboutMeSection({ membership }: { membership: TeamMembership }) {
  const { me, managers } = membership
  return (
    <Section title="What your managers see">
      <p className="body-6 text-ink-muted">
        The people who can see this: {managers.map((manager) => `${manager.name} (${ROLE_LABELS[manager.role].toLowerCase()})`).join(', ')}.
      </p>
      <dl className="grid grid-cols-2 gap-4 sm:grid-cols-4">
        <Fact term="Name">{me.name}</Fact>
        <Fact term="Joined">{formatDay(me.joinedOn)}</Fact>
        <Fact term="Rounds finished">{me.rounds}</Fact>
        <Fact term="Last active">{me.lastActiveOn ? formatDay(me.lastActiveOn) : 'Not yet'}</Fact>
      </dl>
      <Link to="/app/team/record" className="btn btn-secondary btn-sm self-start">
        See your record
        <ArrowRightIcon aria-hidden size={16} weight="bold" />
      </Link>
      <NameForm key={me.name} name={me.name} />
      <DisclosureLists />
    </Section>
  )
}

function LeaveSection({ team }: { team: string }) {
  const navigate = useNavigate()
  const leave = useTeamChange({
    change: (api) => api.leaveTeam(),
    answer: asTeam,
    onDone: () => {
      void navigate('/app/team', { replace: true, state: { notice: `You left ${team}.` } })
    },
  })
  return (
    <Section title="Leave the team">
      <ConfirmAction
        action="Leave this team"
        question={`Leave ${team}?`}
        confirm="Leave the team"
        pendingLabel="Leaving"
        keep="Stay"
        pending={leave.isPending}
        error={leave.error}
        copy={LEAVE_ERRORS}
        onOpen={leave.reset}
        onConfirm={() => {
          leave.mutate(undefined)
        }}
      >
        <p>You disappear from its reports at once, and the training it assigned you is gone. Your own progress, XP and streak stay as they are. To come back you need a new invitation, and your record starts again.</p>
      </ConfirmAction>
    </Section>
  )
}

function Step({ done, title, children }: { done: boolean; title: string; children: ReactNode }) {
  const Mark = done ? CheckCircleIcon : CircleIcon
  return (
    <li className="flex items-start gap-3">
      <Mark aria-hidden size={24} weight={done ? 'fill' : 'regular'} className={`shrink-0 ${done ? 'text-success' : 'text-ink-muted'}`} />
      <div className="flex min-w-0 flex-col items-start gap-2">
        <p className="title-3">
          {title}
          {done && <span className="sr-only"> (done)</span>}
        </p>
        {!done && children}
      </div>
    </li>
  )
}

/** A new team's first two steps, until both are done. */
function GettingStarted({ report }: { report: TeamReport }) {
  return (
    <Section title="Get your team started">
      <ol className="flex flex-col gap-4">
        <Step done={report.members.length > 1} title="Invite your people">
          <p className="body-6 text-ink-muted">Make a link and send it however you like. They see what you can see about them before they join.</p>
          <Link to="/app/team/invitations" className="btn btn-primary btn-sm">
            Make an invitation link
          </Link>
        </Step>
        <Step done={report.training.length > 0} title="Assign the first training">
          <p className="body-6 text-ink-muted">Say how many rounds, and by when. It can come back every month, every 3 months or every year.</p>
          <Link to="/app/team/training" className="btn btn-secondary btn-sm">
            Assign training
          </Link>
        </Step>
      </ol>
    </Section>
  )
}

function TeamNow() {
  const report = useTeamReport()
  if (!report.data) {
    return report.isError ? (
      <LoadError error={report.error} copy={REPORT_ERRORS} onRetry={() => void report.refetch()} />
    ) : (
      <div role="status" aria-label="Loading the team’s numbers">
        <div aria-hidden className="skeleton h-48 w-full rounded-2xl" />
      </div>
    )
  }
  const { members, training, today } = report.data
  if (members.length === 1 || training.length === 0) return <GettingStarted report={report.data} />
  const current = training.filter((period) => period.dueOn >= today).sort((a, b) => a.dueOn.localeCompare(b.dueOn))
  return (
    <Section
      title="The team now"
      aside={
        <Link to="/app/team/report" className="btn btn-secondary btn-sm">
          Open the report
          <ArrowRightIcon aria-hidden size={16} weight="bold" />
        </Link>
      }
    >
      <p className="body-5">
        {people(members.length)} in the team, {members.filter((member) => member.rounds > 0).length} with at least one round finished.
      </p>
      {current.length === 0 ? (
        <Empty title="No training is running">
          <Link to="/app/team/training" className="btn btn-secondary btn-sm">
            Assign training
          </Link>
        </Empty>
      ) : (
        <ul className="flex flex-col gap-4">
          {current.map((period) => (
            <li key={period.id} className="flex flex-col gap-2">
              <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
                <p className="body-4">
                  {trainingTitle(period)}, due {formatDay(period.dueOn)}
                </p>
                <p className="body-6 text-ink-muted tabular-nums">
                  {period.done} of {period.expected} done
                </p>
              </div>
              <Bar done={period.done} of={period.expected} />
            </li>
          ))}
        </ul>
      )}
    </Section>
  )
}

const ROLE_LINE = { owner: 'You own this team.', manager: 'You are a manager of this team.', member: 'You are in this team.' } as const

/** The team's own page: what is due from the reader first, then what the team sees of them. Managers see how the team is doing above it. */
export function TeamHomePage() {
  const membership = useMembership()
  return (
    <>
      <PageHeader title={membership.name} description={`${ROLE_LINE[membership.me.role]} It started on ${formatLongDay(membership.createdOn)}.`} />
      <Notice />
      {isManager(membership) && <TeamNow />}
      <MyTrainingSection training={membership.training} />
      <AboutMeSection membership={membership} />
      {!isOwner(membership) && <LeaveSection team={membership.name} />}
    </>
  )
}
