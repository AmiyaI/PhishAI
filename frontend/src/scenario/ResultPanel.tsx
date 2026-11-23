import { ArrowRightIcon, CheckCircleIcon, XCircleIcon } from '@phosphor-icons/react'
import { useEffect, useId, useRef } from 'react'
import type { AttemptResult } from '../api/types.ts'
import { FlagList } from './FlagList.tsx'

type Props = {
  result: AttemptResult
  nextLabel: string
  onNext: () => void
}

export function ResultPanel({ result, nextLabel, onNext }: Props) {
  const headingRef = useRef<HTMLHeadingElement>(null)
  const flagsId = useId()

  // Move focus to the outcome so keyboard and screen reader users hear it first.
  useEffect(() => {
    headingRef.current?.focus()
  }, [result])

  return (
    <section aria-labelledby={`${flagsId}-heading`} className="enter flex flex-col gap-6 rounded-2xl bg-surface-2 p-4 sm:p-6">
      <div className="flex items-start gap-3">
        {result.correct ? (
          <CheckCircleIcon aria-hidden size={28} weight="fill" className="shrink-0 text-success" />
        ) : (
          <XCircleIcon aria-hidden size={28} weight="fill" className="shrink-0 text-danger" />
        )}
        <div className="flex flex-col gap-1">
          <h3 id={`${flagsId}-heading`} ref={headingRef} tabIndex={-1} className="heading-5 focus:outline-none">
            {result.correct ? 'Correct' : 'Not quite'}
          </h3>
          <p className="body-3 text-ink-muted">
            {result.answer === 'phishing' ? 'This was phishing.' : 'This one was legitimate.'}
          </p>
        </div>
      </div>

      {result.redFlags.length > 0 ? (
        <div className="flex flex-col gap-3">
          <h4 id={flagsId} className="title-3">
            Red flags
          </h4>
          <FlagList flags={result.redFlags} labelledBy={flagsId} />
        </div>
      ) : (
        <p className="body-5">No red flags. Nothing here asks for more than it should.</p>
      )}

      <p className="body-3">{result.explanation}</p>

      <div>
        <button type="button" className="btn btn-primary" onClick={onNext}>
          {nextLabel}
          <ArrowRightIcon aria-hidden size={18} weight="bold" />
        </button>
      </div>
    </section>
  )
}
