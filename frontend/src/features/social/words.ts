// What the privacy page and the terms say where the environment offers Google or Apple. Without
// them neither page mentions either (features/legal/content.ts), so switching a provider on or
// off changes the words in the same build.
import { PROVIDER_LABELS, type SocialProvider } from '../../auth/redirect.ts'
import type { LegalDocument } from '../legal/content.ts'

/** "Google", or "Google or Apple". */
export function named(providers: readonly SocialProvider[], word: 'or' | 'and' = 'or'): string {
  return providers.map((provider) => PROVIDER_LABELS[provider]).join(` ${word} `)
}

/** What the provider is asked for is infra/cognito.tf's scopes and attribute mapping (scripts/social-sign-in.test.ts holds them together). */
export function socialPrivacy(providers: readonly SocialProvider[]): LegalDocument['sections'][number] {
  const who = named(providers)
  return {
    heading: `Continue with ${who}`,
    paragraphs: [
      `You can sign in with ${who} instead of a password. You then sign in on ${who}’s own page, and ${who} sends PhishAI three things: your email address, whether ${who} has checked that it is yours, and an identifier, a code that stands for your ${who} account. PhishAI does not ask for your name, your picture or your contacts, and never sees your ${who} password.`,
      `Amazon Cognito keeps those three things with your account. They are used to sign you in and nothing else. If you already have a PhishAI account with the same address and ${who} runs that mailbox, the two are connected, so your progress stays in one place.`,
      ...(providers.includes('apple') ? ['Apple can give a private address in place of your own. PhishAI then only knows the private one.'] : []),
      `${who} knows that you used it to sign in to PhishAI. PhishAI does not tell ${who} what you do here.`,
      `While you are on ${who}’s page your browser keeps a one-time code that proves the sign-in was yours, until you are back, and this tab’s session storage keeps the page to return to, until you close the tab.`,
    ],
  }
}

export function socialTerms(providers: readonly SocialProvider[]): string {
  const who = named(providers)
  return `If you sign in with ${who}, keep your ${who} account safe too: whoever can use it can open your PhishAI account.`
}
