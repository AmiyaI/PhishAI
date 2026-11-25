import {
  ArrowUpIcon,
  ChatTextIcon,
  CheckCircleIcon,
  EnvelopeSimpleIcon,
  LinkSimpleIcon,
  LockSimpleIcon,
  QuestionIcon,
  WarningOctagonIcon,
} from '@phosphor-icons/react'
import { useId, useRef, useState, type SubmitEvent } from 'react'
import { useApi } from '../../api/useApi.ts'
import { useScopedMutation } from '../../api/useScopedMutation.ts'
import { describeError, type ErrorCopy } from '../../api/errorMessage.ts'
import type { Analysis, AnalysisKind, AnalysisProgression, AnalysisRequest } from '../../api/types.ts'
import { ErrorMessage } from '../../components/ErrorMessage.tsx'
import { SegmentedRadio, type SegmentOption } from '../../components/SegmentedRadio.tsx'
import { PageHeader } from '../../layout/PageHeader.tsx'
import { formatAward, levelsGainedLine } from '../../progression/levels.ts'
import { useProgressionChanged } from '../../progression/queries.ts'
import { ANALYSIS_KIND_LABELS, indicatorLabel } from '../../scenario/labels.ts'

const MAX_LENGTH = 20_000
const COUNT = new Intl.NumberFormat('en-US')

const KINDS: readonly SegmentOption<AnalysisKind>[] = [
  { value: 'email', label: ANALYSIS_KIND_LABELS.email, icon: EnvelopeSimpleIcon },
  { value: 'sms', label: ANALYSIS_KIND_LABELS.sms, icon: ChatTextIcon },
  { value: 'url', label: ANALYSIS_KIND_LABELS.url, icon: LinkSimpleIcon },
]

const PLACEHOLDERS: Record<AnalysisKind, string> = {
  email: 'Paste the whole email, including the sender and subject if you can.',
  sms: 'Paste the text message, including the number it came from.',
  url: 'Paste the link exactly as you received it.',
}

const ERRORS: ErrorCopy = {
  quota: {
    user: 'You have used today’s AI requests, which checking messages shares with generating scenarios.',
    global: 'PhishAI has reached today’s limit for everyone.',
  },
  code: {
    content_blocked: 'The safety filter would not process this message. Paste only the message itself and try again.',
    upstream_error: 'The model could not assess this message. Try again.',
  },
  status: { 400: 'That content could not be checked. Make sure it is text and under 20,000 characters.' },
  fallback: 'The check did not finish. Try again in a moment.',
}

const VERDICTS = {
  likely_phishing: { label: 'Likely phishing', Icon: WarningOctagonIcon, tone: 'text-danger', border: 'border-danger' },
  suspicious: { label: 'Suspicious', Icon: QuestionIcon, tone: 'text-warning', border: 'border-warning' },
  likely_legitimate: { label: 'Likely legitimate', Icon: CheckCircleIcon, tone: 'text-success', border: 'border-success' },
} as const

const LEVELS = { low: 'Low', medium: 'Medium', high: 'High' } as const

/**
 * What checking this message earned, kept quiet so the verdict stays the point. Nothing when
 * the award was not recorded or the day's analysis XP was already earned.
 */
function Earned({ progression }: { progression: AnalysisProgression }) {
  const gained = levelsGainedLine(progression.levelsGained)
  if (progression.xpAwarded <= 0 && progression.achievementsEarned.length === 0 && !gained) return null
  return (
    <div className="flex flex-col gap-2 caption-1 text-ink-muted">
      {progression.xpAwarded > 0 && (
        <p>
          <span className="text-accent-ink tabular-nums">{formatAward(progression.xpAwarded)}</span> for checking a message.
        </p>
      )}
      {progression.achievementsEarned.map((achievement) => (
        <p key={achievement.id}>Achievement earned: {achievement.name}.</p>
      ))}
      {gained && (
        <p className="flex items-center gap-2">
          <ArrowUpIcon aria-hidden size={16} weight="bold" className="text-accent-ink" />
          {gained} reached.
        </p>
      )}
    </div>
  )
}

function Result({ analysis }: { analysis: Analysis }) {
  const id = useId()
  const verdict = VERDICTS[analysis.verdict]
  return (
    <section aria-labelledby={`${id}-verdict`} className={`enter flex flex-col gap-6 rounded-2xl border bg-surface p-4 sm:p-6 ${verdict.border}`}>
      <div className="flex items-start gap-3">
        <verdict.Icon aria-hidden size={32} weight="fill" className={`shrink-0 ${verdict.tone}`} />
        <div className="flex flex-col gap-1">
          <h2 id={`${id}-verdict`} className="heading-5">
            {verdict.label}
          </h2>
          <p className="caption-1 text-ink-muted">{LEVELS[analysis.confidence]} confidence</p>
        </div>
      </div>
      <p className="body-3">{analysis.summary}</p>

      <div className="flex flex-col gap-3">
        <h3 id={`${id}-signs`} className="title-3">
          Warning signs
        </h3>
        {analysis.indicators.length > 0 ? (
          <ul aria-labelledby={`${id}-signs`} className="flex flex-col gap-3">
            {analysis.indicators.map((indicator, index) => (
              <li key={`${indicator.category}-${index}`} className="flex flex-col gap-2 rounded-xl bg-surface-2 p-3 sm:flex-row sm:items-start sm:justify-between sm:gap-4">
                <div className="flex min-w-0 flex-col gap-1">
                  <span className="title-4">{indicatorLabel(indicator.category)}</span>
                  <q className="body-6 break-words text-ink-muted">{indicator.evidence}</q>
                </div>
                <span
                  className={`self-start rounded-full border px-3 py-1 caption-3 ${
                    indicator.severity === 'high'
                      ? 'border-danger text-danger'
                      : indicator.severity === 'medium'
                        ? 'border-warning text-warning'
                        : 'border-line text-ink-muted'
                  }`}
                >
                  <span className="sr-only">Severity </span>
                  {LEVELS[indicator.severity]}
                </span>
              </li>
            ))}
          </ul>
        ) : (
          <p className="body-6 text-ink-muted">No warning signs found.</p>
        )}
      </div>

      {analysis.recommendedActions.length > 0 && (
        <div className="flex flex-col gap-3">
          <h3 id={`${id}-actions`} className="title-3">
            What to do
          </h3>
          <ul aria-labelledby={`${id}-actions`} className="flex list-disc flex-col gap-2 ps-6 body-3 marker:text-accent-ink">
            {analysis.recommendedActions.map((action) => (
              <li key={action}>{action}</li>
            ))}
          </ul>
        </div>
      )}

      {analysis.progression && <Earned progression={analysis.progression} />}
    </section>
  )
}

