import { CheckIcon, CopyIcon } from '@phosphor-icons/react'
import { useEffect, useId, useRef, useState, type SubmitEvent } from 'react'
import { describeError } from '../../api/errorMessage.ts'
import type { CreateTeamInvitationRequest, TeamInvitation } from '../../api/types.ts'
import { ErrorMessage } from '../../components/ErrorMessage.tsx'
import { Field } from '../../components/Field.tsx'
import { SegmentedRadio } from '../../components/SegmentedRadio.tsx'
import { Segments } from '../../components/TrainingProgress.tsx'
import { PageHeader } from '../../layout/PageHeader.tsx'
import { changeErrors, readErrors } from './errors.ts'
import { formatInstant, people } from './format.ts'
import { invitationUrl } from './invitationLink.ts'
import { useMembership } from './membership.ts'
import { BusyButton, ConfirmAction, Empty, LoadError, Section, TeamSkeleton } from './parts.tsx'
import { asInvitations, asOther, useTeamChange, useTeamInvitations } from './queries.ts'

const ERRORS = readErrors('The invitation links did not load. Try again in a moment.')
const CREATE_ERRORS = changeErrors('We could not tell if a link was made. Reload the page: if a new one is listed below, withdraw it and make another.', {
  validation_error: 'Use 1 to 250 people, and a note of up to 60 letters on one line.',
  conflict: 'This team has as many open links as it can have. Withdraw one first.',
})
const REVOKE_ERRORS = changeErrors('We could not tell if the link was withdrawn. Reload the page to check.')

type Days = '1' | '7' | '14' | '30'
const EXPIRY: readonly { value: Days; label: string }[] = [
  { value: '1', label: '1 day' },
  { value: '7', label: '7 days' },
  { value: '14', label: '14 days' },
  { value: '30', label: '30 days' },
]
const MAX_USES = 250

/** The seats in words, and what they mean for a link that lets in more people than there is room for. */
function seatsLine(left: number, uses: number): string {
  const seats = left === 1 ? 'The team has 1 seat left' : `The team has ${String(left)} seats left`
  return uses > left ? `${seats}, so only ${String(left)} can join now.` : `${seats}.`
}

/** The new link, once: the server keeps only a hash of it, so nobody can show it again. */
function NewLink({ url, invitation, seatsLeft, timeZone }: { url: string; invitation: TeamInvitation; seatsLeft: number; timeZone: string }) {
  const [copied, setCopied] = useState<'no' | 'yes' | 'failed'>('no')
  const heading = useRef<HTMLHeadingElement>(null)
  const box = useRef<HTMLInputElement>(null)
  const boxId = useId()
  useEffect(() => {
    heading.current?.focus()
  }, [url])
  async function copy() {
    try {
      await navigator.clipboard.writeText(url)
      setCopied('yes')
    } catch {
      // No permission or no clipboard: the link is selected, so the person copies it themselves.
      setCopied('failed')
      box.current?.focus()
      box.current?.select()
    }
  }
  return (
    <div className="flex flex-col gap-3 rounded-2xl border border-success bg-canvas p-4 sm:p-6">
      <h3 ref={heading} tabIndex={-1} className="title-1 focus:outline-none">
        Your link is ready. Copy it now
      </h3>
      <p className="body-6 text-ink-muted">
        It is shown once. {invitation.maxUses === 1 ? '1 person' : `Up to ${people(invitation.maxUses)}`} can join with it until {formatInstant(invitation.expiresAt, timeZone)}. {invitation.maxUses > seatsLeft ? `${seatsLine(seatsLeft, invitation.maxUses)} ` : ''}Send it only to the people you want in the team: whoever opens it can join.
      </p>
      <div className="flex flex-wrap items-end gap-2">
        <div className="flex min-w-0 flex-1 basis-64 flex-col gap-2">
          <label htmlFor={boxId} className="title-4">
            Invitation link
          </label>
          <input
            ref={box}
            id={boxId}
            className="field"
            readOnly
            value={url}
            onFocus={(event) => {
              event.target.select()
            }}
          />
        </div>
        <button type="button" className="btn btn-primary" onClick={() => void copy()}>
          {copied === 'yes' ? <CheckIcon aria-hidden size={18} weight="bold" /> : <CopyIcon aria-hidden size={18} weight="bold" />}
          {copied === 'yes' ? 'Copied' : 'Copy link'}
        </button>
      </div>
      <p role="status" className="caption-2 text-ink-muted">
        {copied === 'yes' ? 'The link is copied. Paste it into an email or a chat to your people.' : copied === 'failed' ? 'Your browser did not allow copying. The link is selected, so copy it yourself.' : ''}
      </p>
    </div>
  )
}

