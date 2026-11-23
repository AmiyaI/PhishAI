import { CheckCircleIcon, ChartBarIcon, XCircleIcon } from '@phosphor-icons/react'
import { useQuery } from '@tanstack/react-query'
import { useId, type ReactNode } from 'react'
import { Link } from 'react-router'
import { queryKeys } from '../../api/queryKeys.ts'
import { useApi } from '../../api/useApi.ts'
import { useSignedInUser } from '../../auth/useAuth.ts'
import { describeError, type ErrorCopy } from '../../api/errorMessage.ts'
import { SCENARIO_TYPES, type Progress } from '../../api/types.ts'
import { ErrorMessage } from '../../components/ErrorMessage.tsx'
import { PageHeader } from '../../layout/PageHeader.tsx'
import { CHANNEL_LABELS, INDICATOR_LABELS } from '../../scenario/labels.ts'

const ERRORS: ErrorCopy = { fallback: 'Your progress did not load. Try again in a moment.' }
const DATE = new Intl.DateTimeFormat('en-US', { dateStyle: 'medium', timeStyle: 'short' })

function percent(part: number, whole: number): number {
  return whole === 0 ? 0 : Math.round((part / whole) * 100)
}

/** A plain CSS bar. The numbers beside it carry the meaning, so the bar itself is hidden from assistive tech. */
function Bar({ value, tone }: { value: number; tone: 'accent' | 'danger' }) {
  return (
    <div aria-hidden className="h-2 w-full overflow-hidden rounded-full bg-surface-3">
      <div
        className={`bar-fill h-full w-full origin-left rounded-full ${tone === 'accent' ? 'bg-accent' : 'bg-danger'}`}
        style={{ transform: `scaleX(${value / 100})` }}
      />
    </div>
  )
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  const id = useId()
  return (
    <section aria-labelledby={id} className="flex flex-col gap-4 rounded-2xl bg-surface p-4 sm:p-6">
      <h2 id={id} className="heading-6">
        {title}
      </h2>
      {children}
    </section>
  )
}

function Totals({ progress }: { progress: Progress }) {
  const stats = [
    { label: 'Scenarios answered', value: String(progress.totalAttempts) },
    { label: 'Accuracy', value: `${percent(progress.correctAttempts, progress.totalAttempts)}%` },
    { label: 'Current streak', value: String(progress.currentStreak) },
  ]
  return (
    <Section title="Totals">
      <dl className="grid gap-3 sm:grid-cols-3">
        {stats.map((stat) => (
          <div key={stat.label} className="flex flex-col-reverse gap-1 rounded-xl bg-surface-2 p-4">
            <dt className="caption-1 text-ink-muted">{stat.label}</dt>
            <dd className="heading-4 tabular-nums">{stat.value}</dd>
          </div>
        ))}
      </dl>
    </Section>
  )
}

function ByChannel({ progress }: { progress: Progress }) {
  return (
    <Section title="Accuracy by channel">
      <ul className="flex flex-col gap-4">
        {SCENARIO_TYPES.map((type) => {
          const stats = progress.byType[type]
          const accuracy = percent(stats.correct, stats.attempts)
          return (
            <li key={type} className="flex flex-col gap-2">
              <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
                <span className="title-3">{CHANNEL_LABELS[type]}</span>
                <span className="caption-2 text-ink-muted tabular-nums">
                  {stats.attempts === 0 ? 'Not started' : `${stats.correct} of ${stats.attempts} correct, ${accuracy}%`}
                  {' · '}Level {stats.difficulty} of 5
                </span>
              </div>
              <Bar value={accuracy} tone="accent" />
            </li>
          )
        })}
      </ul>
    </Section>
  )
}

function Weakest({ progress }: { progress: Progress }) {
  return (
    <Section title="Weakest warning signs">
      {progress.weakestIndicators.length === 0 ? (
        <p className="body-6 text-ink-muted">You have not missed a warning sign yet. New scenarios will keep testing you.</p>
      ) : (
        <ul className="flex flex-col gap-4">
          {progress.weakestIndicators.map((indicator) => (
            <li key={indicator.category} className="flex flex-col gap-2">
              <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
                <span className="title-4">{INDICATOR_LABELS[indicator.category]}</span>
                <span className="caption-2 text-ink-muted tabular-nums">
                  Missed {indicator.missed} of {indicator.seen}
                </span>
              </div>
              <Bar value={percent(indicator.missed, indicator.seen)} tone="danger" />
            </li>
          ))}
        </ul>
      )}
    </Section>
  )
}

