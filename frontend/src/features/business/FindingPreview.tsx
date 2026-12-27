import { WarningIcon } from '@phosphor-icons/react'
import { findingPreview } from './previews.ts'

/**
 * One finding, on a sonar that means something: a firm's own address in the middle, and each ring one
 * more character that differs. A picture of a made up case: nothing in it is a link.
 */
export function FindingPreview() {
  const { label, note, own, found, verdict, why, unseen } = findingPreview
  return (
    <figure className="flex flex-col gap-4">
      <div className="flex flex-col items-center">
        <div aria-hidden className="firm-sonar">
          <span className="firm-ring" data-ring="3" />
          <span className="firm-ring" data-ring="2" />
          <span className="firm-ring" data-ring="1" />
          <span className="firm-sweep" />
          <span className="firm-scale rounded-full bg-canvas px-2 caption-5 text-ink" data-ring="3">
            3 characters differ
          </span>
          <span className="firm-scale rounded-full bg-canvas px-2 caption-5 text-ink" data-ring="2">
            2
          </span>
          <span className="firm-scale rounded-full bg-canvas px-2 caption-5 text-ink" data-ring="1">
            1
          </span>
          <span className="firm-own caption-1 rounded-full border border-line bg-surface px-3 py-1" translate="no">
            {own}
          </span>
          <span className="firm-contact grid size-6 place-items-center rounded-full bg-warning text-canvas">
            <WarningIcon size={14} weight="fill" />
          </span>
        </div>
        <div className="firm-pane firm-report flex w-full max-w-lg flex-col gap-4 p-6">
          <span aria-hidden className="firm-rim" />
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="flex items-center gap-2 title-3">
              <WarningIcon aria-hidden size={20} weight="fill" className="shrink-0 text-warning" />
              {verdict}
            </p>
            <p className="rounded-full bg-surface-3 px-3 py-1 caption-1">{label}</p>
          </div>
          <p className="heading-6 break-all text-ink-muted sm:heading-5" translate="no">
            {found.before}
            <mark className="evidence">{found.marked}</mark>
            {found.after}
          </p>
          <div className="flex flex-col gap-1 body-6 text-ink-muted">
            <p>{why}</p>
            <p>{unseen}</p>
          </div>
        </div>
      </div>
      <figcaption className="body-6 mx-auto w-full max-w-lg text-ink">{note}</figcaption>
    </figure>
  )
}
