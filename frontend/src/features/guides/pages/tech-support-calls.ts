import type { Guide } from '../guide.ts'

export const guide: Guide = {
  slug: 'tech-support-calls',
  lead: 'Two requests settle it. Nobody honest calls you to take over your screen, and nobody honest is paid in gift cards.',
  short: [
    'Hang up. Apple, Microsoft and your internet provider do not call because your computer has a virus.',
    'A warning on your screen with a phone number in it is part of the scam. Close the page and do not call.',
    'Anyone who tells you to pay with a gift card is a scammer, whatever the reason.',
  ],
  sections: [
    {
      id: 'call',
      heading: 'Listen to the call',
      blocks: [
        { kind: 'text', text: 'It is short and it has everything: a famous name, something frightening that is happening right now, a tool to install and a strange way to pay.' },
        { kind: 'scenario', id: 'demo-voice-02', caption: 'From the free demo. The voice is computer made and the number is reserved for fiction.' },
        { kind: 'text', text: 'The FTC says that real tech companies will not contact you by phone, email or text to say that something is wrong with your computer, and that real warnings never ask you to call a number.', source: 'ftcTechSupport' },
      ],
    },
    {
      id: 'remote-control',
      heading: 'What happens if you let them in',
      blocks: [
        { kind: 'text', text: 'The tool they name is often a real one, made for honest support. In the wrong hands it shows them all that you can see. A typical visit goes like this:' },
        {
          kind: 'list',
          items: [
            { text: 'They open a normal list of system messages and call it proof of a virus.' },
            { text: 'They ask you to sign in to your bank, to pay or to check that a refund arrived.' },
            { text: 'They darken the screen, or keep you talking, while they move money.' },
          ],
        },
        { kind: 'text', text: ['If somebody is connected right now, turn off the wifi and pull the network cable, or turn the computer off. Then ', { text: 'follow these steps', to: '/guides/clicked-a-phishing-link#device' }, '.'] },
      ],
    },
    {
      id: 'gift-cards',
      heading: 'Gift cards: the same ending in many stories',
      blocks: [
        { kind: 'text', text: 'Support calls, prizes, unpaid taxes, a boss who needs a favour. The story hardly matters. This one is about a prize.' },
        { kind: 'scenario', id: 'demo-email-02', caption: 'From the free demo. Count how many things it wants.' },
        { kind: 'text', text: 'Once you read out the number on a gift card, the money on it can be gone at once. That is why scammers like them. The FTC’s rule: only scammers tell you to buy a gift card and give them the numbers.', source: 'ftcGiftCards' },
      ],
    },
    {
      id: 'paid',
      heading: 'If you already paid with a gift card',
      blocks: [
        {
          kind: 'steps',
          items: [
            { title: 'Contact the company that issued the card', text: 'Say that the card was used in a scam and ask for the money back. Do it even if some time has passed.', source: 'ftcGiftCards' },
            { title: 'Keep the card and the receipt', text: 'The issuer will ask for both.', source: 'ftcScammed' },
            { title: 'Report it', text: 'In the US, tell the FTC at ReportFraud.ftc.gov.', source: 'ftcGiftCards' },
          ],
        },
      ],
    },
  ],
  questions: [
    { question: 'My screen is locked and tells me to call a number. What do I do?', answer: 'Do not call. It is nearly always just a web page that fills the screen. Close the browser. If it does not close, restart the computer and do not let the browser open the old pages again.' },
    { question: 'Does Microsoft or Apple ever call people?', answer: 'Not out of the blue about a problem with your device. They call back when you asked them to. If you are unsure, hang up and start the contact yourself on their website.' },
    { question: 'Can I get gift card money back?', answer: 'Sometimes, if the card has not been emptied yet. That is why speed matters: contact the issuer first and report it afterwards.' },
  ],
  next: ['bank-phone-scams', 'clicked-a-phishing-link'],
}