function Recent({ progress }: { progress: Progress }) {
  const captionId = useId()
  return (
    <Section title="Recent attempts">
      <div className="overflow-x-auto">
        <table aria-labelledby={captionId} className="w-full min-w-80 border-collapse text-start">
          <caption id={captionId} className="sr-only">
            Recent attempts
          </caption>
          <thead>
            <tr className="caption-1 text-ink-muted">
              <th scope="col" className="py-2 pe-4 text-start">
                Channel
              </th>
              <th scope="col" className="py-2 pe-4 text-start">
                Result
              </th>
              <th scope="col" className="py-2 text-end">
                When
              </th>
            </tr>
          </thead>
          <tbody>
            {progress.recent.map((attempt) => (
              <tr key={attempt.scenarioId} className="body-6 odd:bg-surface-2">
                <td className="rounded-s-lg px-2 py-3">{CHANNEL_LABELS[attempt.type]}</td>
                <td className="px-2 py-3">
                  <span className="inline-flex items-center gap-2">
                    {attempt.correct ? (
                      <CheckCircleIcon aria-hidden size={16} weight="fill" className="text-success" />
                    ) : (
                      <XCircleIcon aria-hidden size={16} weight="fill" className="text-danger" />
                    )}
                    {attempt.correct ? 'Correct' : 'Missed'}
                  </span>
                </td>
                <td className="rounded-e-lg px-2 py-3 text-end text-ink-muted tabular-nums">
                  <time dateTime={attempt.attemptedAt}>{DATE.format(new Date(attempt.attemptedAt))}</time>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Section>
  )
}

function Empty() {
  return (
    <section aria-labelledby="empty-heading" className="flex flex-col items-start gap-4 rounded-2xl border border-line p-6 sm:p-8">
      <ChartBarIcon aria-hidden size={32} weight="duotone" className="text-accent-ink" />
      <h2 id="empty-heading" className="heading-5">
        No attempts yet
      </h2>
      <p className="body-3 text-ink-muted">
        Answer a few training scenarios and this page shows your accuracy for each channel and the warning signs you miss
        most.
      </p>
      <Link to="/app/train" className="btn btn-primary">
        Start training
      </Link>
    </section>
  )
}

function Loading() {
  return (
    <div role="status" aria-label="Loading your progress" className="flex flex-col gap-4">
      <div aria-hidden className="grid gap-3 rounded-2xl bg-surface p-4 sm:grid-cols-3 sm:p-6">
        {[0, 1, 2].map((key) => (
          <div key={key} className="skeleton h-20 rounded-xl" />
        ))}
      </div>
      <div aria-hidden className="flex flex-col gap-4 rounded-2xl bg-surface p-4 sm:p-6">
        <div className="skeleton h-6 w-48" />
        {[0, 1, 2].map((key) => (
          <div key={key} className="flex flex-col gap-2">
            <div className="skeleton h-4 w-full" />
            <div className="skeleton h-2 w-full rounded-full" />
          </div>
        ))}
      </div>
    </div>
  )
}

export function ProgressPage() {
  const api = useApi()
  const { userId } = useSignedInUser()
  const progress = useQuery({ queryKey: queryKeys.progress(userId), queryFn: () => api.getProgress() })

  return (
    <div className="flex flex-col gap-8">
      <PageHeader title="Progress" description="How you are doing, worked out from every scenario you have answered." />
      {progress.isPending ? (
        <Loading />
      ) : progress.isError ? (
        <ErrorMessage
          error={describeError(progress.error, ERRORS)}
          action={
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              disabled={progress.isFetching}
              aria-busy={progress.isFetching}
              onClick={() => void progress.refetch()}
            >
              Try again
            </button>
          }
        />
      ) : progress.data.totalAttempts === 0 ? (
        <Empty />
      ) : (
        <div className="flex flex-col gap-4">
          <Totals progress={progress.data} />
          <div className="grid gap-4 lg:grid-cols-2">
            <ByChannel progress={progress.data} />
            <Weakest progress={progress.data} />
          </div>
          {progress.data.recent.length > 0 && <Recent progress={progress.data} />}
        </div>
      )}
    </div>
  )
}
