import type { Guide } from '../guide.ts'

export const guide: Guide = {
  slug: 'how-to-read-a-web-address',
  lead: 'Scam addresses are built to be read from the left. Read them from the right and the trick falls apart.',
  short: [
    'Find the first single slash after https://. Everything that counts is just before it.',
    'From there, read to the left: the ending, such as .com, and the one name in front of it. That pair is the domain, and somebody owns it.',
    'Whatever stands further left was chosen by that owner. It can say paypal.com and mean nothing.',
  ],
  sections: [
    {
      id: 'three-steps',
      heading: 'The three steps',
      blocks: [
        {
          kind: 'steps',
          items: [
            { title: 'Cut off the end', text: 'Skip https:// and stop at the next slash, question mark or hash sign. Nothing after that point says who owns the page.' },
            { title: 'Read from the right', text: 'Take the ending and the one name in front of it. Some endings have two parts, such as .co.uk, and then the name is in front of both.' },
            { title: 'Ask whose it is', text: 'Is that pair exactly the domain the company uses? A word added, a letter changed or another ending makes it somebody else’s.' },
          ],
        },
        {
          kind: 'addresses',
          caption: 'Five addresses with the part that counts marked. The ones ending in .example are made up.',
          items: [
            { before: 'https://www.', domain: 'paypal.com', after: '/signin', is: 'real', verdict: 'PayPal’s own domain' },
            { before: 'https://www.paypal.com.', domain: 'account-check.example', after: '/signin', is: 'fake', verdict: 'Not PayPal', why: 'Its name was put in front of another domain.' },
            { before: 'https://', domain: 'paypal-account.example', after: '/signin', is: 'fake', verdict: 'Not PayPal', why: 'A hyphen does not split a name, it makes a new one.' },
            { before: 'https://www.', domain: 'paypa1.example', after: '/signin', is: 'fake', verdict: 'Not PayPal', why: 'The last letter is the digit 1.' },
            { before: 'https://', domain: 'account-check.example', after: '/paypal.com/signin', is: 'fake', verdict: 'Not PayPal', why: 'After the slash, anybody can write anything.' },
          ],
        },
      ],
    },
    {
      id: 'name-in-front',
      heading: 'The best trick: the real name in front',
      blocks: [
        { kind: 'text', text: 'This one catches careful people, because the address really does begin with the company’s own domain. On a narrow screen, that beginning may be all you see.' },
        { kind: 'scenario', id: 'demo-web-04', caption: 'From the free demo, rated 5 of 5 for difficulty.' },
      ],
    },
    {
      id: 'shown-and-real',
      heading: 'The link you see is not the link you follow',
      blocks: [
        { kind: 'text', text: 'The words of a link can be a web address, and still lead to another one. In this email the button shows Apple’s real address. The line under the message shows where it goes.' },
        { kind: 'scenario', id: 'demo-email-03', caption: 'From the free demo. Compare the button with the line under it.' },
        { kind: 'text', text: 'To see where a link goes without opening it, rest the pointer on it on a computer, or press and hold it on a phone.' },
      ],
    },
    {
      id: 'real-one',
      heading: 'What a real one looks like',
      blocks: [
        { kind: 'text', text: 'Extra words in front are not a bad sign on their own. Companies use them too. Here the domain at the end is eBay’s, so the word in front is eBay’s as well.' },
        { kind: 'scenario', id: 'demo-web-03', caption: 'From the free demo: a real sign in address.' },
      ],
    },
    {
      id: 'not-proof',
      heading: 'Two things that prove nothing',
      blocks: [
        {
          kind: 'list',
          items: [
            { text: 'The padlock. The FBI says not to trust a website just because it has a lock icon or https in its address.', source: 'fbiPadlock' },
            { text: 'A name that looks right at a glance. The FBI describes scammers changing just one letter, symbol or number of a real address, so read it slowly.', source: 'fbiSpoofing' },
          ],
        },
        { kind: 'checker' },
      ],
    },
  ],
  questions: [
    { question: 'Which part of a web address is the domain?', answer: 'The ending and the one name in front of it, read from the first single slash to the left. In https://signin.ebay.com/ it is ebay.com.' },
    { question: 'Can a real company use a different ending?', answer: 'Yes, some own several. That is why a different ending is a reason to check and not proof of a scam. Open the site you already know and go on from there.' },
    { question: 'What does xn at the start of a name mean?', answer: 'It is how a browser writes a name with letters from another alphabet. It is normal for names in Arabic, Chinese or Greek. In the name of a company that writes in English it is a strong warning, because some foreign letters look the same as ours.' },
  ],
  next: ['fake-sign-in-pages', 'fake-payment-emails'],
}
