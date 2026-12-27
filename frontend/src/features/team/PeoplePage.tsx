import { CaretDownIcon, CaretUpIcon, UserPlusIcon } from '@phosphor-icons/react'
import { useId, useRef, useState } from 'react'
import { Link } from 'react-router'
import { describeError } from '../../api/errorMessage.ts'
import type { TeamMemberRecord, TeamReport } from '../../api/types.ts'
import { ErrorMessage } from '../../components/ErrorMessage.tsx'
import { Field } from '../../components/Field.tsx'
import { PageHeader } from '../../layout/PageHeader.tsx'
import { changeErrors, readErrors } from './errors.ts'
import { ROLE_LABELS, formatDay, people, rounds, trainingTitle } from './format.ts'
import { isOwner, useMembership } from './membership.ts'
import { ConfirmAction, Empty, LoadError, Status, TeamSkeleton } from './parts.tsx'
import { asReport, useTeamChange, useTeamReport } from './queries.ts'

const ERRORS = readErrors('The people in your team did not load. Try again in a moment.')
const REMOVE_ERRORS = changeErrors('We could not tell if they were removed. Reload the page to check.')
const ROLE_ERRORS = changeErrors('We could not tell if the role was changed. Reload the page to check.')

/** Shown to search in once a list is too long to take in at a glance. */
const SEARCH_FROM = 9

/** The newest training that applies to the person, which is what a manager asks about first. */
function latestTraining(member: TeamMemberRecord, report: TeamReport) {
  const record = member.training.find((candidate) => candidate.status !== 'not_expected')
  const period = record && report.training.find((candidate) => candidate.id === record.periodId)
  return record && period ? { record, period } : null
}

function Manage({ member, owner, onRemoved }: { member: TeamMemberRecord; owner: boolean; onRemoved: () => void }) {
  const remove = useTeamChange({ change: (api, id: string) => api.removeTeamMember(id), answer: asReport, onDone: onRemoved })
  const role = useTeamChange({ change: (api, next: 'manager' | 'member') => api.setTeamMemberRole(member.id, next), answer: asReport })
  const next = member.role === 'manager' ? 'member' : 'manager'
  return (
    <div className="flex flex-col gap-3">
      {owner && (
        <div className="flex flex-col items-start gap-2">
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            disabled={role.isPending}
            aria-busy={role.isPending}
            onClick={() => {
              role.mutate(next)
            }}
          >
            {role.isPending ? 'Saving' : next === 'manager' ? 'Make a manager' : 'Make a member'}
          </button>
          <p className="caption-2 text-ink-muted">
            {next === 'manager' ? 'Managers see everyone’s record, invite people, assign training and remove members.' : 'They keep their place in the team and stop seeing other people’s records.'}
          </p>
          {role.isError && <ErrorMessage error={describeError(role.error, ROLE_ERRORS)} />}
        </div>
      )}
      <ConfirmAction
        action="Remove from the team"
        actionLabel={`Remove ${member.name} from the team`}
        question={`Remove ${member.name}?`}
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

function Person({ member, report, me, owner, onRemoved }: { member: TeamMemberRecord; report: TeamReport; me: string; owner: boolean; onRemoved: () => void }) {
  const [open, setOpen] = useState(false)
  const panelId = useId()
  const nameId = useId()
  const latest = latestTraining(member, report)
  // As the API decides it: a manager removes members, the owner managers too, and nobody the owner or themselves.
  const manageable = member.id !== me && member.role !== 'owner' && (owner || member.role === 'member')
  const Caret = open ? CaretUpIcon : CaretDownIcon
  return (
    <li aria-labelledby={nameId} className="flex flex-col gap-4 py-6">
      <div className="grid grid-cols-[1fr_auto] items-start gap-x-4 gap-y-3 md:grid-cols-[4fr_5fr_3fr]">
        <div className="flex min-w-0 flex-col gap-1">
          <p id={nameId} className="title-1 wrap-anywhere">
            {member.name}
            {member.id === me && <span className="text-ink-muted"> (you)</span>}
          </p>
          <p className="caption-2 text-ink-muted">
            {ROLE_LABELS[member.role]}, <span className="whitespace-nowrap">joined {formatDay(member.joinedOn)}</span>
          </p>
        </div>
        <div className="flex flex-wrap justify-end gap-2 md:order-last">
          <Link to={`/app/team/report/${member.id}`} className="btn btn-secondary btn-sm" aria-label={`Record of ${member.name}`}>
            Record
          </Link>
          {manageable && (
            <button
              type="button"
              className="btn btn-ghost btn-sm"
              aria-expanded={open}
              aria-controls={panelId}
              aria-label={`Manage ${member.name}`}
              onClick={() => {
                setOpen((value) => !value)
              }}
            >
              Manage
              <Caret aria-hidden size={16} weight="bold" />
            </button>
          )}
        </div>
        <div className="col-span-2 flex flex-col gap-1 md:col-span-1">
          {latest && (
            <p className="flex flex-col gap-1">
              <Status status={latest.record.status} completedOn={latest.record.completedOn} />
              <span className="body-6 text-ink-muted">
                {trainingTitle(latest.period)}, due {formatDay(latest.period.dueOn)}
              </span>
            </p>
          )}
          <p className="body-6 text-ink-muted tabular-nums">
            {member.lastActiveOn ? `${rounds(member.rounds)} finished, the last on ${formatDay(member.lastActiveOn)}` : 'No round finished yet'}
          </p>
        </div>
      </div>
      <div id={panelId} hidden={!open}>
        {open && <Manage member={member} owner={owner} onRemoved={onRemoved} />}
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
  const wanted = search.trim().toLocaleLowerCase()
  const shown = members.filter((member) => member.name.toLocaleLowerCase().includes(wanted))
  return (
    <>
      <PageHeader title="People" description="Who is in the team and what they have done since joining.">
        <Link to="/app/team/invitations" className="btn btn-primary btn-sm self-start">
          <UserPlusIcon aria-hidden size={18} weight="bold" />
          Invite people
        </Link>
      </PageHeader>
      {!report.data ? (
        <LoadError error={report.error} copy={ERRORS} onRetry={() => void report.refetch()} />
      ) : (
        <>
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
                <Person key={member.id} member={member} report={report.data} me={membership.me.id} owner={isOwner(membership)} onRemoved={() => count.current?.focus()} />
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
