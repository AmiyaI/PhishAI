import type { Guide } from '../guide.ts'

export const guide: Guide = {
  slug: 'clicked-a-phishing-link',
  lead: 'It happens to careful people. What you do now depends on what you gave away. The most urgent comes first.',
  short: [
    'Is somebody in control of your device right now? Turn off its wifi and mobile data, or turn it off. Then call your bank from another phone.',
    'Gave money, a card, bank details or a code from your bank? Call your bank first, on the number on your card. Then read what else to do.',
    'Typed a password? Change it now on the real site, and everywhere else you use it.',
    'Only opened the page? You most likely need to do nothing more. Close it.',
  ],
  shortLeadsTo: [['device'], ['money', 'card', 'code'], ['password'], ['only-clicked']],
  sections: [
    {
      id: 'device',
      heading: 'You installed something or let somebody control your device',
      blocks: [
        {
          kind: 'steps',
          items: [
            { title: 'Cut the connection', text: 'Turn off wifi and mobile data, and pull the network cable if there is one. Airplane mode is quick, but check that wifi is off too. If you are not sure, turn the device off. Nobody can control it while it is offline.' },
            { title: 'Call your bank from another phone', text: 'Do this now if you signed in to your bank, or if they could see an account or a card. Use the number on your card.' },
            { title: 'Remove the tool they had you install', text: 'While the device is still offline, delete the program or app.' },
            { title: 'Go online again only to clean it', text: 'Update your security software, run a full scan and delete what it finds.', source: 'ftcScammed' },
            { title: 'Change your passwords from another device', text: 'Not from this one until it is clean. If you are not sure that it is, take it to a repair shop that you choose yourself.' },
          ],
        },
      ],
    },
    {
      id: 'money',
      heading: 'You sent money',
      blocks: [
        {
          kind: 'list',
          items: [
            { text: 'By wire or bank transfer: call your bank now, say it was fraud and ask it to reverse or recall the payment.', source: 'ftcScammed' },
            { text: 'By card: tell the card company that it was a fraudulent charge and ask for the money back.', source: 'ftcScammed' },
            { text: 'By gift card: contact the company that issued it, and keep the card and the receipt.', source: 'ftcScammed' },
            { text: 'By a payment app such as Zelle, Venmo or Cash App: report the payment to the app and ask it to reverse it. If a card or a bank account is linked to the app, tell that bank or card company too.', source: 'ftcScammed' },
            { text: 'By cryptocurrency: contact the company you used to send it, say it was fraud and ask it to reverse the payment. Be prepared for a no: these payments can usually not be reversed.', source: 'ftcScammed' },
            { text: 'In cash by mail: call the US Postal Inspection Service at 877 876 2455 and ask it to stop the package. That costs a fee and works only inside the US, before it is delivered. If another delivery company has it, call that one.', source: 'ftcScammed' },
            { text: ['Whatever the amount, ', { text: 'file a report with the FBI as well', to: '/guides/changed-bank-details#sent' }, '. Do it after the call, not before.'] },
          ],
        },
      ],
    },
    {
      id: 'card',
      heading: 'You gave your card or bank details',
      blocks: [
        {
          kind: 'steps',
          items: [
            { title: 'Call the number on your card', text: 'Ask for the card to be blocked and replaced. Do it even if you see no charge yet.' },
            { title: 'Look through your recent payments', text: 'Report each one you did not make. In the US, how much of a debit card loss you carry can depend on how fast you report it: the consumer bureau describes a limit of $50 within two business days and up to $500 after that. Wait more than 60 days after the statement, and you may carry all that follows.', source: 'cfpbDebit' },
            { title: 'Keep looking for a few weeks', text: 'Card details are often used later. Turn on payment alerts in your bank’s app.' },
          ],
        },
      ],
    },
    {
      id: 'password',
      heading: 'You typed a password',
      blocks: [
        {
          kind: 'steps',
          items: [
            { title: 'Change it on the real site', text: 'Type the address yourself. Do not go back through the message.' },
            { title: 'Change it wherever you used it', text: 'Scammers try the same password on other sites. Your email account comes first, because it can reset all the others.', source: 'ncscRespond' },
            { title: 'Throw out anybody who got in', text: 'In the account’s security settings, sign out every other device. Check the recovery phone and email. In your mailbox, look for forwarding rules you did not make: Google lists all of this for a Google account.', source: 'googleHacked' },
            { title: 'Turn on two step sign in', text: 'Then a stolen password is not enough on its own.', source: 'ftcPhishing' },
          ],
        },
      ],
    },
    {
      id: 'code',
      heading: 'You read out a code or approved a sign in',
      blocks: [
        { kind: 'text', text: 'Then somebody may be in your account now. Do the steps for a password at once, and sign out all other devices first. If it is a bank account, call the bank before anything else.' },
      ],
    },
    {
      id: 'identity',
      heading: 'You gave your Social Security number or a photo of your ID',
      blocks: [
        {
          kind: 'steps',
          items: [
            { title: 'Freeze your credit', text: 'It is free in the US, and it stops most new accounts in your name. Ask each of the three bureaus: Equifax, Experian and TransUnion. You can lift it at any time.', source: 'ftcFreeze' },
            { title: 'Get a plan at IdentityTheft.gov', text: 'The US government’s site asks what happened and gives you the steps and letters that fit.', source: 'identityTheft' },
          ],
        },
      ],
    },
    {
      id: 'work',
      heading: 'It was a work account or a work computer',
      blocks: [
        { kind: 'text', text: 'Tell your IT team now, before you try to fix it. The UK’s cyber security centre gives the same advice. They can stop what you cannot see, and an early call is worth more than a perfect one.', source: 'ncscRespond' },
      ],
    },
    {
      id: 'only-clicked',
      heading: 'You only clicked',
      blocks: [
        { kind: 'text', text: 'Close the page. If it offered a file, do not open it. The UK’s cyber security centre says that if you entered nothing, downloaded nothing and installed nothing, you are unlikely to need to do more.', source: 'ncscRespond' },
        { kind: 'text', text: 'Install any updates that are waiting for your phone, computer and browser. That closes the holes which bad pages look for.' },
      ],
    },
    {
      id: 'report',
      heading: 'Then report it',
      blocks: [
        {
          kind: 'list',
          items: [
            { text: 'Emails: forward them to reportphishing@apwg.org.', source: 'ftcPhishing' },
            { text: 'Texts in the US: forward them to 7726.', source: 'ftcPhishing' },
            { text: 'Any scam in the US: tell the FTC at ReportFraud.ftc.gov.', source: 'ftcPhishing' },
            { text: 'The company that was copied. Its real site has a page for this, often under security.' },
          ],
        },
        { kind: 'text', text: 'Expect more messages in the next weeks. Somebody who offers to get your money back for a fee is the same scam again.' },
      ],
    },
  ],
  questions: [
    { question: 'Can I get a virus just from clicking a link?', answer: 'It is possible but rare on a device that is up to date. Most phishing pages want you to type something. Close the page, install nothing and run your updates.' },
    { question: 'Should I turn my phone off after clicking a phishing link?', answer: 'You do not need to. Close the page. Turning off the connection only matters if you installed something or if somebody is controlling the device.' },
    { question: 'How do I know if my account was taken over?', answer: 'Look for sign ins from places you do not know, changed recovery details, sent messages you did not write and password resets you did not ask for. The account’s security page shows most of this.' },
  ],
  next: ['how-to-read-a-web-address', 'fake-sign-in-pages'],
}
