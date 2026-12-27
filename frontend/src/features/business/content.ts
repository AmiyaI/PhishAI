// The two pages for firms. Neither offer can be bought on the site, and each page says so first:
// PhishAI for teams is not available, and Brand watch is a check done by hand, on request. Where the
// environment has teams, features/team/firmPage.ts replaces the first of them (useBusinessPage.ts).
import type { BusinessSlug } from './list.ts'

type Item = { title: string; body: string }

export type BusinessPageContent = {
  title: string
  lead: string
  /** What state the offer is in, said before anything else. */
  status: string
  /** Where the first button goes, once there is something to open. Without it the button leads to the form. */
  action?: { label: string; to: string }
  formTitle: string
  formBody: string
  submit: string
  offer: { id: string; title: string; intro?: string; items: readonly Item[] }
  /** What it is not, short and complete. */
  limits: { id: string; title: string; items: readonly Item[] }
  meanwhile: { title: string; items: readonly { text: string; link: string; to: string }[] }
  questions: readonly { question: string; answer: string }[]
}

const teams: BusinessPageContent = {
  title: 'Phishing practice for your whole team',
  lead: 'The same practice one person gets today, for everybody at a small firm, with a record that it was done.',
  status: 'PhishAI for teams is not available yet. This page says what is planned, and the plan can still change.',
  formTitle: 'Ask to hear about it',
  formBody: 'Leave an address. PhishAI writes to you when there is something to try, and may ask what your firm needs.',
  submit: 'Ask about PhishAI for teams',
  offer: {
    id: 'plan',
    title: 'What is planned',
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
    title: 'What your team can use today, free',
    items: [
      { text: 'Fifteen messages to judge, with every red flag explained and no account:', link: 'the demo', to: '/#demo' },
      { text: 'Something to send round when a strange message arrives:', link: 'the link checker', to: '/check' },
      { text: 'For whoever pays your invoices:', link: 'the guide to changed bank details', to: '/guides/changed-bank-details' },
    ],
  },
  questions: [
    { question: 'When will it be available?', answer: 'There is no date yet. If you leave your address, PhishAI writes to you once there is something to try.' },
    { question: 'What will it cost?', answer: 'That is not decided. Asking costs nothing and commits you to nothing.' },
    { question: 'Can my team use PhishAI now?', answer: 'Everybody can use the demo, the guides and the link checker without an account. There is no shared record yet.' },
  ],
}

const brandWatch: BusinessPageContent = {
  title: 'Is somebody using your firm’s name?',
  lead: 'A one time check for web addresses that may be copying your firm. You get a short report that you can act on.',
  status: 'It is a check done largely by hand, for one firm at a time. It is not a subscription and there is nothing to install.',
  formTitle: 'Ask for a check',
  formBody: 'Leave an address. PhishAI replies with what a check of your name would cover and what it costs. Nothing starts before you agree.',
  submit: 'Ask about Brand watch',
  offer: {
    id: 'get',
    title: 'What you get',
    intro: 'One report, two printed pages.',
    items: [
      { title: 'Addresses that may be copying you', body: 'Web addresses that use your name or one that looks like it.' },
      { title: 'Proven apart from suspected', body: 'A similar name is a reason to look, not a verdict. The report says which is which, and why.' },
      { title: 'Drafts you can send', body: 'Short texts for the companies that can act on a copy. You decide what to send, and you send it.' },
      { title: 'What could not be seen', body: 'If the check finds nothing, the report says so, and says where it could not look.' },
    ],
  },
  limits: {
    id: 'limits',
    title: 'What it does not do',
    items: [
      { title: 'It does not take sites down', body: 'PhishAI finds and explains. If all you want is removal, a firm that does only that is the better buy.' },
      { title: 'It mostly finds copies that use your name', body: 'A copy under an unrelated address is easy to miss.' },
      { title: 'It covers web addresses only', body: 'Not social media, ads, calls, texts, email or a mailbox that was broken into.' },
      { title: 'It can be wrong', body: 'How often a flagged address turns out to be harmless has not been measured yet. That is why suspicion is marked as suspicion.' },
    ],
  },
  meanwhile: {
    title: 'What you can do today, free',
    items: [
      { text: 'Found a strange address? See whose it is with', link: 'the link checker', to: '/check' },
      { text: 'Tell every client that your bank details never change by email. Why it matters:', link: 'the guide to changed bank details', to: '/guides/changed-bank-details' },
      { text: 'Learn the tricks that a copy of your site would use:', link: 'how to read a web address', to: '/guides/how-to-read-a-web-address' },
    ],
  },
  questions: [
    { question: 'Who is it for?', answer: 'Firms that sell expensive things and get paid by bank transfer, where one copied website can cost a customer a lot of money.' },
    { question: 'What if nothing is found?', answer: 'Then the report says that, together with what the check could not see. You pay for the check, not for a find, so ask yourself first if that would be useful to you.' },
    { question: 'Do you contact the people behind a copy?', answer: 'No. PhishAI never writes to them and never accuses anybody. You get the facts and the drafts.' },
    { question: 'Is PhishAI certified?', answer: 'No. PhishAI holds no security certificate. If your firm needs one from every supplier, this is not for you yet.' },
  ],
}

export const businessPages: Readonly<Record<BusinessSlug, BusinessPageContent>> = { teams, 'brand-watch': brandWatch }

export const interestForm = {
  emailLabel: 'Email',
  submitting: 'Sending',
  privacyLead: 'The',
  privacyLink: 'privacy page',
  privacyTail: 'says what is kept and why.',
  /** A receipt, the same for every accepted request, as the waitlist's is: no answer says who is on a list. */
  successTitle: 'Request received',
  successBody: 'If this address is on the list, PhishAI will write to it from its own mailbox. Nothing else is sent to it.',
  instead: 'You can also write to',
} as const

/** What each failure says: true whatever the server did, as the waitlist's messages are (waitlist/content.ts). */
export const interestErrors = {
  unknown: 'PhishAI could not confirm whether your request was received. Sending it again is safe: each address is kept once.',
  // A 400: an address the API will not take, or an API from before the interest lists, which does not know the field.
  invalid: 'PhishAI could not accept this request. Check the address and try again. If it is right, write an email instead.',
  full: 'The list is full right now, so PhishAI could not take this request.',
  notYet: 'PhishAI cannot take requests on this page yet.',
  networkLimit: 'Too many requests came from your network today, so PhishAI could not take this one.',
  everyoneLimit: 'PhishAI has taken all the requests it can for today, so it could not take this one.',
} as const
