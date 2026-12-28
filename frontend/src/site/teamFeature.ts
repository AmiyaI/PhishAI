import { createContext, use, type ComponentType } from 'react'
import type { RouteObject } from 'react-router'
import type { BusinessPageContent } from '../features/business/content.ts'
import type { LegalDocument } from '../features/legal/content.ts'

/**
 * What team mode adds to the rest of the site. The site only knows this shape: the code
 * behind it is in src/features/team, which only a build with VITE_TEAM_MODE=on includes
 * (src/main.tsx), so without it nothing of a team is loaded, linked or mentioned.
 */
export type TeamFeature = {
  /** The pages under /app. */
  routes: RouteObject[]
  navItem: { label: string; to: string; alsoCurrentOn: readonly string[] }
  /** On Home: the training that is due, or an invitation waiting in this tab. Nothing otherwise. */
  HomeCard: ComponentType
  /** The sign in page's description for a visitor who followed an invitation there, or null. */
  signInDescription: (from: string | undefined) => string | null
  /** The page of an invitation opened in this tab and not yet answered, or null: where a new person goes once signed in. */
  waitingPath: () => string | null
  /** What the privacy page adds. */
  privacySection: LegalDocument['sections'][number]
  /** What the terms add. */
  termsSection: LegalDocument['sections'][number]
  /** What /teams says instead of "not available yet", and the caption under its pictures. */
  firmPage: BusinessPageContent
  pictureNote: string
}

export const TeamFeatureContext = createContext<TeamFeature | null>(null)

/** Team mode's parts of the site, or null where it is off. */
export function useTeamFeature(): TeamFeature | null {
  return use(TeamFeatureContext)
}
