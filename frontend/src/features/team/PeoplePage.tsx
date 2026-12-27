import { CaretDownIcon, CaretUpIcon, UserPlusIcon } from '@phosphor-icons/react'
import { useEffect, useId, useRef, useState } from 'react'
import { Link } from 'react-router'
import { describeError } from '../../api/errorMessage.ts'
import type { TeamMemberRecord, TeamReport, TeamTrainingPeriod } from '../../api/types.ts'
import { ErrorMessage } from '../../components/ErrorMessage.tsx'
import { Field } from '../../components/Field.tsx'
import { Segments } from '../../components/TrainingProgress.tsx'
import { PageHeader } from '../../layout/PageHeader.tsx'
import { changeErrors, readErrors } from './errors.ts'
import { ROLE_LABELS, formatDay, nameInTeam, people, trainingTitle } from './format.ts'
import { isOwner, useMembership } from './membership.ts'
import { BusyButton, ConfirmAction, Empty, LoadError, Status, TeamSkeleton } from './parts.tsx'
import { asReport, useTeamChange, useTeamReport } from './queries.ts'
import { runningPeriods } from './training.ts'

const ERRORS = readErrors('The people in your team did not load. Try again in a moment.')
const REMOVE_ERRORS = changeErrors('We could not tell if they were removed. Reload the page to check.')
const ROLE_ERRORS = changeErrors('We could not tell if the role was changed. Reload the page to check.')

/** Shown to search in once a list is too long to take in at a glance. */
const SEARCH_FROM = 9

function Manage({ member, label, owner, onRemoved }: { member: TeamMemberRecord; label: string; owner: boolean; onRemoved: () => void }) {
  const remove = useTeamChange({ change: (api, id: string) => api.removeTeamMember(id), answer: asReport, onDone: onRemoved })
  const role = useTeamChange({ change: (api, next: 'manager' | 'member') => api.setTeamMemberRole(member.id, next), answer: asReport })
  const next = member.role === 'manager' ? 'member' : 'manager'
  const roleButton = useRef<HTMLButtonElement>(null)
  // The list is ordered by role, so the person moves in it and the browser drops focus from the button that was pressed.
  const changed = role.isSuccess
  useEffect(() => {
    if (changed) roleButton.current?.focus()
  }, [changed, member.role])
  return (
    <div className="flex flex-col gap-3">
      {owner && (
        <div className="flex flex-col items-start gap-2">
          <BusyButton
            ref={roleButton}
            className="btn btn-secondary btn-sm"
            busy={role.isPending}
            busyLabel="Saving"
            onClick={() => {
              role.mutate(next)
            }}
          >
            {next === 'manager' ? 'Make a manager' : 'Make a member'}
          </BusyButton>
          <p className="caption-2 text-ink-muted">
            {next === 'manager' ? 'Managers see everyone’s record, invite people, assign training and remove members.' : 'They keep their place in the team and stop seeing other people’s records.'}
          </p>
          {/* Stays in the page, so what it says next is read out. */}
          <p role="status" className={changed ? 'body-6' : 'sr-only'}>
            {changed ? `${label} is a ${member.role} now.` : ''}
          </p>
          {role.isError && <ErrorMessage error={describeError(role.error, ROLE_ERRORS)} />}
        </div>
      )}
      <ConfirmAction
        action="Remove from the team"
        actionLabel={`Remove from the team: ${label}`}
        question={`Remove ${label}?`}
        confirm="Remove them"
        pendingLabel="Removing"
        keep="Keep them"
        pending={remove.isPending}
        error={remove.error}
        copy={REMOVE_ERRORS}
        onOpen={remove.reset}
        onConfirm={() => {
          remove.mutate(member.id)
        }}
      >
        <p>They disappear from the report at once and their record is deleted. If you need it, print or download it first. Their own account and progress stay theirs.</p>
        <p>An invitation link that still works would let them join again. Withdraw it under Invitations.</p>
      </ConfirmAction>
    </div>
  )
}

/** What everybody on the list is asked for, once above it: the training that is due first. */
function Asked({ period, more }: { period: TeamTrainingPeriod; more: number }) {
  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
        <p className="title-1">
          {trainingTitle(period)}, due {formatDay(period.dueOn)}
        </p>
        <p className="body-3 tabular-nums">
          {period.done} of {period.expected} done
        </p>
      </div>
      <Segments done={period.done} of={period.expected} />
      {more > 0 && (
        <p className="caption-2 text-ink-muted">
          {more === 1 ? '1 more training is' : `${String(more)} more trainings are`} running.{' '}
          <Link to="/app/team/training" className="text-link">
            See the training
          </Link>
        </p>
      )}
    </div>
  )
}

