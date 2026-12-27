import type { Guide } from '../guide.ts'

export const guide: Guide = {
  slug: 'text-message-scams',
  lead: 'A parcel, a toll, a bank alert, a friendly stranger. The stories change, but the text always wants one small thing right now.',
  short: [
    'Do not tap the link and do not answer, not even with stop or a wrong number.',
    'Check it where you already have an account: the shop, the carrier’s site, the toll agency, your bank’s app.',
    'In the US, forward the text to 7726 so your phone company can act on it. Then delete it.',
  ],
  sections: [
    {
      id: 'package',
      heading: 'The package text',
      blocks: [
        { kind: 'text', text: 'Fake delivery texts were the kind people reported most to the FTC in 2024. The small fee is not the prize: the page behind the link collects your card.', source: 'ftcTexts' },
        {
          kind: 'made-up',
          verdict: 'phishing',
          caption: 'Written for this guide. The number is kept for fiction, and nobody can register an address that ends in .example.',
          message: {
            type: 'text',
            from: '(332) 555-0142',
            body: 'USPS: Your package is on hold because of an incomplete address. Update it within 12 hours and pay the $0.30 redelivery fee: https://usps-redelivery.example/track',
            flags: [
              { category: 'suspicious_link', evidence: 'https://usps-redelivery.example/track' },
              { category: 'urgency_or_threat', evidence: 'within 12 hours' },
              { category: 'payment_or_gift_card_request', evidence: 'pay the $0.30 redelivery fee', label: 'Asks for a payment by card' },
              { category: 'unexpected_attachment', evidence: 'Your package', label: 'Does not say which package' },
            ],
          },
          explanation:
            'USPS uses usps.com, and this address only has its name in it. The fee is tiny so that you do not think about it. The text does not say what the package is or who sent it, because the sender does not know.',
        },
        { kind: 'text', text: 'The US Postal Inspection Service says that USPS sends no tracking texts unless you asked for them first, and that those never contain a link.', source: 'uspis' },
      ],
    },
    {
      id: 'toll',
      heading: 'The unpaid toll',
      blocks: [
        { kind: 'text', text: 'The same trick with a road toll: a small amount, a late fee if you wait, and a link to pay. In April 2024 the FBI said it had received more than 2,000 complaints about these texts in just over a month.', source: 'fbiTolls' },
        { kind: 'text', text: 'If you did drive on a toll road, open the toll agency’s own site or call the number on its site, and look at your account there. The FBI gives the same advice, and then says to delete the text.', source: 'fbiTolls' },
      ],
    },
    {
      id: 'wrong-number',
      heading: 'The friendly wrong number',
      blocks: [
        { kind: 'text', text: 'There is no link here and nothing to check, so no filter and no tool will warn you. The sender wants a conversation. Weeks later it turns to money, often an investment.' },
        {
          kind: 'made-up',
          verdict: 'unclear',
          caption: 'Written for this guide. The person and the number are made up.',
          message: {
            type: 'text',
            from: '(646) 555-0187',
            body: 'Hi Anna, it was lovely to see you at dinner on Friday. Are we still on for golf this weekend?',
            flags: [
              { category: 'impersonation', evidence: 'Hi Anna', label: 'Meant for somebody else, or so it seems' },
              { category: 'impersonation', evidence: 'Are we still on for golf this weekend?', label: 'Invites a polite answer' },
            ],
          },
          explanation: 'On its own this could be an honest mistake. You still owe no answer. If you do reply and the stranger wants to stay in touch, that is the sign: people who dial a wrong number do not become your friend.',
        },
        { kind: 'text', text: 'The FTC lists these texts among the five kinds that make up about half of what people reported in 2024, with fake deliveries, job offers, bank alerts and unpaid tolls.', source: 'ftcTexts' },
      ],
    },
    {
      id: 'bank',
      heading: 'The bank alert',
      blocks: [
        { kind: 'text', text: ['A text asks if you made a payment, and you are to answer yes or no. Whatever you say, a caller follows up as your bank’s fraud team. ', { text: 'Hear what that call sounds like', to: '/guides/bank-phone-scams' }, '.'] },
        { kind: 'text', text: 'Your bank’s real alerts are in its app as well. Look there first.' },
      ],
    },
    {
      id: 'why',
      heading: 'Why it pays to report one',
      blocks: [
        { kind: 'text', text: 'People told the FTC they lost $470 million to scams that began with a text in 2024. That is only what was reported.', source: 'ftcTexts' },
        { kind: 'text', text: 'Forwarding a text to 7726 helps your phone company block similar ones. You can also tell the FTC at ReportFraud.ftc.gov.', source: 'ftcPhishing' },
        { kind: 'checker' },
      ],
    },
  ],
  questions: [
    { question: 'What happens if I reply to a scam text?', answer: 'You show that a person reads this number, and more messages may follow. If you already replied, you do not have to do anything else. Just stop, block the number and report it.' },
    { question: 'I tapped the link but typed nothing. Am I safe?', answer: 'Most of these pages need you to type something, so a tap alone is unlikely to cost you anything. Close the page, install nothing, and keep your phone up to date.' },
    { question: 'Can a scam text appear among real ones from my bank?', answer: 'Yes. Phones group texts by the name of the sender, and that name can be faked. The thread it appears in proves nothing.' },
  ],
  next: ['bank-phone-scams', 'clicked-a-phishing-link'],
}
