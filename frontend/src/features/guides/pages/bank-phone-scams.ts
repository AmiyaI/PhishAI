import type { Guide } from '../guide.ts'

export const guide: Guide = {
  slug: 'bank-phone-scams',
  lead: 'The screen shows your bank’s name and the caller knows yours. Neither proves anything. One answer is always safe.',
  short: [
    'Say: I will call you back. Then hang up.',
    'Call the number on the back of your card or on your statement. Never one the caller gives you.',
    'Never read out a code, a PIN or a password, and never move money to keep it safe. No bank needs that from you.',
  ],
  sections: [
    {
      id: 'scam-call',
      heading: 'Listen to a scam call',
      blocks: [
        { kind: 'text', text: 'Play it, or read it. The caller is calm and polite, and starts with good news: the payment was stopped. Then come the requests.' },
        { kind: 'scenario', id: 'demo-voice-03', caption: 'From the free demo. The voice is computer made and the number is reserved for fiction.' },
      ],
    },
    {
      id: 'the-code',
      heading: 'Why they want the code',
      blocks: [
        { kind: 'text', text: 'The caller already has your password, or is resetting it while you talk. Your bank then sends you a code to be sure that it is you. Read it out, and the caller is in.' },
        { kind: 'text', text: 'The FTC puts it plainly: nobody who calls you out of the blue needs that code. Anyone who asks for it is a scammer.', source: 'ftcBankCall' },
      ],
    },
    {
      id: 'honest-call',
      heading: 'An honest call, to compare',
      blocks: [
        { kind: 'text', text: 'Real banks do call. This one could be real and could be false, and it makes no difference, because it asks for nothing you could lose.' },
        { kind: 'scenario', id: 'demo-voice-04', caption: 'From the free demo: a call with no red flags.' },
        {
          kind: 'compare',
          caption: 'The two calls side by side',
          columns: ['The scam', 'The honest call'],
          rows: [
            ['Wants your card number and security code', 'Wants nothing from you'],
            ['Wants you to read out a code', 'Tells you to use the app you already have'],
            ['You have ten minutes', 'There is no deadline'],
            ['Everything must happen on this call', 'You can go to a branch instead'],
          ],
        },
      ],
    },
    {
      id: 'caller-id',
      heading: 'Why the name on the screen means nothing',
      blocks: [
        { kind: 'text', text: 'A caller can make your phone show any name or number, your bank’s included. The FTC has warned about this for years.', source: 'ftcCallerId' },
        { kind: 'text', text: 'Knowing your name, your address or the last digits of your card proves nothing either. Such details leak, and they are sold.' },
      ],
    },
    {
      id: 'what-to-say',
      heading: 'What to say when you are not sure',
      blocks: [
        {
          kind: 'steps',
          items: [
            { title: 'End it politely', text: 'Say that you will call back. A real employee will not mind. A scammer will argue, scare you or say that there is no time.' },
            { title: 'Find the number yourself', text: 'Use your card, your statement or the bank’s app. The FTC says the same: use a number you know to be right.', source: 'ftcBankCall' },
            { title: 'Ask what they see', text: 'Tell your bank about the call. If something is wrong with your account, it will see it, and you are now talking to the right people.' },
          ],
        },
        { kind: 'text', text: ['Already gave them something? ', { text: 'Here is what to do, in order', to: '/guides/clicked-a-phishing-link' }, '.'] },
      ],
    },
  ],
  questions: [
    { question: 'Would my bank ever ask me to move money to a safe account?', answer: 'No. There is no safe account. If money has to be protected, the bank can do that itself. Anybody who asks you to transfer it is stealing it.' },
    { question: 'Can a bank ask security questions on the phone?', answer: 'When you call your bank, it has to make sure that it is you. When somebody calls you, it is the other way round: they have to prove who they are, and on that call they cannot. So call back.' },
    { question: 'The caller knew my last payments. How?', answer: 'They may have got into your email or your account, or bought the details. Treat it as a reason to hang up and call the bank now.' },
  ],
  next: ['clicked-a-phishing-link', 'tech-support-calls'],
}
