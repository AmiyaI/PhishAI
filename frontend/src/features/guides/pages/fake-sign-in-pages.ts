import type { Guide } from '../guide.ts'

export const guide: Guide = {
  slug: 'fake-sign-in-pages',
  lead: 'The logo, the colours and the layout can all be copied in minutes. Two things cannot: the address, and how you got there.',
  short: [
    'Did a message bring you here? Close the page and open the site yourself.',
    'Read the domain in the address bar before you type anything.',
    'If your password manager does not offer your password, stop. It may not know this site because it is not the real one.',
  ],
  sections: [
    {
      id: 'simple-fake',
      heading: 'A simple fake',
      blocks: [
        { kind: 'text', text: 'Start at the top of the window, not in the middle of the page. The page itself looks right, and that is the point of it.' },
        { kind: 'scenario', id: 'demo-web-01', caption: 'From the free demo, rated 1 of 5 for difficulty.' },
      ],
    },
    {
      id: 'asks-too-much',
      heading: 'A fake that asks too much',
      blocks: [
        { kind: 'text', text: 'A sign in page needs enough to know that it is you. A fake one collects whatever it can use later, so count the boxes.' },
        { kind: 'scenario', id: 'demo-web-02', caption: 'From the free demo. Look at the address, then at what it wants from you.' },
      ],
    },
    {
      id: 'real',
      heading: 'A real one, to compare',
      blocks: [
        { kind: 'scenario', id: 'demo-web-05', caption: 'From the free demo: a real sign in address.' },
        {
          kind: 'compare',
          caption: 'What to compare, and what to ignore',
          columns: ['Tells you something', 'Tells you nothing'],
          rows: [
            ['The domain in the address bar', 'The logo and the colours'],
            ['How you got to the page', 'The padlock'],
            ['Which details it wants', 'Correct spelling'],
            ['Whether your password manager knows the site', 'Links to help and privacy at the bottom'],
          ],
        },
        { kind: 'text', text: 'About the padlock: the FBI warns that scam sites use it too, because people were taught to look for it.', source: 'fbiPadlock' },
      ],
    },
    {
      id: 'habits',
      heading: 'Three habits that work even when you miss the signs',
      blocks: [
        {
          kind: 'steps',
          items: [
            { title: 'Never sign in from a message', text: 'Type the address, use a bookmark or open the app. Then it does not matter how good the fake is, because you never see it.' },
            { title: 'Let a password manager fill it in', text: 'The UK’s cyber security centre says some password managers recognise real websites and will not fill in your password on a fake one. If yours stays quiet, do not paste the password yourself.', source: 'ncscPhishing' },
            { title: 'Use a passkey where you can', text: 'A code from a text or an app can be typed into a fake page like a password. The US cyber security agency names passkeys and security keys as the kind of sign in that resists this.', source: 'cisaSignIn' },
          ],
        },
        { kind: 'checker' },
      ],
    },
  ],
  questions: [
    { question: 'I typed my password into a fake page. What now?', answer: 'Change it on the real site right away, and everywhere else you use it. Start with your email account if it shares that password, because it can reset the others.' },
    { question: 'The page let me in afterwards. Does that mean it was real?', answer: 'No. Many fake pages send you on to the real site once they have your password, so that you notice nothing. What counts is the domain you typed it into.' },
    { question: 'Does two step sign in protect me on a fake page?', answer: 'It helps when only your password is stolen. A code can still be passed on if you type it into the fake page or read it to a caller. A passkey is much harder to trick.' },
  ],
  next: ['how-to-read-a-web-address', 'clicked-a-phishing-link'],
}