function InviteForm({ seatsLeft, timeZone }: { seatsLeft: number; timeZone: string }) {
  const [label, setLabel] = useState('')
  const [uses, setUses] = useState('1')
  const [days, setDays] = useState<Days>('7')
  const [invalid, setInvalid] = useState<string | null>(null)
  const usesRef = useRef<HTMLInputElement>(null)
  const create = useTeamChange({
    change: (api, body: CreateTeamInvitationRequest) => api.createTeamInvitation(body),
    answer: asOther,
    onDone: () => {
      setLabel('')
    },
  })

  function onSubmit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault()
    if (create.isPending) return
    const wanted = /^\d{1,3}$/.test(uses.trim()) ? Number(uses) : 0
    const valid = wanted >= 1 && wanted <= MAX_USES
    setInvalid(valid ? null : `Enter a number from 1 to ${String(MAX_USES)}.`)
    if (!valid) {
      usesRef.current?.focus()
      return
    }
    create.mutate({ ...(label.trim() ? { label: label.trim() } : {}), expiresInDays: Number(days), maxUses: wanted })
  }

  return (
    <>
      <form noValidate onSubmit={onSubmit} aria-busy={create.isPending} className="flex flex-col gap-4">
        <div className="grid max-w-2xl gap-4 sm:grid-cols-2">
          <Field
            ref={usesRef}
            label="How many people can use it"
            name="max-uses"
            type="number"
            inputMode="numeric"
            min={1}
            max={MAX_USES}
            value={uses}
            error={invalid}
            hint={seatsLine(seatsLeft, Number(uses) || 0)}
            onChange={(event) => {
              setUses(event.target.value)
            }}
          />
          <Field
            label="Note for yourself (optional)"
            name="label"
            autoComplete="off"
            maxLength={60}
            value={label}
            hint="Who the link is for. Only managers see it."
            onChange={(event) => {
              setLabel(event.target.value)
            }}
          />
        </div>
        <SegmentedRadio legend="Works for" name="expires-in" options={EXPIRY} value={days} onChange={setDays} wrap />
        {create.isError && <ErrorMessage error={describeError(create.error, CREATE_ERRORS)} />}
        <BusyButton type="submit" className="btn btn-primary self-start" busy={create.isPending} busyLabel="Making the link">
          Make a link
        </BusyButton>
      </form>
      {create.data && <NewLink key={create.data.invitation.id} url={invitationUrl(window.location.origin, create.data.token)} invitation={create.data.invitation} seatsLeft={seatsLeft} timeZone={timeZone} />}
    </>
  )
}

function Invitation({ invitation, timeZone, onRevoked }: { invitation: TeamInvitation; timeZone: string; onRevoked: () => void }) {
  const revoke = useTeamChange({ change: (api, id: string) => api.revokeTeamInvitation(id), answer: asInvitations, onDone: onRevoked })
  const name = invitation.label ?? 'Link without a note'
  const left = invitation.maxUses - invitation.uses
  return (
    <li className="flex flex-col gap-3 py-6 last:pb-0">
      <div className="flex flex-col gap-1">
        <p className="title-1 wrap-anywhere">{name}</p>
        <p className="body-6 text-ink-muted tabular-nums">
          Used {invitation.uses} of {invitation.maxUses === 1 ? '1 time' : `${String(invitation.maxUses)} times`}. {left === 0 ? 'It is used up.' : `It stops working on ${formatInstant(invitation.expiresAt, timeZone)}.`}
        </p>
      </div>
      <ConfirmAction
        action={left === 0 ? 'Take it off the list' : 'Withdraw'}
        actionLabel={left === 0 ? `Take it off the list: ${name}` : `Withdraw the link: ${name}`}
        question={left === 0 ? 'Take this link off the list?' : 'Withdraw this link?'}
        confirm={left === 0 ? 'Take it off' : 'Withdraw it'}
        pendingLabel="Withdrawing"
        keep="Keep it"
        pending={revoke.isPending}
        error={revoke.error}
        copy={REVOKE_ERRORS}
        onOpen={revoke.reset}
        onConfirm={() => {
          revoke.mutate(invitation.id)
        }}
      >
        <p>{left === 0 ? 'The people who joined with it stay in the team.' : 'It stops working at once. The people who joined with it stay in the team.'}</p>
      </ConfirmAction>
    </li>
  )
}

export function InvitationsPage() {
  const { timeZone } = useMembership()
  const invitations = useTeamInvitations()
  const listHeading = useRef<HTMLParagraphElement>(null)
  if (!invitations.data && !invitations.isError) return <TeamSkeleton label="Loading the invitation links" />
  const seats = invitations.data?.seats
  const seatsLeft = seats ? Math.max(0, seats.limit - seats.used) : 0
  return (
    <>
      <PageHeader title="Invitations" description="People join with a link you send them yourself. PhishAI emails nobody." />
      {!invitations.data || !seats ? (
        <LoadError error={invitations.error} copy={ERRORS} onRetry={() => void invitations.refetch()} />
      ) : (
        <>
          <Section title="Seats" intro="Everyone in the team takes a seat, you included. A seat is free again when someone leaves.">
            <p className="title-1 tabular-nums">
              {seats.used} of {seats.limit} in use
            </p>
            <Segments done={Math.min(seats.used, seats.limit)} of={seats.limit} tone="use" />
          </Section>
          <Section title="Make an invitation link">
            {seatsLeft === 0 ? (
              <Empty title="Every seat is taken">
                <p className="body-6 text-ink-muted">Nobody can join until someone leaves or is removed.</p>
              </Empty>
            ) : (
              <InviteForm seatsLeft={seatsLeft} timeZone={timeZone} />
            )}
          </Section>
          <Section title="Links you can withdraw" intro="Someone who leaves and joins again uses a link twice.">
            <p ref={listHeading} role="status" tabIndex={-1} className={invitations.data.invitations.length === 0 ? 'sr-only' : 'title-1 tabular-nums focus:outline-none'}>
              {invitations.data.invitations.length === 0 ? 'No links' : invitations.data.invitations.length === 1 ? '1 link' : `${String(invitations.data.invitations.length)} links`}
            </p>
            {invitations.data.invitations.length === 0 ? (
              <Empty title="No link is open">
                <p className="body-6 text-ink-muted">A link is listed here from the moment you make it until it expires.</p>
              </Empty>
            ) : (
              <ul className="flex flex-col divide-y divide-line line-above">
                {invitations.data.invitations.map((invitation) => (
                  <Invitation key={invitation.id} invitation={invitation} timeZone={timeZone} onRevoked={() => listHeading.current?.focus()} />
                ))}
              </ul>
            )}
          </Section>
        </>
      )}
    </>
  )
}
