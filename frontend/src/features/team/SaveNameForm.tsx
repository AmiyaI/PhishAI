import { useRef, useState, type SubmitEvent } from 'react'
import type { ApiCalls } from '../../api/client.ts'
import { describeError, type ErrorCopy } from '../../api/errorMessage.ts'
import type { MyTeam } from '../../api/types.ts'
import { ErrorMessage } from '../../components/ErrorMessage.tsx'
import { Field } from '../../components/Field.tsx'
import { Message } from '../../components/Message.tsx'
import { nameError } from './membership.ts'
import { BusyButton } from './parts.tsx'
import { asTeam, useTeamChange } from './queries.ts'

type Props = {
  /** The name as it is now. */
  name: string
  label: string
  field: string
  autoComplete: string
  hint: string
  /** What to ask for when the field is empty: "Enter your name." */
  what: string
  saved: string
  copy: ErrorCopy
  change: (api: ApiCalls, name: string) => Promise<MyTeam>
  /** Something to consider about the name as it is typed, which does not stop it. */
  noteOn?: (typed: string) => string | null
}

/** A name that is there already and can be changed: the team's, or the person's own in it. */
export function SaveNameForm({ name, label, field, autoComplete, hint, what, saved, copy, change, noteOn }: Props) {
  // What was typed since the last save, or null: the field then shows the name as it is, whoever changed it.
  const [typed, setTyped] = useState<string | null>(null)
  const [invalid, setInvalid] = useState<string | null>(null)
  const input = useRef<HTMLInputElement>(null)
  const save = useTeamChange({
    change,
    answer: asTeam,
    onDone: () => {
      setTyped(null)
    },
  })
  const value = typed ?? name
  const same = value.trim() === name
  const note = same ? null : noteOn?.(value)

  function onSubmit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault()
    if (save.isPending || same) return
    const problem = nameError(value, what)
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
        label={label}
        name={field}
        autoComplete={autoComplete}
        maxLength={60}
        value={value}
        error={invalid}
        hint={hint}
        onChange={(event) => {
          setTyped(event.target.value)
        }}
      />
      {note && <Message tone="note">{note}</Message>}
      {save.isError && <ErrorMessage error={describeError(save.error, copy)} />}
      {save.isSuccess && typed === null && <Message tone="success">{saved}</Message>}
      <BusyButton type="submit" className="btn btn-secondary btn-sm self-start" busy={save.isPending} busyLabel="Saving" locked={same}>
        Save name
      </BusyButton>
    </form>
  )
}
