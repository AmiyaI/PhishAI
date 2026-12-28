import { useSocialFeature } from '../../site/socialFeature.ts'
import { useTeamFeature } from '../../site/teamFeature.ts'
import { privacy } from './content.ts'
import { LegalPage } from './LegalPage.tsx'

/** The privacy page, with what Google or Apple sign-in and teams add to it where the environment has them (after "Your account"). */
export function PrivacyPage() {
  const team = useTeamFeature()
  const social = useSocialFeature()
  if (!team && !social) return <LegalPage document={privacy} />
  const at = privacy.sections.findIndex((section) => section.heading === 'Your account') + 1
  const added = [...(social ? [social.privacySection] : []), ...(team ? [team.privacySection] : [])]
  return <LegalPage document={{ ...privacy, sections: privacy.sections.toSpliced(at, 0, ...added) }} />
}
