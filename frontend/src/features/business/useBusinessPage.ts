import { useTeamFeature } from '../../site/teamFeature.ts'
import { businessPages, type BusinessPageContent } from './content.ts'
import type { BusinessSlug } from './list.ts'

/** A page for firms, as this environment has it: with team mode on, /teams is the team feature's own text. */
export function useBusinessPage(slug: BusinessSlug): BusinessPageContent {
  const team = useTeamFeature()
  return slug === 'teams' && team ? team.firmPage : businessPages[slug]
}
