import type { Guide } from '../guide.ts'

export const guide: Guide = {
  slug: 'fake-payment-emails',
  lead: 'You have an email about your account or a payment you do not know. Here is how to find out without touching anything in it.',
  short: [
    'Do not use the link, the button or the phone number in the email.',
    'Open the PayPal app, or type paypal.com yourself. If the message is true, you will see it there too.',
    'Nothing there? Then the email has nothing for you. Report it and delete it.',
  ],
  sections: [
    {
      id: 'fake',
      heading: 'A fake PayPal email, marked up',
      blocks: [
        { kind: 'text', text: 'The spelling is fine and the layout is neat. What gives it away is where it comes from, where it leads and what it wants.' },
        { kind: 'scenario', id: 'demo-email-01', caption: 'From the free demo. Nobody received this message, and nothing in it can be opened.' },
        { kind: 'text', text: 'The UK’s cyber security centre lists the pressure to look for: somebody with authority, a deadline, strong feelings, something scarce, or a story from the news. This one uses the first two.', source: 'ncscSpot' },
      ],
    },
    {
      id: 'real',
      heading: 'Now one that is fine',
      blocks: [
        { kind: 'text', text: 'A receipt also talks about money and your account. The difference is that it wants nothing from you.' },
        { kind: 'scenario', id: 'demo-email-04', caption: 'From the free demo: a message with no red flags.' },
        {
          kind: 'compare',
          caption: 'The two messages side by side',
          columns: ['The fake', 'The honest one'],
          rows: [
            ['The sender’s address only contains the company’s name', 'The sender’s address ends in the company’s own domain'],
            ['Wants you to confirm who you are', 'Says that you need to do nothing'],
            ['Gives you 24 hours', 'Has no deadline'],
            ['Only offers its own link', 'Tells you to go to the site or app yourself'],
          ],
        },
      ],
    },
    {
      id: 'sender',
      heading: 'Check who sent it',
      blocks: [
        { kind: 'text', text: 'The name of a sender is free text: anybody can call themselves PayPal. Open the details and read the address, from the right, after the @ sign.' },
        {
          kind: 'addresses',
          caption: 'What the end of a sender’s address tells you',
          items: [
            { before: 'service@', domain: 'paypal.com', after: '', is: 'real', verdict: 'PayPal’s own domain' },
            { before: 'service@', domain: 'paypal-security-verify.com', after: '', is: 'fake', verdict: 'Not PayPal', why: 'This is the sender in the fake above.' },
            { before: 'service@paypal.com.', domain: 'account-check.example', after: '', is: 'fake', verdict: 'Not PayPal', why: 'The name is in the wrong place.' },
            { before: 'paypal.support@', domain: 'gmail.com', after: '', is: 'mailbox', verdict: 'Not PayPal', why: 'Anybody can open a free mailbox with any name.' },
          ],
        },
        { kind: 'checker' },
      ],
    },
    {
      id: 'true-sender',
      heading: 'When the sender is real and it is still a scam',
      blocks: [
        { kind: 'text', text: 'The address is not enough on its own. A scammer can send you an invoice or a money request through PayPal itself. The email then really comes from PayPal, and the lie is in the note: a payment you never made, and a number to call.' },
        {
          kind: 'list',
          items: [
            { text: 'PayPal’s advice is not to pay it, not to call the number in the note, and to look in your account instead.', source: 'paypalInvoices' },
            { text: 'You owe nothing because somebody sent you an invoice. If you do not know the seller, you can ignore it.' },
          ],
        },
      ],
    },
    {
      id: 'report',
      heading: 'Report it, then delete it',
      blocks: [
        {
          kind: 'list',
          items: [
            { text: 'Forward a fake PayPal email to phishing@paypal.com.', source: 'paypalInvoices' },
            { text: 'In the US, forward any phishing email to reportphishing@apwg.org and tell the FTC at ReportFraud.ftc.gov.', source: 'ftcPhishing' },
            { text: ['Already clicked or typed something? ', { text: 'See what to do now', to: '/guides/clicked-a-phishing-link' }, '.'] },
          ],
        },
      ],
    },
  ],
  questions: [
    { question: 'What does a real PayPal email address look like?', answer: 'In the US it ends in paypal.com, right after the @ sign or after a dot. An address that only has PayPal somewhere in it, or that ends in gmail.com, is not from PayPal.' },
    { question: 'Is an email from paypal.com always safe?', answer: 'No. A real invoice or money request can carry a scammer’s note. Look in your account and never call a number that is given in the note.' },
    { question: 'I opened the email but clicked nothing. Is that a problem?', answer: 'Opening an email is rarely enough to cause harm. The scam needs you to follow the link, call the number or answer. Report it and delete it.' },
  ],
  next: ['clicked-a-phishing-link', 'how-to-read-a-web-address'],
}
