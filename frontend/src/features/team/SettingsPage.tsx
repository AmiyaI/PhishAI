import { useRef, useState, type SubmitEvent } from 'react'
import { Link, useNavigate } from 'react-router'
import { describeError } from '../../api/errorMessage.ts'
import type { TeamMemberRecord } from '../../api/types.ts'
import { ErrorMessage } from '../../components/ErrorMessage.tsx'
import { Field } from '../../components/Field.tsx'
import { Message } from '../../components/Message.tsx'
import { PageHeader } from '../../layout/PageHeader.tsx'
import { changeErrors, readErrors } from './errors.ts'
import { NAME_REFUSED, nameError, useMembership } from './membership.ts'
import { ConfirmAction, Empty, LoadError, Section } from './parts.tsx'
import { asTeam, useTeamChange, useTeamReport } from './queries.ts'

const RENAME_ERRORS = changeErrors('We could not tell if the name was saved. Reload the page to check.', { validation_error: NAME_REFUSED })
const TRANSFER_ERRORS = changeErrors('We could not tell if the team was handed over. Reload the page to check.', { conflict: 'They are not a manager any more. Make them one first.' })
const DELETE_ERRORS = changeErrors('We could not tell if the team was deleted. Reload the page to check.', { validation_error: 'That is not the team’s name. Type it as it is written above.' })
const MANAGERS_ERRORS = readErrors('The managers of your team did not load. Try again in a moment.')

function RenameForm({ name }: { name: string }) {
  const [value, setValue] = useState(name)
  const [invalid, setInvalid] = useState<string | null>(null)
  const input = useRef<HTMLInputElement>(null)
  const save = useTeamChange({ change: (api, next: string) => api.renameTeam(next), answer: asTeam, onDone: (data) => { setValue(data.team?.name ?? name) } })

  function onSubmit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault()
    if (save.isPending) return
    const problem = nameError(value, 'a name for the team')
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
        label="Team name"
        name="team-name"
        autoComplete="organization"
        maxLength={60}
        value={value}
        error={invalid}
        hint="Everyone in the team sees it, and it is on every report from now on."
        onChange={(event) => {
          setValue(event.target.value)
        }}
      />
      {save.isError && <ErrorMessage error={describeError(save.error, RENAME_ERRORS)} />}
      {save.isSuccess && <Message tone="success">The team’s name is saved.</Message>}
      <button type="submit" className="btn btn-secondary btn-sm self-start" disabled={save.isPending || value.trim() === name} aria-busy={save.isPending}>
        {save.isPending ? 'Saving' : 'Save name'}
      </button>
    </form>
  )
}

function HandOver({ manager, team }: { manager: TeamMemberRecord; team: string }) {
  const navigate = useNavigate()
  const transfer = useTeamChange({
    change: (api, id: string) => api.transferTeam(id),
    answer: asTeam,
    moveFirst: () => navigate('/app/team', { state: { notice: `${manager.name} owns ${team} now. You are a manager of it.` } }),
  })
  return (
    <li className="flex flex-col gap-2 rounded-xl border border-line p-4">
      <p className="title-3 wrap-anywhere">{manager.name}</p>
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
    <Section title="Hand over the team">
      <p className="body-6 text-ink-muted">A team has one owner. Hand it to a manager if someone else should run it, or before you leave.</p>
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
        <ul className="flex flex-col gap-3">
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
    moveFirst: () => navigate('/app/team', { state: { notice: `${team} is deleted.` } }),
  })
  return (
    <Section title="Delete the team">
      <ConfirmAction
        action="Delete this team"
        question={`Delete ${team} for everyone?`}
        confirm="Delete it for good"
        pendingLabel="Deleting"
        keep="Keep it"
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
        <RenameForm key={name} name={name} />
        <p className="caption-2 text-ink-muted">Due dates and days follow the time zone of {timeZone.replaceAll('_', ' ')}, where the team was created.</p>
      </Section>
      <HandOverSection team={name} />
      <DeleteSection team={name} />
    </>
  )
}
