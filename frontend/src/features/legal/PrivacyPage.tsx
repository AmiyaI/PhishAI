import { useTeamFeature } from '../../site/teamFeature.ts'
import { privacy } from './content.ts'
import { LegalPage } from './LegalPage.tsx'

/** The privacy page, with what teams add to it where the environment has them (after "Your account"). */
export function PrivacyPage() {
  const team = useTeamFeature()
  if (!team) return <LegalPage document={privacy} />
  const at = privacy.sections.findIndex((section) => section.heading === 'Your account') + 1
  return <LegalPage document={{ ...privacy, sections: privacy.sections.toSpliced(at, 0, team.privacySection) }} />
}
