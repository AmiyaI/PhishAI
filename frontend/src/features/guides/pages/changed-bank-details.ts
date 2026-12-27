import type { Guide } from '../guide.ts'

export const guide: Guide = {
  slug: 'changed-bank-details',
  lead: 'A house deposit, a car, a builder’s invoice. Just before you pay, an email says the bank details have changed. Stop there and make one call.',
  short: [
    'Treat every change of bank details as false until you have heard it from a person you called.',
    'Call a number you had before the email came. Not the one in the email, and not by replying.',
    'Already sent it? Call your bank this minute and ask it to recall the wire. Hours count.',
  ],
  sections: [
    {
      id: 'example',
      heading: 'What the email looks like',
      blocks: [
        { kind: 'text', text: 'It arrives in the middle of a real sale. It knows the names, the address and the date, because somebody has been reading one of the mailboxes.' },
        {
          kind: 'made-up',
          verdict: 'phishing',
          caption: 'Written for this guide. The firm, the people and the addresses are made up.',
          message: {
            type: 'scenario',
            scenario: {
              id: 'guide-changed-bank-details',
              type: 'email',
              difficulty: 5,
              organization: { id: 'example-title', name: 'Example Title Company', logo: null, color: '#2F4858' },
              content: {
                fromName: 'Morgan Lee, Example Title Company',
                fromAddress: 'morgan@exarnpletitle.example',
                subject: 'Re: Closing on Friday: updated wire instructions',
                body: 'Hi Sam,\n\nWe are all set for Friday. One change: our account is under audit this week, so please wire the closing funds to the account in the attached instructions instead of the one I gave you earlier.\n\nPlease send it today so that we do not lose the closing date. I am in meetings all day, so email is best.\n\nMorgan',
              },
            },
            flags: [
              { category: 'money_transfer_request', evidence: 'please wire the closing funds to the account in the attached instructions instead of the one I gave you earlier', label: 'Changes where the money goes' },
              { category: 'sender_mismatch', evidence: 'morgan@exarnpletitle.example', label: 'One letter is really two: r and n for m' },
              { category: 'urgency_or_threat', evidence: 'Please send it today so that we do not lose the closing date' },
              { category: 'secrecy_request', evidence: 'I am in meetings all day, so email is best', label: 'Keeps you from calling' },
            ],
          },
          explanation:
            'The real firm in this story is at exampletitle.example. Would you have seen the difference? Many people would not, and sometimes there is none, because the real mailbox was taken over. That is why the call matters more than the reading.',
        },
      ],
    },
    {
      id: 'how',
      heading: 'How it works',
      blocks: [
        { kind: 'text', text: 'Somebody gets into the mailbox of an agent, a lawyer, a supplier or you. They read along and wait until a payment is near. Then they write, from that mailbox or from one that looks like it.' },
        { kind: 'text', text: 'The FBI calls this business email compromise. Between October 2013 and December 2023 it counted 305,033 incidents worldwide and about $55.5 billion in exposed losses, which includes money that was stopped in time.', source: 'fbiTransfers' },
      ],
    },
    {
      id: 'call',
      heading: 'The call to make before you pay',
      blocks: [
        {
          kind: 'steps',
          items: [
            { title: 'Agree early', text: 'At the first meeting, choose two people you will trust about payment, and save their numbers. For a home purchase, the US consumer bureau suggests agreeing on a code phrase as well.', source: 'cfpbClosing' },
            { title: 'Call the saved number', text: 'The FBI’s advice is to check every change of account in a second way, not in the channel it came through.', source: 'fbiTransfers' },
            { title: 'Let them read it to you', text: 'Ask the other person to read out the name on the account and its number. Compare them with what you have. Do not read yours out first and ask if it is right.' },
            { title: 'Check that it arrived', text: 'Call again soon after you pay. If it is not there, you are still early enough to act.' },
          ],
        },
        { kind: 'text', text: 'You can say it like this: I have an email with new bank details. I do not send money on an email. Please read me the account that you want it on.' },
      ],
    },
    {
      id: 'sent',
      heading: 'If the money is already on its way',
      blocks: [
        {
          kind: 'steps',
          items: [
            { title: 'Call your bank', text: 'Say that it is a wire fraud and ask for a recall. Ask the bank to contact the bank that received it.', source: ['fbiProperty', 'cfpbClosing'] },
            { title: 'File a report at ic3.gov', text: 'That is the FBI’s own site for this. Do it whatever the amount, and as early as you can.', source: 'fbiProperty' },
            { title: 'Warn the other side', text: 'By phone. Their mailbox may be the one that was broken into, and other people may be about to pay.' },
          ],
        },
        { kind: 'text', text: 'It can work. In one case in the FBI’s 2024 report a home buyer wired $956,342 to a false account, and $955,060 of it was stopped.', source: 'fbiReport2024' },
      ],
    },
    {
      id: 'business',
      heading: 'If people pay you by wire',
      blocks: [
        { kind: 'text', text: ['Tell every client at the start that your bank details will not change by email, and which number to call. If your name is one that others might copy, see ', { text: 'Brand watch', to: '/brand-watch' }, '.'] },
      ],
    },
  ],
  questions: [
    { question: 'The email came in the same conversation as before. Can it still be false?', answer: 'Yes. If a mailbox was taken over, the false message arrives in the real conversation, from the real address. Only a call tells you.' },
    { question: 'Can I get a wire transfer back?', answer: 'Sometimes, if you act fast. Call your bank at once and ask for a recall, then file a report at ic3.gov. There is no certainty, and every hour makes it harder.' },
    { question: 'Is it rude to call and check?', answer: 'No. Anyone who handles large payments knows this scam and will be glad that you called. If somebody is annoyed by it, that is worth noticing.' },
  ],
  next: ['clicked-a-phishing-link', 'fake-payment-emails'],
}