function Person({ member, report, asked, me, owner, onRemoved }: { member: TeamMemberRecord; report: TeamReport; asked: TeamTrainingPeriod | undefined; me: string; owner: boolean; onRemoved: () => void }) {
  const [open, setOpen] = useState(false)
  const panelId = useId()
  const nameId = useId()
  const label = nameInTeam(member, report.members)
  const record = asked && member.training.find((candidate) => candidate.periodId === asked.id)
  // As the API decides it: a manager removes members, the owner managers too, and nobody the owner or themselves.
  const manageable = member.id !== me && member.role !== 'owner' && (owner || member.role === 'member')
  const Caret = open ? CaretUpIcon : CaretDownIcon
  return (
    <li aria-labelledby={nameId} className="flex flex-col gap-4 py-3">
      <div className="flex min-h-10 items-center gap-4">
        <div className="flex min-w-0 flex-1 flex-col gap-1 md:flex-row md:items-center md:justify-between md:gap-4">
          <p className="body-6 text-ink-muted">
            <Link id={nameId} to={`/app/team/report/${member.id}`} className="title-2 text-link">
              {label}
            </Link>
            {member.id === me ? ' (you)' : ''}
            <span className="whitespace-nowrap">, {ROLE_LABELS[member.role].toLowerCase()}</span>
          </p>
          <p className="flex shrink-0">{record ? <Status status={record.status} completedOn={record.completedOn} /> : <span className="caption-1 text-ink-muted">{member.lastActiveOn ? `Last active ${formatDay(member.lastActiveOn)}` : 'No round finished yet'}</span>}</p>
        </div>
        {/* Holds its place where there is nothing to manage, so the outcomes stand under each other. */}
        <div className="flex w-24 shrink-0 justify-end">
          {manageable && (
            <button
              type="button"
              className="btn btn-ghost btn-sm"
              aria-expanded={open}
              aria-controls={panelId}
              aria-label={`Manage ${label}`}
              onClick={() => {
                setOpen((value) => !value)
              }}
            >
              Manage
              <Caret aria-hidden size={16} weight="bold" />
            </button>
          )}
        </div>
      </div>
      <div id={panelId} hidden={!open}>
        {open && <Manage member={member} label={label} owner={owner} onRemoved={onRemoved} />}
      </div>
    </li>
  )
}

export function PeoplePage() {
  const membership = useMembership()
  const report = useTeamReport()
  const [search, setSearch] = useState('')
  const count = useRef<HTMLParagraphElement>(null)
  if (!report.data && !report.isError) return <TeamSkeleton label="Loading the people in your team" />
  const members = report.data?.members ?? []
  const [asked, ...others] = report.data ? runningPeriods(report.data) : []
  const wanted = search.trim().toLocaleLowerCase()
  const shown = members.filter((member) => member.name.toLocaleLowerCase().includes(wanted))
  return (
    <>
      <PageHeader title="People" description="Who is in the team and who has done the training. A name opens that person’s record.">
        <Link to="/app/team/invitations" className="btn btn-primary btn-sm self-start">
          <UserPlusIcon aria-hidden size={18} weight="bold" />
          Invite people
        </Link>
      </PageHeader>
      {!report.data ? (
        <LoadError error={report.error} copy={ERRORS} onRetry={() => void report.refetch()} />
      ) : (
        <>
          {asked && <Asked period={asked} more={others.length} />}
          {members.length >= SEARCH_FROM && (
            <div className="max-w-md">
              <Field
                label="Find a person"
                name="find-person"
                type="search"
                autoComplete="off"
                value={search}
                onChange={(event) => {
                  setSearch(event.target.value)
                }}
              />
            </div>
          )}
          {/* Says the size of the list when a search or a removal changes it. A removal also leaves focus here: its button is gone. */}
          <p ref={count} role="status" tabIndex={-1} className="-mb-4 title-2 tabular-nums focus:outline-none">
            {shown.length === members.length ? people(members.length) : `${String(shown.length)} of ${people(members.length)}`}
          </p>
          {shown.length === 0 ? (
            <Empty title="Nobody has that name">
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={() => {
                  setSearch('')
                }}
              >
                Show everyone
              </button>
            </Empty>
          ) : (
            <ul className="flex flex-col divide-y divide-line line-around">
              {shown.map((member) => (
                <Person key={member.id} member={member} report={report.data} asked={asked} me={membership.me.id} owner={isOwner(membership)} onRemoved={() => count.current?.focus()} />
              ))}
            </ul>
          )}
          {members.length === 1 && (
            <Empty title="Only you so far">
              <p className="body-6 text-ink-muted">Make an invitation link and send it to the people you want here.</p>
            </Empty>
          )}
        </>
      )}
    </>
  )
}
