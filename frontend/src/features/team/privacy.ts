import type { LegalDocument } from '../legal/content.ts'
import { DISCLOSURE } from './disclosure.ts'

const listed = (lines: readonly string[]) => lines.map((line) => `${line.charAt(0).toLowerCase()}${line.slice(1).replace(/\.$/, '')}`).join('; ')

/** The privacy page's part about teams, where the environment has them. It says what the join page says, from the same lines. */
export const TEAM_PRIVACY: LegalDocument['sections'][number] = {
  heading: 'Teams',
  paragraphs: [
    'You can create a team, or join one with an invitation link. If you do, PhishAI keeps the name you type for the team, the last day you changed it and how often that day, your role in it, when you joined, which version of the text about sharing you were shown, the days you finished full rounds since joining, and for each month how many of your first answers were right, which only ever goes into the figure for the whole team.',
    `The team’s owner and managers see: ${listed(DISCLOSURE.sees.map((line) => line.text))}. They never see: ${listed(DISCLOSURE.neverSees)}.`,
    `${DISCLOSURE.leaving.join(' ')} When you leave, are removed, or the owner deletes the team, what PhishAI kept about you for the team is deleted. If deleting a team is cut short, nothing more is added to what is left, and yours is deleted when you next open Home or the Team page. While you stay, the days of your rounds are kept for up to 1,097 days, and what the team’s log says for two years.`,
    'An invitation link is not sent by PhishAI, and only a hash of its secret is stored. If you open one, this tab’s session storage holds it until you join, turn it down or close the tab.',
  ],
}
