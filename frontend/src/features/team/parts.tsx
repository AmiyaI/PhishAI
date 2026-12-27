import { CaretDownIcon, CheckCircleIcon, CircleDashedIcon, ClockIcon, MinusCircleIcon, WarningCircleIcon, type Icon } from '@phosphor-icons/react'
import { useEffect, useId, useRef, useState, type ReactNode } from 'react'
import { describeError, type ErrorCopy } from '../../api/errorMessage.ts'
import type { TeamTrainingStatus } from '../../api/types.ts'
import { ErrorMessage } from '../../components/ErrorMessage.tsx'
import { statusWithDay } from './format.ts'

type SectionProps = { title: string; intro?: ReactNode; children: ReactNode }

/**
 * A part of a team page, kept apart by a line and room instead of a box. On a wide screen its heading
 * stands beside what it is about, as on the public pages; `wide` puts it above, for lists that need the width.
 */
export function Section({ title, intro, children, wide = false }: SectionProps & { wide?: boolean }) {
  const headingId = useId()
  return (
    <section aria-labelledby={headingId} className={`grid gap-6 line-above pt-8 ${wide ? '' : 'lg:grid-cols-12 lg:gap-8'}`}>
      <div className={`flex flex-col gap-2 self-start ${wide ? '' : 'lg:col-span-4'}`}>
        <h2 id={headingId} className="heading-6 sm:heading-5">
          {title}
        </h2>
        {intro && <p className="max-w-prose body-6 text-ink-muted">{intro}</p>}
      </div>
      <div className={`flex min-w-0 flex-col gap-6 ${wide ? '' : 'lg:col-span-8'}`}>{children}</div>
    </section>
  )
}

/** The one thing a page is about, on the only surface of the page. */
export function Panel({ title, children, aside }: { title: string; children: ReactNode; aside?: ReactNode }) {
  const headingId = useId()
  return (
    <section aria-labelledby={headingId} className="flex flex-col gap-6 rounded-3xl bg-surface p-6 sm:p-8">
      <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-3">
        <h2 id={headingId} className="heading-6 sm:heading-5">
          {title}
        </h2>
        {aside}
      </div>
      {children}
    </section>
  )
}

/** Dated facts in a row, the value larger than its name. */
export function Facts({ facts }: { facts: readonly (readonly [string, ReactNode])[] }) {
  return (
    <dl className="grid grid-cols-2 gap-x-4 gap-y-6 sm:grid-cols-4">
      {facts.map(([term, value]) => (
        <div key={term} className="flex min-w-0 flex-col gap-1">
          <dt className="caption-2 text-ink-muted">{term}</dt>
          <dd className="title-2 wrap-anywhere tabular-nums">{value}</dd>
        </div>
      ))}
    </dl>
  )
}

/** Something to open in place, closed until it is asked for. */
export function Fold({ label, children }: { label: string; children: ReactNode }) {
  return (
    <details className="group">
      <summary className="inline-flex cursor-pointer list-none items-center gap-2 rounded-lg py-2 body-5 text-ink-muted transition-colors duration-300 ease-base hover:text-ink">
        <CaretDownIcon aria-hidden size={16} weight="bold" className="shrink-0 transition-transform duration-500 ease-base group-open:-scale-y-100" />
        {label}
      </summary>
      <div className="pt-2 pb-1">{children}</div>
    </details>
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

/** More parts than this would be thinner than a phone shows clearly. */
const MAX_SEGMENTS = 25

/** How many of a few are done, one part for each of them, the way a round's bar shows its messages. A larger team gets the plain bar. */
export function Segments({ done, of }: { done: number; of: number }) {
  if (of > MAX_SEGMENTS || of < 1) return <Bar done={done} of={of} />
  return (
    <div aria-hidden className="flex w-full gap-1">
      {Array.from({ length: of }, (_, index) => (
        <span key={index} className={`h-2 flex-1 rounded-full ${index < done ? 'bg-accent' : 'bg-surface-3'}`} />
      ))}
    </div>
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
    <div className="flex flex-col items-start gap-3">
      <p className="flex items-center gap-2 title-2">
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
        <div className="skeleton h-48 w-full rounded-3xl" />
        <div className="skeleton h-5 w-full max-w-lg" />
        <div className="skeleton h-5 w-full max-w-lg" />
        <div className="skeleton h-5 w-full max-w-lg" />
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
    <div role="group" aria-labelledby={questionId} className="flex w-full flex-col gap-3 rounded-2xl border border-line bg-canvas p-4 sm:p-6">
      <p ref={questionRef} id={questionId} tabIndex={-1} className="title-2 focus:outline-none">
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
