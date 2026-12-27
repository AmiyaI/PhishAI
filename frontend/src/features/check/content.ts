// The checker page's own copy. What it says about one address is in signs.ts and check.ts.

export const checkPage = {
  name: 'Link checker',
  title: 'Is this link a fake?',
  lead: 'Paste a link or an email address. See which part of it counts, whose it is and what looks wrong.',
  privacy: 'Your browser does the checking. The address is not sent, not stored and never opened.',
  field: 'Paste the link or email address here',
  example: 'https://parcel.example/pay',
  paste: 'Paste',
  pasteRefused: 'Your browser did not let this page read the clipboard. Press and hold in the box, then tap Paste.',
  pasteEmpty: 'There is no text on your clipboard. Copy the link first, without opening it.',
  hint: 'Copy the link, do not open it. On a phone, press and hold the link to copy it. On a computer, right click it. You can also paste a whole message.',
  submit: 'Check it',
  clear: 'Check another',
  samplesTitle: 'Or try one of these made up examples',
  noScript: 'The checker runs in your browser and needs JavaScript. Turn it on to use it, or read the guide to web addresses below.',
  loading: 'Getting the checker ready…',
  failed: 'The checker did not load. Check your connection and try again.',
  retry: 'Try again',
  emptyError: 'Paste a link or an email address first.',
  domainLabel: 'The part that counts',
  domainNote: 'Whoever registered this part controls everything you see on the page or in the message.',
  publishedNote: 'The company runs this part. The page on it was made by somebody else, so its name says nothing about what you see there.',
  mailboxLabel: 'The address it came from',
  mailboxNote: 'Anyone can open a mailbox here. It says nothing about who is writing.',
  passesOnNote: 'This part only passes you on. Whoever runs it did not make the page you end up on.',
  partOfMore: 'There was more text around it. This is about the address in it.',
  ofSeveral: (count: number) => `You pasted ${String(count)} addresses. This is the one to look at first. The others are listed below.`,
  unread: (count: number) => (count === 1 ? 'One more address in it could not be read here, so nothing is said about it.' : `${String(count)} more addresses in it could not be read here, so nothing is said about them.`),
  othersTitle: 'The other addresses you pasted',
  othersMore: (count: number) => `And ${String(count)} more. Paste one alone to see what stands out in it.`,
  onwardTitle: 'Where it sends you',
  stepsTitle: 'How to be sure',
  signsTitle: 'What stands out',
  clickedTitle: 'Already clicked, or typed something?',
  clickedLink: 'See what to do now',
  practiceTitle: 'Learn to spot it without a checker',
  practiceBody: 'PhishAI shows you realistic emails, calls and websites, and explains the red flags after every answer.',
  practiceLink: 'Try the free demo',
} as const

/** Addresses to try: each shows another trick. The attackers’ names are made up and on nobody’s list of real ones. */
export const SAMPLES = [
  { label: 'A name in the wrong place', value: 'https://www.paypal.com.account-check.example/signin' },
  { label: 'A digit for a letter', value: 'https://www.paypa1.example/' },
  { label: 'A true domain', value: 'https://www.chase.com/' },
  { label: 'A sender with a free mailbox', value: 'PayPal Support <paypal.support@gmail.com>' },
] as const

/** The rule the checker works by, shown on one address. */
export const anatomy = {
  title: 'Only one part counts',
  parts: [
    { text: 'https://www.paypal.com.', title: 'In front', body: 'Whoever owns the middle part can write anything here, a company’s name too.', counts: false },
    { text: 'account-check.example', title: 'The registered name', body: 'Somebody registered this. The page belongs to them and to nobody else.', counts: true },
    { text: '/signin', title: 'After the slash', body: 'Also free to choose. It says nothing about the owner.', counts: false },
  ],
  note: 'Made up. PayPal has nothing to do with this address, although it names PayPal first.',
} as const

export const howItWorks = {
  title: 'What it looks at',
  items: [
    { title: 'The domain that counts', body: 'An address is read from the right. The checker finds the part somebody registered, with the public list of endings that browsers use, and marks it.' },
    { title: 'Company names in the wrong place', body: 'It knows the true domains of more than 50 companies that scams often copy, and sees when one is named in an address that belongs to someone else.' },
    { title: 'Letters that are not what they seem', body: 'A digit for a letter, a letter from another alphabet, or a name that is one letter off.' },
    { title: 'Ways to hide the real address', body: 'An @ sign, a number for a name, a shortened link, or a link that passes you on to another one.' },
  ],
  limitsTitle: 'What it cannot tell you',
  limits: [
    'It reads the address only. It does not open the page, so it cannot say what is on it.',
    'It has no list of reported pages. A new or unknown address may still belong to a scam.',
    'A true address can carry a false message. Accounts get taken over, and the sender’s name on an email can be forged.',
  ],
} as const

export const checkFaq = {
  title: 'Questions people ask',
  items: [
    {
      question: 'How do I check a link without opening it?',
      answer: 'Copy it instead of clicking it: press and hold on a phone, right click on a computer. Paste it above. The part that counts is the last name before the first single slash.',
    },
    {
      question: 'Is it dangerous to paste a bad link here?',
      answer: 'No. Text in a box does nothing until something opens it, and this page never does. The check runs in your browser and works with your connection switched off once the page has loaded.',
    },
    {
      question: 'Does a padlock or https mean that a site is real?',
      answer: 'No. It means the connection is private, not that the owner is who they say. Fake sites have a padlock too.',
    },
    {
      question: 'The checker found nothing. Can I open the link?',
      answer: 'Finding nothing is not proof. If you did not expect the message, go to the company yourself: type its address, use its app, or call a number you already have.',
    },
  ],
} as const
