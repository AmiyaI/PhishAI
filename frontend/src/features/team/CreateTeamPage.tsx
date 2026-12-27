import { useState, useRef, type SubmitEvent } from 'react'
import { Link, useNavigate } from 'react-router'
import { describeError } from '../../api/errorMessage.ts'
import type { CreateTeamRequest } from '../../api/types.ts'
import { ErrorMessage } from '../../components/ErrorMessage.tsx'
import { Field } from '../../components/Field.tsx'
import { PageHeader } from '../../layout/PageHeader.tsx'
import { browserTimeZone } from '../round/roundState.ts'
import type { Arrival } from './arrival.ts'
import { DISCLOSURE } from './disclosure.ts'
import { DisclosureLists } from './DisclosureLists.tsx'
import { changeErrors } from './errors.ts'
import { JOIN_PATH, pendingInvitation } from './invitationLink.ts'
import { NAME_REFUSED, nameError } from './membership.ts'
import { Notice } from './Notice.tsx'
import { BusyButton, Section } from './parts.tsx'
import { asTeam, useTeamChange } from './queries.ts'

const ERRORS = changeErrors('We could not tell if your team was created. Reload the page before trying again.', {
  already_in_team: 'You are in a team already. Reload the page to see it.',
  validation_error: NAME_REFUSED,
})

/** The team page of a person who is in no team: what a team is for, and the form to start one. */
export function CreateTeamPage() {
  const [name, setName] = useState('')
  const [displayName, setDisplayName] = useState('')
  const [errors, setErrors] = useState<{ name?: string | null; displayName?: string | null }>({})
  const nameRef = useRef<HTMLInputElement>(null)
  const displayNameRef = useRef<HTMLInputElement>(null)
  const timeZone = browserTimeZone()
  const navigate = useNavigate()
  const create = useTeamChange({
    change: (api, body: CreateTeamRequest) => api.createTeam(body),
    answer: asTeam,
    // The whole page changes under the button that was pressed, so the new one says what happened and takes focus.
    onDone: (_, { name: team }) => {
      void navigate('/app/team', { replace: true, state: { notice: `${team} is ready. Two steps are left: invite your people, and assign the first training.` } satisfies Arrival })
    },
  })

  function onSubmit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault()
    if (create.isPending) return
    const next = { name: nameError(name, 'a name for the team'), displayName: nameError(displayName, 'your name') }
    setErrors(next)
    const invalid = next.name ? nameRef.current : next.displayName ? displayNameRef.current : null
    if (invalid) {
      invalid.focus()
      return
    }
    create.mutate({ name: name.trim(), displayName: displayName.trim(), timeZone, disclosureVersion: DISCLOSURE.version })
  }

  return (
    <div className="flex flex-col gap-10">
      <PageHeader title="Team" description="Train together. Assign practice rounds, see who has done them, and keep a dated record you can print or download." />
      <Notice />
      {pendingInvitation() !== null && (
        <Section title="You have an invitation">
          <p className="body-6 text-ink-muted">You opened an invitation link in this tab. You can be in one team at a time.</p>
          <Link to={JOIN_PATH} className="btn btn-primary btn-sm self-start">
            See the invitation
          </Link>
        </Section>
      )}
      <Section title="Start a team">
        <form noValidate onSubmit={onSubmit} aria-busy={create.isPending} className="flex max-w-md flex-col gap-4">
          {create.isError && <ErrorMessage error={describeError(create.error, ERRORS)} />}
          <Field
            ref={nameRef}
            label="Team name"
            name="team-name"
            autoComplete="organization"
            maxLength={60}
            value={name}
            error={errors.name ?? null}
            hint="The people you invite see it, and it is on every report."
            onChange={(event) => {
              setName(event.target.value)
            }}
          />
          <Field
            ref={displayNameRef}
            label="Your name"
            name="display-name"
            autoComplete="name"
            maxLength={60}
            value={displayName}
            error={errors.displayName ?? null}
            hint="How you appear to the team. You are in its reports too."
            onChange={(event) => {
              setDisplayName(event.target.value)
            }}
          />
          {timeZone !== 'Etc/Unknown' && <p className="caption-2 text-ink-muted">Due dates will follow this device’s time zone, {timeZone.replaceAll('_', ' ')}.</p>}
          <BusyButton type="submit" className="btn btn-primary self-start" busy={create.isPending} busyLabel="Creating your team">
            Create team
          </BusyButton>
        </form>
      </Section>
      <Section title="What managers see about each person" intro="Everyone reads this before they join. It is true for you as well." wide>
        <DisclosureLists />
      </Section>
      <Section title="Were you invited to a team?">
        <p className="body-6 text-ink-muted">Open the link you were sent. PhishAI does not email invitations, so ask the person who runs the team for it.</p>
      </Section>
    </div>
  )
}
