import { ArrowRightIcon, CheckCircleIcon, CircleIcon, PlayIcon, UserPlusIcon } from '@phosphor-icons/react'
import type { ReactNode } from 'react'
import { Link, useNavigate } from 'react-router'
import type { MyTraining, TeamMembership, TeamReport, TeamTrainingPeriod } from '../../api/types.ts'
import { Message } from '../../components/Message.tsx'
import { Segments } from '../../components/TrainingProgress.tsx'
import { PageHeader } from '../../layout/PageHeader.tsx'
import type { Arrival } from './arrival.ts'
import { DisclosureLists } from './DisclosureLists.tsx'
import { changeErrors, readErrors } from './errors.ts'
import { ROLE_LABELS, formatDay, formatLongDay, nameInTeam, people, sameName, timeLeft, trainingTitle } from './format.ts'
import { NAME_REFUSED, isManager, isOwner, useMembership } from './membership.ts'
import { Notice } from './Notice.tsx'
import { ConfirmAction, Empty, Facts, Fold, LoadError, Panel, Section, Status } from './parts.tsx'
import { asTeam, useTeamChange, useTeamReport } from './queries.ts'
import { SaveNameForm } from './SaveNameForm.tsx'
import { openTraining, runningPeriods, waitingFor } from './training.ts'
import { UNSEEN_ROUND, useUnseenRound } from './unseenRound.ts'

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
    <li className="flex flex-col gap-3">
      <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
        <p className="title-1">{trainingTitle(period)}</p>
        <p className="body-3">Due {formatDay(period.dueOn)}</p>
      </div>
      <Segments done={period.roundsDone} of={period.rounds} />
      <p className="caption-2 text-ink-muted tabular-nums">
        {period.roundsDone} of {period.rounds} done since {formatDay(period.startsOn)}
      </p>
    </li>
  )
}