export function AnalyzePage() {
  const api = useApi()
  const progressionChanged = useProgressionChanged()
  const fieldId = useId()
  const [kind, setKind] = useState<AnalysisKind>('email')
  const [content, setContent] = useState('')
  const [fieldError, setFieldError] = useState<string | null>(null)
  const textareaRef = useRef<HTMLTextAreaElement>(null)

  // A verdict is about the exact text that was sent: editing it, or changing its kind, clears the verdict.
  const analyze = useScopedMutation({
    mutationFn: (request: AnalysisRequest) => api.analyzeMessage(request),
    scope: JSON.stringify([kind, content]),
    // XP was paid whether or not this verdict is still on screen: Home and Progress must refetch either way.
    onRecorded: (data) => {
      if (data.progression) progressionChanged()
    },
  })

  function onSubmit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault()
    // The button stays focusable while checking (aria-disabled), so a press must do nothing.
    if (analyze.isPending) return
    if (!content.trim()) {
      setFieldError('Paste the message or link you want checked.')
      textareaRef.current?.focus()
      return
    }
    setFieldError(null)
    analyze.mutate({ kind, content })
  }

  return (
    <div className="flex flex-col gap-8">
      <PageHeader
        title="Analyze"
        description="Paste a suspicious email, text message or link. You get a verdict, the warning signs behind it and what to do next."
      />

      <form noValidate onSubmit={onSubmit} className="flex flex-col gap-6 rounded-2xl bg-surface p-4 sm:p-6">
        <SegmentedRadio legend="What are you checking?" name="kind" options={KINDS} value={kind} onChange={setKind} />
        <div className="flex flex-col gap-2">
          <label htmlFor={fieldId} className="title-4">
            Message or link
          </label>
          <textarea
            ref={textareaRef}
            id={fieldId}
            className="field min-h-48 resize-y"
            value={content}
            maxLength={MAX_LENGTH}
            placeholder={PLACEHOLDERS[kind]}
            aria-invalid={fieldError ? true : undefined}
            aria-describedby={`${fieldId}-count ${fieldId}-privacy${fieldError ? ` ${fieldId}-error` : ''}`}
            onChange={(event) => {
              setContent(event.target.value)
            }}
          />
          <div className="flex flex-col gap-2 sm:flex-row sm:justify-between">
            <p id={`${fieldId}-privacy`} className="flex items-start gap-2 caption-2 text-ink-muted">
              <LockSimpleIcon aria-hidden size={16} weight="bold" className="mt-0.5 shrink-0" />
              What you paste is checked and then discarded. It is not stored or logged, and links are never opened.
            </p>
            <p id={`${fieldId}-count`} className="caption-2 shrink-0 text-ink-muted tabular-nums">
              {COUNT.format(content.length)} of {COUNT.format(MAX_LENGTH)} characters
            </p>
          </div>
          {fieldError && (
            <p id={`${fieldId}-error`} className="caption-1 text-danger">
              {fieldError}
            </p>
          )}
        </div>
        <div>
          <button type="submit" className="btn btn-primary" aria-disabled={analyze.isPending} aria-busy={analyze.isPending}>
            {analyze.isPending ? 'Checking' : 'Check it'}
          </button>
        </div>
      </form>

      {analyze.isPending ? (
        <div role="status" aria-label="Checking the message" className="flex flex-col gap-4 rounded-2xl bg-surface p-4 sm:p-6">
          <div aria-hidden className="flex items-center gap-3">
            <div className="skeleton size-8 rounded-full" />
            <div className="skeleton h-6 w-48" />
          </div>
          <div aria-hidden className="skeleton h-4 w-full" />
          <div aria-hidden className="skeleton h-4 w-4/5" />
          <div aria-hidden className="skeleton h-16 w-full rounded-xl" />
          <div aria-hidden className="skeleton h-16 w-full rounded-xl" />
        </div>
      ) : analyze.isError ? (
        <ErrorMessage error={describeError(analyze.error, ERRORS)} />
      ) : analyze.data ? (
        <Result analysis={analyze.data} />
      ) : null}
    </div>
  )
}
