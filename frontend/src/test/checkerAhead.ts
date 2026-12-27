// Shared by the link checker's tests (features/check).
const HIGH = [['lookalike_domain', 'high']]
const WRITTEN_TOGETHER = { flags: ['non_ascii'], findings: [['lookalike_domain', 'medium']] }
const borrows = (imitates: string, structure: string) => ({ imitates, structure, findings: HIGH })
/**
 * Where the site reads more than the backend does today (ahead.ts says why), address by
 * address: what the site answers instead. Once the backend reads one the same way, its case
 * fails here until the line, and the rule in ahead.ts, are gone.
 */
export const AHEAD: Readonly<Record<string, Partial<{ owner: string | null; imitates: string | null; structure: string | null; flags: string[]; findings: string[][] }>>> = {
  // A name of several words with its own word breaks.
  'https://bank-of-america-alert.com/login': borrows('bankofamerica', 'combo'),
  'https://wells-fargo-verify.com/': borrows('wellsfargo', 'combo'),
  'https://cash-app-support.com/': borrows('cashapp', 'combo'),
  'https://pay-pa1-help.com/': borrows('paypal', 'digits'),
  'https://bank-of-america.login-help.example/': borrows('bankofamerica', 'subdomain'),
  // Digits for letters in front of somebody else's domain.
  'https://paypa1.secure-login.com/': borrows('paypal', 'digits'),
  // A whole name in letters of other alphabets that pass for plain ones.
  'https://xn--80ak6aa92e.com/': borrows('apple', 'homoglyph'),
  'https://аррӏе.com/': borrows('apple', 'homoglyph'),
  'https://сһаѕе.com/': borrows('chase', 'homoglyph'),
  'https://pɑypal.com/': borrows('paypal', 'homoglyph'),
  'https://pαypαl-help.com/': borrows('paypal', 'homoglyph'),
  'https://ρaypal.com/': borrows('paypal', 'homoglyph'),
  // A company's own domain that no practice scenario names.
  'https://www.youtube-nocookie.com/embed/x': { owner: 'youtube', imitates: null, structure: null, findings: [] },
  'https://www.google-analytics.com/': { owner: 'google', imitates: null, structure: null, findings: [] },
  // Alphabets that one language writes together.
  'https://例え.jp/': WRITTEN_TOGETHER,
  'https://お名前.com/': WRITTEN_TOGETHER,
  'https://tシャツ.jp/': WRITTEN_TOGETHER,
  'https://iノート.jp/': WRITTEN_TOGETHER,
  'https://한글漢字.kr/': WRITTEN_TOGETHER,
  'https://ㄅ中.tw/': WRITTEN_TOGETHER,
}