/** `first`: the page opens on it, for everyone who is not a manager. */
function MyTrainingSection({ training, first }: { training: readonly MyTraining[]; first: boolean }) {
  const Part = first ? Panel : Section
  const open = openTraining(training)
  const past = training.filter((period) => period.status !== 'to_do')
  const unseen = useUnseenRound()
  return (
    <Part title="Your training">
      {unseen && <Message tone="note">{UNSEEN_ROUND}</Message>}
      {training.length === 0 ? (
        <Empty title="No training is assigned to you yet">
          <p className="body-6 text-ink-muted">When a manager assigns some, it shows here and on Home. Rounds you finish now count toward your total.</p>
        </Empty>
      ) : (
        <>
          {open.length === 0 ? (
            <p className="flex items-center gap-2 title-1">
              <CheckCircleIcon aria-hidden size={24} weight="fill" className="shrink-0 text-success" />
              Nothing is due right now.
            </p>
          ) : (
            <>
              <ul className="flex flex-col gap-6">
                {open.map((period) => (
                  <DueTraining key={period.periodId} period={period} />
                ))}
              </ul>
              {unseen ? (
                <Link to="/app/round" className="btn btn-primary self-start">
                  See your results
                  <ArrowRightIcon aria-hidden size={18} weight="bold" />
                </Link>
              ) : (
                <Link to="/app/round" state={{ start: true }} className="btn btn-primary self-start">
                  <PlayIcon aria-hidden size={18} weight="fill" />
                  Start a round
                </Link>
              )}
            </>
          )}
          {past.length > 0 && (
            <div className="flex flex-col gap-2">
              <h3 className="title-3">Done or past due</h3>
              <ul className="flex flex-col divide-y divide-line line-around">
                {past.map((period) => (
                  <li key={period.periodId} className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1 py-3">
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
      <p className="caption-2 text-ink-muted">Every full round you finish counts, on the day you finish it. It shows here once you have opened its results.</p>
    </Part>
  )
}

/** Another manager's name typed as one's own: people can share a name, so it is said and not refused. */
function managerNote(managers: TeamMembership['managers'], me: TeamMembership['me']) {
  // The reader is one of the managers under the name they have now.
  const others = managers.filter((manager) => manager.name !== me.name)
  return (typed: string) => {
    const same = others.find((manager) => sameName(manager.name, typed))
    return same ? `${same.name} is in this team already. Add something that tells you apart, such as an initial.` : null
  }
}

function AboutMeSection({ membership }: { membership: TeamMembership }) {
  const { me, managers } = membership
  return (
    <Section title={isManager(membership) ? 'What managers see about you' : 'What your managers see'} wide intro={`The people who can see this: ${managers.map((manager) => `${manager.name} (${ROLE_LABELS[manager.role].toLowerCase()})`).join(', ')}.`}>
      <Facts
        facts={[
          ['Name', me.name],
          ['Joined', formatDay(me.joinedOn)],
          ['Rounds finished', me.rounds],
          ['Last active', me.lastActiveOn ? formatDay(me.lastActiveOn) : 'Not yet'],
        ]}
      />
      <Link to="/app/team/record" className="btn btn-secondary btn-sm self-start">
        See your record
        <ArrowRightIcon aria-hidden size={16} weight="bold" />
      </Link>
      <SaveNameForm
        name={me.name}
        label="Your name in this team"
        field="display-name"
        autoComplete="name"
        hint="It is on your record. Use the name your team knows you by."
        what="your name"
        saved="Your name is saved."
        copy={NAME_ERRORS}
        change={(api, displayName) => api.setTeamDisplayName(displayName)}
        noteOn={managerNote(managers, me)}
      />
      {/* Read in full before joining (JoinPage.tsx) or starting a team; here it is for looking up. */}
      <Fold label="Everything managers see and never see, and what leaving does">
        <DisclosureLists />
      </Fold>
    </Section>
  )
}

function LeaveSection({ team }: { team: string }) {
  const navigate = useNavigate()
  const leave = useTeamChange({
    change: (api) => api.leaveTeam(),
    answer: asTeam,
    moveFirst: () => navigate('/app/team', { replace: true, flushSync: true, state: { notice: `You left ${team}.`, place: 'none' } satisfies Arrival }),
    stays: true,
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
      <div className="flex min-w-0 flex-col items-start gap-3">
        <p className="title-2">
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
    <Panel title="Get your team started">
      <ol className="flex flex-col gap-6">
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
    </Panel>
  )
}

/** More names than this are a list to work through, which the Training page has. */
const NAMES_SHOWN = 8

/** One training that is running: how far the team is, and who still has to do it. */
function CurrentTraining({ period, report }: { period: TeamTrainingPeriod; report: TeamReport }) {
  const waiting = waitingFor(period, report.members)
  const more = waiting.length - NAMES_SHOWN
  return (
    <li className="flex flex-col gap-3">
      <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
        <p className="title-1">
          {trainingTitle(period)}, due {formatDay(period.dueOn)}
        </p>
        <p className="body-3 tabular-nums">
          {period.done} of {period.expected} done
        </p>
      </div>
      <Segments done={period.done} of={period.expected} />
      {waiting.length > 0 && (
        <div className="flex flex-col gap-1 body-6">
          <p className="title-4">
            Still to do it, <span className="whitespace-nowrap">{timeLeft(report.today, period.dueOn)}</span>
          </p>
          <p>
            {waiting
              .slice(0, NAMES_SHOWN)
              .map((member) => nameInTeam(member, report.members))
              .join(', ')}
            {more > 0 && (
              <>
                {' and '}
                <Link to="/app/team/training" className="text-link">
                  {more} more
                </Link>
              </>
            )}
          </p>
        </div>
      )}
    </li>
  )
}

function TeamNow() {
  const report = useTeamReport()
  if (!report.data) {
    return report.isError ? (
      <LoadError error={report.error} copy={REPORT_ERRORS} onRetry={() => void report.refetch()} />
    ) : (
      <div role="status" aria-label="Loading the team’s numbers">
        <div aria-hidden className="skeleton h-48 w-full rounded-3xl" />
      </div>
    )
  }
  const { members, training } = report.data
  if (members.length === 1 || training.length === 0) return <GettingStarted report={report.data} />
  const current = runningPeriods(report.data)
  return (
    <Panel
      title="The team now"
      aside={
        <div className="flex flex-wrap gap-2">
          <Link to="/app/team/invitations" className="btn btn-secondary btn-sm">
            <UserPlusIcon aria-hidden size={16} weight="bold" />
            Invite people
          </Link>
          <Link to="/app/team/report" className="btn btn-secondary btn-sm">
            Open the report
            <ArrowRightIcon aria-hidden size={16} weight="bold" />
          </Link>
        </div>
      }
    >
      <p className="body-3 text-ink-muted">
        {people(members.length)} in the team, {members.filter((member) => member.rounds > 0).length} with at least one round finished.
      </p>
      {current.length === 0 ? (
        <Empty title="No training is running">
          <Link to="/app/team/training" className="btn btn-secondary btn-sm">
            Assign training
          </Link>
        </Empty>
      ) : (
        <ul className="flex flex-col gap-8">
          {current.map((period) => (
            <CurrentTraining key={period.id} period={period} report={report.data} />
          ))}
        </ul>
      )}
    </Panel>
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
      <MyTrainingSection training={membership.training} first={!isManager(membership)} />
      <AboutMeSection membership={membership} />
      {!isOwner(membership) && <LeaveSection team={membership.name} />}
    </>
  )
}
