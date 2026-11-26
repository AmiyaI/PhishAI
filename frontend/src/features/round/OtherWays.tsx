import { ArrowCounterClockwiseIcon, MagnifyingGlassIcon } from '@phosphor-icons/react'
import { Link } from 'react-router'
import { useOtherXpLine, useReviews } from '../../progression/queries.ts'

/**
 * What a learner can still do when no round can be played: the sentence on what earns XP today
 * (only what is true), and the actions, the review first and primary when there is something to
 * review, else the analyzer. A review is never offered with an empty list.
 */
export function OtherWays() {
  const xp = useOtherXpLine()
  const reviews = useReviews()
  const review = (reviews.data?.length ?? 0) > 0
  return (
    <>
      {xp && <p className="body-5 text-ink-muted">{xp}</p>}
      <div className="flex flex-wrap gap-3">
        {review && (
          <Link to="/app/review" className="btn btn-primary btn-lg">
            <ArrowCounterClockwiseIcon aria-hidden size={18} weight="bold" />
            Review past misses
          </Link>
        )}
        <Link to="/app/analyze" className={`btn btn-lg ${review ? 'btn-secondary' : 'btn-primary'}`}>
          <MagnifyingGlassIcon aria-hidden size={18} weight="bold" />
          Check a real message
        </Link>
      </div>
    </>
  )
}
