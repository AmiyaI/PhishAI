import { Fragment } from 'react'
import { splitByEvidence } from './highlight.ts'

type Props = {
  text: string
  evidence: readonly string[]
}

/** Renders scenario text as text, marking each piece of red flag evidence with its number. */
export function Highlighted({ text, evidence }: Props) {
  return splitByEvidence(text, evidence).map((segment, index) =>
    segment.flag === null ? (
      <Fragment key={index}>{segment.text}</Fragment>
    ) : (
      <Fragment key={index}>
        <mark className="evidence" data-flag={segment.flag + 1}>
          {segment.text}
        </mark>
        <sup className="caption-3 ms-0.5 text-accent-ink">
          <span className="sr-only">red flag </span>
          {segment.flag + 1}
        </sup>
      </Fragment>
    ),
  )
}
