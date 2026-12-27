import type { Guide } from './guide.ts'
import { GuidePage } from './GuidePage.tsx'

/** The page of one guide, as a component that takes nothing: what a route renders. */
export function guidePage(guide: Guide) {
  return function Page() {
    return <GuidePage guide={guide} />
  }
}
