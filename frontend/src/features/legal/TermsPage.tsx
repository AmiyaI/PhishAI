import { useTeamFeature } from '../../site/teamFeature.ts'
import { terms } from './content.ts'
import { LegalPage } from './LegalPage.tsx'

/** The terms, with what teams add to them where the environment has them (after "Daily limits"). */
export function TermsPage() {
  const team = useTeamFeature()
  if (!team) return <LegalPage document={terms} />
  const at = terms.sections.findIndex((section) => section.heading === 'Daily limits') + 1
  return <LegalPage document={{ ...terms, sections: terms.sections.toSpliced(at, 0, team.termsSection) }} />
}
