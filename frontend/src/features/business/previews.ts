// The pictures on the first screens of the pages for firms. Each is made up and says so beside itself.
// The record follows the report screen of the team feature, word for word where the two
// say the same (features/team/previews.test.ts holds them together), with that feature's own made up firm; it is a plan and the caption says that too.

export const recordPreview = {
  label: 'Preview',
  title: 'Phishing awareness training: Harbor Dental',
  period: 'Practice done on PhishAI from November 2, 2026 to December 27, 2026.',
  training: '3 rounds every month, due Jan 15, 2027',
  count: '2 of 5 done',
  people: [
    { name: 'Dana Whitfield', done: 'Dec 22, 2026' },
    { name: 'Omar Haddad', done: 'Dec 26, 2026' },
    { name: 'Grace Lindqvist', done: null },
    { name: 'Luis Ferreira', done: null },
    { name: 'Priya Raman', done: null },
  ],
  note: 'What the record is planned to look like. It can still change. The firm and the people are made up.',
} as const

export const findingPreview = {
  label: 'Made up example',
  own: 'harbordental.example',
  found: { before: 'harb', marked: '0', after: 'rdental.example' },
  verdict: 'Suspected, not proven',
  why: 'One character differs: the digit 0 stands for the letter o.',
  unseen: 'Who registered it, and what for, does not show in the address.',
  note: 'One finding, as the report would put it. The firm and both addresses are made up, and nobody can register an address that ends in .example.',
} as const

/** What an invited person gets, in the words of the team feature's own invitation and join pages. */
export const invitationPreview = {
  title: 'What your people get',
  intro: 'One link from you, and one page that says what you will see before anybody joins.',
  label: 'Preview',
  linkTitle: 'You make a link',
  linkLabel: 'Invitation link',
  link: 'https://phishai.co/app/join#',
  copy: 'Copy link',
  linkNote: 'You send it yourself, by email or chat. PhishAI writes to nobody.',
  joinTitle: 'Join Harbor Dental',
  joinIntro: 'Dana Whitfield runs this team on PhishAI. Read what its managers will see before you decide.',
  seesTitle: 'Your managers will see',
  sees: ['The name you type', 'The day you joined', 'How many full practice rounds you finished, and the last day you did', 'Whether you did the training they set', 'One accuracy figure a month for the whole team, once 5 people practiced'],
  neverTitle: 'They will never see',
  never: ['Which messages you got right or wrong', 'Your own accuracy', 'Your email address', 'Messages you check with the analyzer'],
  join: 'Join the team',
  note: 'What the invitation is planned to look like. It can still change. The firm and the person are made up.',
} as const

/** The report as it is printed, two pages, on the made up case of the first screen. Addresses are written so that nobody can click them. */
export const reportPreview = {
  title: 'The report, page by page',
  intro: 'What to look at first, how sure it is, and what you can do about it.',
  label: 'Made up example',
  pages: [
    {
      page: 'Page 1 of 2',
      title: '1 address to look at, none proven',
      intro: 'It is a near copy of your name. Nobody has looked at the page behind it, so it is only a suspicion.',
      firstTitle: 'Look at this first',
      address: { before: 'harb', marked: '0', after: 'rdental[.]example' },
      reason: 'It writes the letter o as the digit 0. That is hard to do by accident, but it could be somebody’s security test.',
      sureTitle: 'What is proven, and what is only suspected',
      sure: [
        { text: 'The address got a web certificate', state: 'Proven' },
        { text: 'A page copying you was seen', state: 'Not seen' },
        { text: 'Somebody else calls it harmful', state: 'On no list read' },
        { text: 'Who runs it', state: 'Not known' },
      ],
    },
    {
      page: 'Page 2 of 2',
      title: 'How to report one',
      intro: 'You send these, not PhishAI. A report is an accusation, so send one only when you have seen the evidence.',
      steps: ['Do not open the address. Work from a saved page.', 'Find who to write to. A lookup names the registrar and its abuse email.', 'Write to the registrar, and to the company that hosts the page.', 'Write down when you sent each one.'],
      draftTitle: 'A draft, for when you have seen the page',
      draft: 'We are Harbor Dental, and our only address is harbordental[.]example. The address harb0rdental[.]example differs from it by one character. The saved page is attached. Please look into it.',
      limitsTitle: 'What this report cannot tell you',
      limits: 'It reads new web certificates. It does not see calls, texts, emails or ads, and it misses copies that never use your name.',
    },
  ],
  note: 'Shortened from the two printed pages. The firm and both addresses are made up.',
} as const
