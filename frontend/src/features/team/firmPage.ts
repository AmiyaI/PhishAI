// What /teams and the terms say where the environment has teams. Without them the page says that
// teams are not available (features/business/content.ts), so turning team mode on or off changes
// the words in the same build, and neither state can be published with the other's.
import type { BusinessPageContent } from '../business/content.ts'
import type { LegalDocument } from '../legal/content.ts'

/** The most people a team may have: Terraform's team_seat_limit (scripts/team-page.test.ts holds the two together). */
export const TEAM_SEATS = 25

export const TEAM_FIRM_PAGE: BusinessPageContent = {
  title: 'Phishing practice for your whole team',
  lead: 'Realistic emails, calls and login pages for everybody at your firm, and a dated record that the practice was done.',
  status: `Open now, for teams of up to ${String(TEAM_SEATS)} people. It is free while it is new.`,
  action: { label: 'Create your team', to: '/app/team' },
  formTitle: `Do you need more than ${String(TEAM_SEATS)} places?`,
  formBody: 'Leave an address. PhishAI writes to you, and may ask what your firm needs.',
  submit: 'Ask about PhishAI for teams',
  offer: {
    id: 'plan',
    title: 'How it works',
    items: [
      { title: 'You invite people yourself', body: 'You copy a link and send it. PhishAI does not email your people.' },
      { title: 'You set the practice and a date', body: 'A number of rounds by a day you choose, once or on a repeat.' },
      { title: 'You get a dated record', body: 'Who completed the practice and when, to print or to keep as a file.' },
      { title: 'People keep their mistakes to themselves', body: 'You see that somebody finished. You do not see which messages they got wrong.' },
    ],
  },
  limits: {
    id: 'not',
    title: 'What it will not do',
    items: [
      { title: 'Send fake phishing to your staff', body: 'Practice happens inside PhishAI, where people know that it is practice. Nobody is tested behind their back.' },
      { title: 'Promise that nobody will ever click', body: 'Practice helps people know the signs. No training can promise what happens on a busy day.' },
      { title: 'Make you compliant with a law or a standard', body: 'The record says what was done. Whether that is enough is for your insurer or auditor to say.' },
    ],
  },
  meanwhile: {
    title: 'Look before you start',
    items: [
      { text: 'Fifteen messages to judge, with every red flag explained and no account:', link: 'the demo', to: '/#demo' },
      { text: 'Something to send round when a strange message arrives:', link: 'the link checker', to: '/check' },
      { text: 'For whoever pays your invoices:', link: 'the guide to changed bank details', to: '/guides/changed-bank-details' },
    ],
  },
  questions: [
    { question: 'What do I need to start?', answer: 'An account and a name for your team. Then you make a link, send it to your people and set the first practice. Each person signs in with an account of their own.' },
    { question: 'What does it cost?', answer: 'Nothing today. If that ever changes, you hear about it first, and nobody is charged without agreeing.' },
    { question: 'What will I see about my people?', answer: 'The name each person typed, the day they joined, how many rounds they finished and when, and whether they did the practice you set. There is one accuracy figure a month for the whole team, once five people practiced. Everybody can read this before they join.' },
    { question: 'Can somebody leave?', answer: 'Yes, at any time and without asking you. They are out of the report at once.' },
  ],
}

/** The captions under the two pictures: the screens exist now, their firm and people do not. */
export const TEAM_PICTURE_NOTE = 'The firm and the people are made up.'

export const TEAM_TERMS: LegalDocument['sections'][number] = {
  heading: 'Teams',
  paragraphs: [
    'Whoever creates a team runs it, and can make others managers. Invite only people of your own firm or group, and tell them why.',
    'Before joining, everybody can read what the managers will see. Do not ask people for more than that, and do not let the record alone decide anything about somebody’s job.',
    'The record says who completed practice and when. It is not proof that somebody will recognize every scam, and PhishAI does not say that it meets a law, a standard or an insurer’s condition.',
    'A team has a limit on its number of people, and shares a daily limit on generated scenarios, call audio and message checks. Limits may change.',
    'Teams are free today. If that changes, PhishAI says so first, and nobody is charged without agreeing.',
    'Print or download a record you need to keep: it goes when the team is deleted.',
  ],
}
