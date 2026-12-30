// Plain statements of how the product works, taken from docs/architecture.md.
import { CONTACT_LINK } from '../../site/contact.ts'
import { ENTRY_RETENTION_SENTENCE, LAUNCH_EMAIL_SENTENCE, NETWORK_COUNT_SENTENCE, REMOVAL_REQUEST_SENTENCE } from '../waitlist/consent.ts'
import { INTEREST_EMAIL_SENTENCE, INTEREST_RETENTION_SENTENCE } from '../waitlist/interestConsent.ts'
import { ACCESS_LOG, BACKUPS, BACKUP_SENTENCE, HOSTING_LOG, SERVICE_LOG } from './retention.ts'

/** Text, or a run of text and links. */
export type Paragraph = string | readonly (string | { text: string; href: string })[]

export type LegalDocument = {
  title: string
  /** Route of the page, for its canonical URL. */
  path: string
  description: string
  updated: string
  intro: string
  sections: readonly { heading: string; paragraphs: readonly Paragraph[] }[]
}

export const privacy: LegalDocument = {
  title: 'Privacy',
  path: '/privacy',
  description: 'What PhishAI keeps about you, why, and what it never stores.',
  updated: '30 December 2026',
  intro: 'PhishAI is a training tool. This page explains what it keeps about you and why.',
  sections: [
    {
      heading: 'The demo',
      paragraphs: [
        'The demo on the home page keeps no record of you or your answers: they are graded and then discarded, and you do not need an account. Its requests, like every request to this site’s API, are in the access log described under Logs and backups.',
      ],
    },
    {
      heading: 'Your account',
      paragraphs: [
        'Sign in is run by Amazon Cognito. It keeps your email address and handles your password, which PhishAI never sees.',
        'Amazon also sends the codes that confirm your address or reset your password. If an email to an address bounces or is reported as spam, Amazon may keep that address on a list, so that it is not written to again.',
        'When you train, each answer is recorded with the scenario it belongs to, when you gave it and, for a first answer in a round, how long it took. Those records, with your XP, streak and achievements, power your progress page and decide which warning signs your next scenarios focus on.',
        'PhishAI also keeps the time zone your browser reports when you start a round, so that your streak and daily XP limits follow your own days.',
      ],
    },
    {
      heading: 'The waitlist',
      paragraphs: [
        'While new accounts are closed you can join the waitlist instead. PhishAI keeps your email address, the day you first joined (UTC, not the time), which version of the consent text you agreed to then and, when the link you arrived by named one, a coarse source such as an ad or a newsletter. It also keeps the date the entry expires, which follows from the day you first joined, and a random code that changes each time the waitlist accepts the address again, so that clearing the list after the launch email never removes a later join. Nothing else is kept with it. Joining again with the same address changes nothing else.',
        [
          `The address is used only to tell you when accounts open. It is deleted from the waitlist once that email has been sent. ${ENTRY_RETENTION_SENTENCE} ${BACKUP_SENTENCE} ${LAUNCH_EMAIL_SENTENCE} Beyond the services named under Services that process your data, it is never shared, it is never sold, and this site’s servers never write it to their logs. To be removed sooner, email `,
          CONTACT_LINK,
          ` and say which address to remove. ${REMOVAL_REQUEST_SENTENCE}`,
        ],
        `To limit how often the form can be sent, PhishAI counts requests from your network each day: from your IP address, or for IPv6 from the block of addresses your connection is part of. The count is stored under a keyed hash of that address, made with a secret key that is kept apart from the count, so the count alone cannot be turned back into the address. ${NETWORK_COUNT_SENTENCE} ${BACKUP_SENTENCE} Your IP address itself is in the access log, as for every request (Logs and backups, below).`,
      ],
    },
    {
      heading: 'Asking about PhishAI for teams or Brand watch',
      paragraphs: [
        'You can leave your email address on either page to be written to about that offer. Each has a list of its own, apart from the waitlist, and PhishAI keeps the same details there as on the waitlist: your email address, the day you first asked (UTC, not the time), which version of the consent text you agreed to, a coarse source when the link you arrived by named one, the date the entry expires and a random code that changes each time the list accepts the address again. The form’s requests are counted per network each day together with the waitlist’s, as described above.',
        [
          `The address is used only to write to you about that offer. ${INTEREST_RETENTION_SENTENCE} ${BACKUP_SENTENCE} ${INTEREST_EMAIL_SENTENCE} To be removed sooner, email `,
          CONTACT_LINK,
          ` and say which address to remove: it is deleted from every list. ${REMOVAL_REQUEST_SENTENCE}`,
        ],
      ],
    },
    {
      heading: 'The link and sender checker',
      paragraphs: [
        'The checker at /check works in your browser. The link or address you put in it is not sent to PhishAI or anybody else, is not stored, not even in your browser, and is never opened.',
      ],
    },
    {
      heading: 'The message analyzer',
      paragraphs: [
        'Content you paste is checked and then discarded. It is not stored and it is not written to logs.',
        'The analyzer never opens links you paste. It only reads the text.',
      ],
    },
    {
      heading: 'Logs and backups',
      paragraphs: [ACCESS_LOG, SERVICE_LOG, HOSTING_LOG, BACKUPS],
    },
    {
      heading: 'Services that process your data',
      paragraphs: [
        'PhishAI runs on Amazon Web Services. Generated scenarios and analyses come from a language model on Amazon Bedrock, and phone call audio is made with Amazon Polly.',
        'Email to PhishAI’s mailbox, such as a removal request, the waitlist’s launch email and what PhishAI writes to you about an offer you asked about, which are sent from that mailbox, go through the email service that hosts it. No other service receives an address from the waitlist or from the other lists.',
      ],
    },
    {
      heading: 'Cookies and browser storage',
      paragraphs: [
        'PhishAI uses no advertising or analytics cookies. Your browser keeps your theme and motion choices, whether you have dismissed the note about rounds and, while you are signed in, the session that keeps you signed in, your sound and vibration choices (sound is on and vibration off until you choose otherwise, and a choice you make is kept as on or off), and your focus timer preferences (its lengths, whether its sound is on, the sound you chose and its volume); all of these are removed when you sign out, except a mute you saved: your choice to turn sound, or the focus sound, off stays on this device, with a note that your choices were set up, so it is still off when you sign in again, and it is removed when someone else signs in. These entries are kept under your account’s id, so a signed out device still holds that id beside a saved mute. If a setting you turned off could not be saved, this tab’s session storage holds a record of it while the tab is open, and it is removed when you sign out. For as long as a tab is open it also keeps the focus timer of that tab, so a reload finds its place, the last round you finished in it, so a reload can show that round’s summary again, and whether the tab has already reloaded once to pick up a new version of the site.',
      ],
    },
    {
      heading: 'Questions',
      paragraphs: [
        ['For questions about your data, email ', CONTACT_LINK, '.'],
      ],
    },
  ],
}

