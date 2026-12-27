import { CheckCircleIcon, CircleDashedIcon, ClockIcon, MinusCircleIcon, WarningCircleIcon, type Icon } from '@phosphor-icons/react'
import { useEffect, useId, useRef, useState, type ReactNode } from 'react'
import { describeError, type ErrorCopy } from '../../api/errorMessage.ts'
import type { TeamTrainingStatus } from '../../api/types.ts'
import { ErrorMessage } from '../../components/ErrorMessage.tsx'
import { statusWithDay } from './format.ts'

export function Section({ title, children, aside }: { title: string; children: ReactNode; aside?: ReactNode }) {
  const headingId = useId()
  return (
    <section aria-labelledby={headingId} className="flex flex-col gap-4 rounded-2xl bg-surface p-4 sm:p-6">
      <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
        <h2 id={headingId} className="title-2">
          {title}
        </h2>
        {aside}
      </div>
      {children}
    </section>
  )
}

const STATUS: Record<TeamTrainingStatus, { icon: Icon; colour: string }> = {
  done: { icon: CheckCircleIcon, colour: 'text-success' },
  done_late: { icon: CheckCircleIcon, colour: 'text-success' },
  to_do: { icon: ClockIcon, colour: 'text-accent-ink' },
  not_done: { icon: WarningCircleIcon, colour: 'text-warning' },
  not_expected: { icon: MinusCircleIcon, colour: 'text-ink-muted' },
}

/** Whether a training was done, in words; the icon and its colour only repeat them. */
export function Status({ status, completedOn }: { status: TeamTrainingStatus; completedOn?: string | undefined }) {
  const { icon: Mark, colour } = STATUS[status]
  return (
    <span className="inline-flex items-baseline gap-1 caption-1">
      <Mark aria-hidden size={16} weight="fill" className={`shrink-0 self-center ${colour}`} />
      {statusWithDay(status, completedOn)}
    </span>
  )
}

/** How much of something is done; the words beside it carry the numbers. */
export function Bar({ done, of }: { done: number; of: number }) {
  return (
    <div aria-hidden className="h-2 w-full overflow-hidden rounded-full bg-surface-3">
      <div className="bar-fill h-full w-full origin-left rounded-full bg-accent" style={{ transform: `scaleX(${String(of > 0 ? done / of : 0)})` }} />
    </div>
  )
}

export function Empty({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="flex flex-col items-start gap-3 rounded-xl border border-line p-4">
      <p className="flex items-center gap-2 title-3">
        <CircleDashedIcon aria-hidden size={20} weight="bold" className="shrink-0 text-ink-muted" />
        {title}
      </p>
      {children}
    </div>
  )
}

/** A page of the team that is still being read. */
export function TeamSkeleton({ label }: { label: string }) {
  return (
    <div role="status" aria-label={label} className="flex flex-col gap-6">
      {/* Bones, hidden from screen readers; the status carries the label. */}
      <div aria-hidden className="flex flex-col gap-6">
        <div className="flex flex-col gap-3">
          <div className="skeleton h-9 w-64 max-w-full" />
          <div className="skeleton h-5 w-full max-w-md" />
        </div>
        <div className="skeleton h-48 w-full rounded-2xl" />
        <div className="skeleton h-32 w-full rounded-2xl" />
      </div>
    </div>
  )
}

export function LoadError({ error, copy, onRetry }: { error: unknown; copy: ErrorCopy; onRetry: () => void }) {
  return (
    <ErrorMessage
      error={describeError(error, copy)}
      action={
        <button type="button" className="btn btn-secondary btn-sm" onClick={onRetry}>
          Try again
        </button>
      }
    />
  )
}

type ConfirmProps = {
  /** The button that opens the question, and its name for screen readers when the visible words need a name beside them. */
  action: string
  actionLabel?: string
  question: string
  /** What happens, so nobody finds out after. */
  children: ReactNode
  confirm: string
  pendingLabel: string
  keep?: string
  pending: boolean
  error: unknown
  copy: ErrorCopy
  /** Refuses to go on, for example until a name is typed. */
  ready?: boolean
  onConfirm: () => void
  onOpen?: () => void
}

/**
 * A change that cannot be taken back asks first, in place. Opening it moves focus to the question
 * and closing it back to the button, so a keyboard or a screen reader is never left where nothing is.
 */
export function ConfirmAction({ action, actionLabel, question, children, confirm, pendingLabel, keep = 'Cancel', pending, error, copy, ready = true, onConfirm, onOpen }: ConfirmProps) {
  const [open, setOpen] = useState(false)
  const questionId = useId()
  const questionRef = useRef<HTMLParagraphElement>(null)
  const triggerRef = useRef<HTMLButtonElement>(null)
  const closed = useRef(false)
  useEffect(() => {
    if (open) questionRef.current?.focus()
    else if (closed.current) triggerRef.current?.focus()
    closed.current = false
  }, [open])

  if (!open) {
    return (
      <button
        ref={triggerRef}
        type="button"
        className="btn btn-secondary btn-sm self-start"
        aria-label={actionLabel}
        onClick={() => {
          onOpen?.()
          setOpen(true)
        }}
      >
        {action}
      </button>
    )
  }
  return (
    <div role="group" aria-labelledby={questionId} className="flex w-full flex-col gap-3 rounded-xl border border-line bg-canvas p-4">
      <p ref={questionRef} id={questionId} tabIndex={-1} className="title-3 focus:outline-none">
        {question}
      </p>
      <div className="flex flex-col gap-3 body-6 text-ink-muted">{children}</div>
      {error !== null && error !== undefined && <ErrorMessage error={describeError(error, copy)} />}
      <div className="flex flex-wrap gap-2">
        <button type="button" className="btn btn-primary btn-sm" disabled={pending || !ready} aria-busy={pending} onClick={onConfirm}>
          {pending ? pendingLabel : confirm}
        </button>
        <button
          type="button"
          className="btn btn-ghost btn-sm"
          disabled={pending}
          onClick={() => {
            closed.current = true
            setOpen(false)
          }}
        >
          {keep}
        </button>
      </div>
    </div>
  )
}
