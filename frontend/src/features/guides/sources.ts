// Where the guides' facts come from: public bodies first, and the company itself for its own rules.
// The short tag is shown beside the sentence, the full name in the list at the end of the page.

export type GuideSource = { short: string; name: string; url: string }

export const SOURCES = {
  ftcPhishing: { short: 'FTC', name: 'Federal Trade Commission: How to recognize and avoid phishing scams', url: 'https://consumer.ftc.gov/articles/how-recognize-avoid-phishing-scams' },
  ftcScammed: { short: 'FTC', name: 'Federal Trade Commission: What to do if you were scammed', url: 'https://consumer.ftc.gov/articles/what-do-if-you-were-scammed' },
  ftcGiftCards: { short: 'FTC', name: 'Federal Trade Commission: Avoiding and reporting gift card scams', url: 'https://consumer.ftc.gov/articles/avoiding-and-reporting-gift-card-scams' },
  ftcTexts: { short: 'FTC, 2025', name: 'Federal Trade Commission: Top text scams of 2024', url: 'https://www.ftc.gov/news-events/data-visualizations/data-spotlight/2025/04/top-text-scams-2024' },
  ftcBankCall: { short: 'FTC, 2024', name: 'Federal Trade Commission: Got a call about fraud activity on your bank account? It could be a scammer', url: 'https://consumer.ftc.gov/consumer-alerts/2024/06/got-call-about-fraud-activity-your-bank-account-it-could-be-scammer' },
  ftcCallerId: { short: 'FTC, 2016', name: 'Federal Trade Commission: Scammers can fake caller ID info', url: 'https://consumer.ftc.gov/consumer-alerts/2016/05/scammers-can-fake-caller-id-info' },
  ftcTechSupport: { short: 'FTC', name: 'Federal Trade Commission: How to spot, avoid and report tech support scams', url: 'https://consumer.ftc.gov/articles/how-spot-avoid-and-report-tech-support-scams' },
  ftcFreeze: { short: 'FTC', name: 'Federal Trade Commission: Credit freezes and fraud alerts', url: 'https://consumer.ftc.gov/articles/credit-freezes-and-fraud-alerts' },
  identityTheft: { short: 'IdentityTheft.gov', name: 'IdentityTheft.gov: steps after your identity is stolen', url: 'https://www.identitytheft.gov/Steps' },
  fbiSpoofing: { short: 'FBI', name: 'FBI: Spoofing and phishing', url: 'https://www.fbi.gov/how-we-can-help-you/scams-and-safety/common-frauds-and-scams/spoofing-and-phishing' },
  fbiPadlock: { short: 'FBI, 2019', name: 'FBI: Cyber actors exploit secure websites in phishing campaigns', url: 'https://www.ic3.gov/PSA/2019/PSA190610' },
  fbiTolls: { short: 'FBI, 2024', name: 'FBI: Smishing scam regarding debt for road toll services', url: 'https://www.ic3.gov/PSA/2024/PSA240412' },
  fbiTransfers: { short: 'FBI, 2024', name: 'FBI: Business email compromise, the $55 billion scam', url: 'https://www.ic3.gov/PSA/2024/PSA240911' },
  fbiProperty: { short: 'FBI, 2023', name: 'FBI: Business email compromise and real estate', url: 'https://www.ic3.gov/PSA/2023/PSA230609' },
  fbiReport2024: { short: 'FBI, 2024', name: 'FBI Internet Crime Report 2024', url: 'https://www.ic3.gov/AnnualReport/Reports/2024_IC3Report.pdf' },
  uspis: { short: 'US Postal Inspection Service', name: 'US Postal Inspection Service: Package tracking text scams', url: 'https://www.uspis.gov/news/scam-article/smishing-package-tracking-text-scams' },
  cfpbClosing: { short: 'CFPB', name: 'Consumer Financial Protection Bureau: Mortgage closing scams', url: 'https://www.consumerfinance.gov/archive/blog/mortgage-closing-scams-how-protect-yourself-and-your-closing-funds/' },
  cfpbDebit: { short: 'CFPB', name: 'Consumer Financial Protection Bureau: Getting money back after a transaction you did not make', url: 'https://www.consumerfinance.gov/ask-cfpb/how-do-i-get-my-money-back-after-i-discover-an-unauthorized-transaction-or-money-missing-from-my-bank-account-en-1017/' },
  ncscSpot: { short: 'NCSC', name: 'UK National Cyber Security Centre: How to spot a scam', url: 'https://www.ncsc.gov.uk/collection/phishing-scams/spot-scams' },
  ncscRespond: { short: 'NCSC', name: 'UK National Cyber Security Centre: Responding to a phishing message', url: 'https://www.ncsc.gov.uk/section/respond-recover/phishing' },
  ncscPhishing: { short: 'NCSC', name: 'UK National Cyber Security Centre: Phishing attacks, defending your organisation', url: 'https://www.ncsc.gov.uk/guidance/phishing' },
  cisaSignIn: { short: 'CISA, 2024', name: 'US Cybersecurity and Infrastructure Security Agency: Mobile communications best practice', url: 'https://www.cisa.gov/sites/default/files/2024-12/guidance-mobile-communications-best-practices.pdf' },
  paypalInvoices: { short: 'PayPal', name: 'PayPal: Fake invoices and money requests', url: 'https://www.paypal.com/us/cshelp/article/help1059' },
  googleHacked: { short: 'Google', name: 'Google: Secure a hacked or compromised account', url: 'https://support.google.com/accounts/answer/6294825' },
} as const satisfies Record<string, GuideSource>

export type SourceId = keyof typeof SOURCES
