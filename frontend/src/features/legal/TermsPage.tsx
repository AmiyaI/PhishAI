import { useSocialFeature } from '../../site/socialFeature.ts'
import { useTeamFeature } from '../../site/teamFeature.ts'
import { terms } from './content.ts'
import { LegalPage } from './LegalPage.tsx'

/** The terms, with what teams add to them (after "Daily limits") and Google or Apple sign-in (in "Your account") where the environment has them. */
export function TermsPage() {
  const team = useTeamFeature()
  const social = useSocialFeature()
  if (!team && !social) return <LegalPage document={terms} />
  const sections = terms.sections.flatMap((section) => {
    if (social && section.heading === 'Your account') return [{ ...section, paragraphs: [...section.paragraphs, social.termsParagraph] }]
    if (team && section.heading === 'Daily limits') return [section, team.termsSection]
    return [section]
  })
  return <LegalPage document={{ ...terms, sections }} />
}
