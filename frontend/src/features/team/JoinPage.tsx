import { useQuery } from '@tanstack/react-query'
import { useEffect, useRef, useState, type SubmitEvent } from 'react'
import { Link, useLocation, useNavigate } from 'react-router'
import { ApiError } from '../../api/client.ts'
import { describeError } from '../../api/errorMessage.ts'
import { queryKeys } from '../../api/queryKeys.ts'
import type { JoinTeamRequest, TeamInvitationPreview } from '../../api/types.ts'
import { useApi } from '../../api/useApi.ts'
import { useSignedInUser } from '../../auth/useAuth.ts'
import { ErrorMessage } from '../../components/ErrorMessage.tsx'
import { Field } from '../../components/Field.tsx'
import { Message } from '../../components/Message.tsx'
import { PageHeader } from '../../layout/PageHeader.tsx'
import type { Arrival } from './arrival.ts'
import { DISCLOSURE } from './disclosure.ts'
import { DisclosureLists } from './DisclosureLists.tsx'
import { changeErrors, readErrors } from './errors.ts'
import { sameName } from './format.ts'
import { INVITATION_SECRET, forgetInvitation, pendingInvitation, rememberInvitation } from './invitationLink.ts'
import { NAME_REFUSED, nameError } from './membership.ts'
import { BusyButton, LoadError, Section, TeamSkeleton } from './parts.tsx'
import { asTeam, useTeamChange } from './queries.ts'

const PREVIEW_ERRORS = readErrors('The invitation did not load. Try again in a moment.')
const JOIN_ERRORS = changeErrors('We could not tell if you joined. Reload the page to check.', {
  invitation_not_valid: 'This link does not work any more. Ask for a new one.',
  team_full: 'The team has no free seat. Tell the person who invited you. The link still works once there is one.',
  already_in_team: 'You are in a team already. Leave it first, then open the link again.',
  validation_error: NAME_REFUSED,
})

function isNotValid(error: unknown): boolean {
  return error instanceof ApiError && error.code === 'invitation_not_valid'
}

function NoInvitation({ title, children }: { title: string; children: string }) {
  return (
    <>
      <PageHeader title={title} description={children} />
      <Link to="/app" className="btn btn-secondary self-start">
        Go to Home
      </Link>
    </>
  )
}

/** Everything a person is told comes before the button that joins: who runs the team, what they will see, and what they never will. */
function JoinForm({ token, preview }: { token: string; preview: TeamInvitationPreview }) {
  const navigate = useNavigate()
  const [name, setName] = useState('')
  const [invalid, setInvalid] = useState<string | null>(null)
  const input = useRef<HTMLInputElement>(null)
  const join = useTeamChange({
    change: (api, body: JoinTeamRequest) => api.joinTeam(body),
    answer: asTeam,
    onDone: () => {
      forgetInvitation()
      void navigate('/app/team', { replace: true, state: { notice: `You are in ${preview.name}.` } satisfies Arrival })
    },
  })

  function onSubmit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault()
    if (join.isPending) return
    const problem = nameError(name, 'your name')
    setInvalid(problem)
    if (problem) {
      input.current?.focus()
      return
    }
    join.mutate({ token, displayName: name.trim(), disclosureVersion: DISCLOSURE.version })
  }

  return (
    <>
      <PageHeader title={`Join ${preview.name}`} description={`${preview.owner} runs this team on PhishAI. Read what its managers will see before you decide.`} />
      <Section title="What you share by joining" wide>
        <DisclosureLists />
      </Section>
      <Section title="Join the team">
        <form noValidate onSubmit={onSubmit} aria-busy={join.isPending} className="flex max-w-md flex-col gap-4">
          {join.isError && <ErrorMessage error={describeError(join.error, JOIN_ERRORS)} />}
          <Field
            ref={input}
            label="Your name"
            name="display-name"
            autoComplete="name"
            maxLength={60}
            value={name}
            error={invalid}
            hint="Use the name your team knows you by. It is on your record, and you can change it later."
            onChange={(event) => {
              setName(event.target.value)
            }}
          />
          {/* The one name a person who is not in the team may know. Two people can share it, so it is said and not refused. */}
          {sameName(name, preview.owner) && <Message tone="note">{preview.owner} runs this team. If you share the name, add something that tells you apart, such as an initial.</Message>}
          <p className="caption-2 text-ink-muted">Joining is your choice. If you do not recognize this team or {preview.owner}, do not join.</p>
          <div className="flex flex-wrap gap-2">
            <BusyButton type="submit" className="btn btn-primary" busy={join.isPending} busyLabel="Joining">
              Join the team
            </BusyButton>
            <button
              type="button"
              className="btn btn-ghost"
              disabled={join.isPending}
              onClick={() => {
                forgetInvitation()
                void navigate('/app')
              }}
            >
              Not now
            </button>
          </div>
        </form>
      </Section>
    </>
  )
}

/** Where an invitation link leads once the person is signed in. */
export function JoinPage() {
  return (
    <div className="team-pages flex flex-col gap-10 wrap-anywhere">
      <Invitation />
    </div>
  )
}

function Invitation() {
  const api = useApi()
  const { userId } = useSignedInUser()
  const { hash } = useLocation()
  const [atOpen] = useState(pendingInvitation)
  // main.tsx took the secret out of the address before this page. A second link opened in a tab that is already
  // here changes only what is after the #, so the router brings it instead, and it is taken out the same way.
  const typed = hash.slice(1)
  const token = hash === '' ? atOpen : INVITATION_SECRET.test(typed) ? typed : null
  useEffect(() => {
    if (hash !== '') rememberInvitation(window)
  }, [hash])
  const preview = useQuery({
    queryKey: [...queryKeys.allTeam(userId), 'invitation', token],
    queryFn: () => api.previewTeamInvitation(token ?? ''),
    enabled: token !== null,
    // A link can be withdrawn or used up at any moment, so what it leads to is asked for each time.
    staleTime: 0,
    gcTime: 0,
  })
  const notValid = isNotValid(preview.error)
  useEffect(() => {
    if (notValid) forgetInvitation()
  }, [notValid])

  if (token === null) {
    return <NoInvitation title="No invitation here">Open the whole link you were sent. If it was cut short, ask for it again.</NoInvitation>
  }
  if (notValid) {
    return <NoInvitation title="This link does not work">It may have expired, been used up or been withdrawn. Ask the person who sent it for a new one.</NoInvitation>
  }
  if (!preview.data) {
    if (!preview.isError) return <TeamSkeleton label="Loading the invitation" />
    return (
      <>
        <PageHeader title="Your invitation" description="We could not read it yet." />
        <LoadError error={preview.error} copy={PREVIEW_ERRORS} onRetry={() => void preview.refetch()} />
      </>
    )
  }
  if (preview.data.membership === 'this_team') {
    return (
      <>
        <PageHeader title={`You are in ${preview.data.name}`} description="There is nothing more to do with this link." />
        <Link to="/app/team" className="btn btn-primary self-start" onClick={forgetInvitation}>
          Open your team
        </Link>
      </>
    )
  }
  if (preview.data.membership === 'other_team') {
    return (
      <>
        <PageHeader title={`You are invited to ${preview.data.name}`} description="You are in another team, and a person can be in one at a time. To join this one, leave or delete the other first. This tab keeps the invitation until then." />
        <Link to="/app/team" className="btn btn-primary self-start">
          Open your team
        </Link>
      </>
    )
  }
  return <JoinForm token={token} preview={preview.data} />
}
