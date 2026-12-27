import { CaretRightIcon } from '@phosphor-icons/react'
import { Fragment } from 'react'
import { Link } from 'react-router'

/** Where the page sits: links up to the home page, then the page itself. The markup's trail (structuredData.ts) names the same steps. */
export function Breadcrumbs({ up = [], current }: { up?: readonly { label: string; to: string }[]; current: string }) {
  return (
    <nav aria-label="Breadcrumb">
      <ol className="flex flex-wrap items-center gap-x-2 caption-2 text-ink-muted">
        {[{ label: 'Home', to: '/' }, ...up].map((step) => (
          <Fragment key={step.to}>
            <li>
              <Link to={step.to} className="inline-block rounded-xs py-3 transition-colors duration-300 ease-base hover:text-ink">
                {step.label}
              </Link>
            </li>
            <li aria-hidden>
              <CaretRightIcon size={12} weight="bold" />
            </li>
          </Fragment>
        ))}
        <li aria-current="page" className="py-3 text-ink">
          {current}
        </li>
      </ol>
    </nav>
  )
}
