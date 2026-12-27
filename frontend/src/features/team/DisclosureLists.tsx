import { CheckIcon, XIcon } from '@phosphor-icons/react'
import { useId } from 'react'
import { DISCLOSURE } from './disclosure.ts'

/** What managers will and will not see, side by side, what leaving does and what a team shares. */
export function DisclosureLists() {
  const seesId = useId()
  const neverId = useId()
  return (
    <div className="flex flex-col gap-8">
      <div className="grid gap-8 sm:grid-cols-2">
        <div className="flex flex-col gap-3">
          <h3 id={seesId} className="title-3">
            Your team’s managers will see
          </h3>
          <ul aria-labelledby={seesId} className="flex flex-col gap-3 body-6">
            {DISCLOSURE.sees.map((line) => (
              <li key={line.text} className="flex items-start gap-2">
                <CheckIcon aria-hidden size={16} weight="bold" className="mt-0.5 shrink-0 text-accent-ink" />
                {line.text}
              </li>
            ))}
          </ul>
        </div>
        <div className="flex flex-col gap-3">
          <h3 id={neverId} className="title-3">
            They will never see
          </h3>
          <ul aria-labelledby={neverId} className="flex flex-col gap-3 body-6">
            {DISCLOSURE.neverSees.map((line) => (
              <li key={line} className="flex items-start gap-2">
                <XIcon aria-hidden size={16} weight="bold" className="mt-0.5 shrink-0 text-ink-muted" />
                {line}
              </li>
            ))}
          </ul>
        </div>
      </div>
      <div className="grid gap-8 sm:grid-cols-2">
        <div className="flex flex-col gap-2">
          <h3 className="title-3">If you leave</h3>
          {DISCLOSURE.leaving.map((line) => (
            <p key={line} className="body-6 text-ink-muted">
              {line}
            </p>
          ))}
        </div>
        <div className="flex flex-col gap-2">
          <h3 className="title-3">Daily limits you share</h3>
          {DISCLOSURE.limits.map((line) => (
            <p key={line} className="body-6 text-ink-muted">
              {line}
            </p>
          ))}
        </div>
      </div>
    </div>
  )
}