export const terms: LegalDocument = {
  title: 'Terms',
  path: '/terms',
  description: 'The rules for using PhishAI: acceptable use, accounts, daily limits, company names and logos in scenarios, and how to ask a question.',
  updated: '25 November 2026',
  intro: 'PhishAI exists to help people recognize phishing. By using it you agree to these terms.',
  sections: [
    {
      heading: 'Acceptable use',
      paragraphs: [
        'Do not use scenarios, generated text or audio to deceive anyone.',
        'Do not try to get around daily limits, and do not use PhishAI to probe or attack other systems.',
      ],
    },
    {
      heading: 'Your account',
      paragraphs: ['Keep your password private. You are responsible for what happens under your account.'],
    },
    {
      heading: 'Daily limits',
      paragraphs: [
        'Each account has a daily limit on generated scenarios, call audio and message checks. Limits may change.',
      ],
    },
    {
      heading: 'Assessments are guidance',
      paragraphs: [
        'The analyzer gives an assessment, not a guarantee. A message it rates as likely legitimate can still be harmful. When in doubt, contact the sender through a channel you already trust.',
      ],
    },
    {
      heading: 'Company names and logos',
      paragraphs: [
        'Training scenarios can name real companies, because those are the names phishing messages borrow. PhishAI is not affiliated with or endorsed by any of them. Their names, logos and trademarks belong to their owners and appear only to show what an impersonation looks like.',
        'Company logos come from Simple Icons (simpleicons.org). Simple Icons releases its collection under CC0, and says that this does not mean every logo in it is CC0: the logos remain their owners’ trademarks, some brands restrict how theirs may be used, and users are asked to check each brand’s own terms. PhishAI shows them only to illustrate what an impersonation looks like, which is not a claim that any company has allowed it. A company Simple Icons has no logo for is shown by its name only.',
        'Domains, addresses and phone numbers in scenarios and examples are illustrative. Links are shown as text and cannot be opened.',
      ],
    },
    {
      heading: 'The service',
      paragraphs: ['PhishAI is provided as is, without warranties of any kind. It may change or stop at any time.'],
    },
    {
      heading: 'Questions',
      paragraphs: [['For questions about these terms, email ', CONTACT_LINK, '.']],
    },
  ],
}
