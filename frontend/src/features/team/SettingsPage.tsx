import { useState } from 'react'
import { Link, useNavigate } from 'react-router'
import type { TeamMemberRecord } from '../../api/types.ts'
import { Field } from '../../components/Field.tsx'
import { PageHeader } from '../../layout/PageHeader.tsx'
import { changeErrors, readErrors } from './errors.ts'
import type { Arrival } from './arrival.ts'
import { NAME_REFUSED, useMembership } from './membership.ts'
import { ConfirmAction, Empty, LoadError, Section } from './parts.tsx'
import { asTeam, useTeamChange, useTeamReport } from './queries.ts'
import { SaveNameForm } from './SaveNameForm.tsx'

const RENAME_ERRORS = changeErrors('We could not tell if the name was saved. Reload the page to check.', { validation_error: NAME_REFUSED })
const TRANSFER_ERRORS = changeErrors('We could not tell if the team was handed over. Reload the page to check.', { conflict: 'They are not a manager any more. Make them one first.' })
const DELETE_ERRORS = changeErrors('We could not tell if the team was deleted. Reload the page to check.', { validation_error: 'That is not the team’s name. Type it as it is written above.' })
const MANAGERS_ERRORS = readErrors('The managers of your team did not load. Try again in a moment.')

function HandOver({ manager, team }: { manager: TeamMemberRecord; team: string }) {
  const navigate = useNavigate()
  const transfer = useTeamChange({
    change: (api, id: string) => api.transferTeam(id),
    answer: asTeam,
    moveFirst: () => navigate('/app/team', { state: { notice: `${manager.name} owns ${team} now. You are a manager of it.`, place: 'manager' } satisfies Arrival }),
  })
  return (
    <li className="flex flex-col gap-3 py-6 first:pt-0 last:pb-0">
      <p className="title-1 wrap-anywhere">{manager.name}</p>
      <ConfirmAction
        action="Hand over the team"
        actionLabel={`Hand over the team to ${manager.name}`}
        question={`Hand ${team} over to ${manager.name}?`}
        confirm="Hand it over"
        pendingLabel="Handing over"
        pending={transfer.isPending}
        error={transfer.error}
        copy={TRANSFER_ERRORS}
        onOpen={transfer.reset}
        onConfirm={() => {
          transfer.mutate(manager.id)
        }}
      >
        <p>They decide roles, the name and whether the team is deleted. You become a manager and can then leave. Only they can hand it back.</p>
      </ConfirmAction>
    </li>
  )
}

function HandOverSection({ team }: { team: string }) {
  const report = useTeamReport()
  const managers = report.data?.members.filter((member) => member.role === 'manager')
  return (
    <Section title="Hand over the team" intro="A team has one owner. Hand it to a manager if someone else should run it, or before you leave.">
      {managers === undefined ? (
        report.isError ? (
          <LoadError error={report.error} copy={MANAGERS_ERRORS} onRetry={() => void report.refetch()} />
        ) : (
          <div role="status" aria-label="Loading the managers">
            <div aria-hidden className="skeleton h-16 w-full rounded-xl" />
          </div>
        )
      ) : managers.length === 0 ? (
        <Empty title="The team has no manager yet">
          <Link to="/app/team/people" className="btn btn-secondary btn-sm">
            Make someone a manager
          </Link>
        </Empty>
      ) : (
        <ul className="flex flex-col divide-y divide-line">
          {managers.map((manager) => (
            <HandOver key={manager.id} manager={manager} team={team} />
          ))}
        </ul>
      )}
    </Section>
  )
}

function DeleteSection({ team }: { team: string }) {
  const [typed, setTyped] = useState('')
  const navigate = useNavigate()
  const erase = useTeamChange({
    change: (api, name: string) => api.deleteTeam(name),
    answer: asTeam,
    moveFirst: () => navigate('/app/team', { state: { notice: `${team} is deleted.`, place: 'none' } satisfies Arrival }),
  })
  return (
    <Section title="Delete the team" intro="Everyone is out of it at once, and its records, training and activity log are gone for good.">
      <ConfirmAction
        action="Delete this team"
        question={`Delete ${team} for everyone?`}
        confirm="Delete it for good"
        pendingLabel="Deleting"
        keep="Keep it"
        danger
        pending={erase.isPending}
        error={erase.error}
        copy={DELETE_ERRORS}
        ready={typed.trim() === team}
        onOpen={() => {
          setTyped('')
          erase.reset()
        }}
        onConfirm={() => {
          erase.mutate(typed.trim())
        }}
      >
        <p>Everyone is out of the team, its links stop working, and its records, training and activity log are deleted. This cannot be undone. Print or download the report first if you need to keep it. Everyone’s own account and progress stay theirs.</p>
        <div className="max-w-md text-ink">
          <Field
            label={`Type ${team} to confirm`}
            name="confirm-name"
            autoComplete="off"
            value={typed}
            onChange={(event) => {
              setTyped(event.target.value)
            }}
          />
        </div>
      </ConfirmAction>
    </Section>
  )
}

export function SettingsPage() {
  const { name, timeZone } = useMembership()
  return (
    <>
      <PageHeader title="Settings" description="Only the owner sees this page." />
      <Section title="Name">
        <SaveNameForm
          name={name}
          label="Team name"
          field="team-name"
          autoComplete="organization"
          hint="Everyone in the team sees it, and it is on every report from now on."
          what="a name for the team"
          saved="The team’s name is saved."
          copy={RENAME_ERRORS}
          change={(api, next) => api.renameTeam(next)}
        />
        <p className="caption-2 text-ink-muted">Due dates and days follow the time zone of {timeZone.replaceAll('_', ' ')}, where the team was created.</p>
      </Section>
      <HandOverSection team={name} />
      <DeleteSection team={name} />
    </>
  )
}
