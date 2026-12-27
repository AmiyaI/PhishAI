// The pictures on the first screens of the pages for firms. Each is made up and says so beside itself.
// The record follows the report screen of the team feature in the making, word for word where the two
// say the same, with that feature's own made up firm; it is a plan and the caption says that too.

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
