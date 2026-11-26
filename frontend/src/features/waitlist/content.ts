// Waitlist copy, kept in one place so the copy rules test (landing/content.test.ts) checks
// it. Plain and honest: no dates, numbers of people or scarcity PhishAI cannot back.

export const waitlistPage = {
  title: 'Join the waitlist',
  description:
    'New accounts are not open yet. Leave your email address to hear when they open. The demo works now, with no account.',
  emailLabel: 'Email',
  submit: 'Join the waitlist',
  submitting: 'Joining',
  privacyLead: 'The',
  privacyLink: 'privacy page',
  privacyTail: 'says what is kept and why.',
  /**
   * A receipt, the same for every accepted request: the API answers a new address, a
   * listed one, one past its retention and a caught bot alike (202), so the page cannot
   * say the address is on the list, only what happens if it is.
   */
  successTitle: 'Request received',
  successBody:
    'If this address is on the waitlist when accounts open, PhishAI will email it once to say so. The privacy page says how long an address stays on it. Nothing else is sent to it.',
  tryDemo: 'Try the demo',
  haveAccount: 'Already have an account?',
  signIn: 'Sign in',
}

/** The sign up entry points in waitlist mode. */
export const waitlistEntry = {
  signInPrompt: 'New to PhishAI? Accounts are not open yet.',
  signInLink: 'Join the waitlist',
  demoBody:
    'Real scams adapt to what works on you. Accounts with scenarios aimed at the warning signs you miss are not open yet; join the waitlist to hear when they are.',
  demoCta: 'Join the waitlist',
  finalCtaNote: 'Accounts are not open yet.',
  finalCtaLink: 'Join the waitlist',
  /** FAQ answers that would say more than is true while accounts are closed, by question. */
  faqAnswers: {
    'Is PhishAI free?':
      'Yes. The demo needs no account. New accounts are not open yet, and joining the waitlist costs nothing. Each account has a daily limit on generated scenarios and message checks.',
  } as Readonly<Record<string, string>>,
}

/**
 * What each failure of the form says: what failed and what to do next. Every message is
 * true whatever the server did. A refusal speaks only of this request, never of the
 * address: an earlier request may have listed it, and no answer may say whether one did.
 * Any other failure (the network, a timeout, a 5xx) may come after the join was stored,
 * so it says the outcome is unknown and that sending again is safe: the list keeps one
 * entry per address, and a repeat changes nothing the entry records (review round four).
 */
export const waitlistErrors = {
  unknown:
    'PhishAI could not confirm whether your request was received. Sending it again is safe: the waitlist keeps one entry per address.',
  invalid: 'PhishAI could not accept that address. Check it and try again.',
  full: 'The waitlist is full right now, so PhishAI could not take this request.',
  signupOpen: 'Accounts are open now, so there is no waitlist.',
  createAccount: 'Create an account',
  networkLimit: 'Too many sign ups came from your network today, so PhishAI could not take this request.',
  everyoneLimit: 'The waitlist has taken all it can for today, so PhishAI could not take this request.',
}

/**
 * While a switch of signup_mode is being deployed, the user pool and the API can answer
 * differently for a few minutes (src/site/signupMode.ts). Both pages say so instead of
 * sending the visitor back and forth, and offer a reload, which loads the new build.
 */
export const signupSwitching = {
  message: 'Accounts are being switched over right now. Try again in a few minutes.',
  reload: 'Reload the page',
}
