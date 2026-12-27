// What a guide is made of. Text is data, so the page, the structured data and the tests read the same words.
import type { RedFlag, Scenario } from '../../api/types.ts'
import type { GuideSlug } from './list.ts'
import type { SourceId } from './sources.ts'

/** Plain text, or text with links inside it. */
export type Text = string | readonly (string | { text: string; to: string })[]

/** A sentence that states a fact carries the source a reader can open, shown right after it. */
export type Fact = { text: Text; source?: SourceId | readonly SourceId[] }

/**
 * An address taken apart: only `domain` counts. `verdict` says whose it is and `why` how that shows.
 * `mailbox`: the domain is a mailbox service's, so it is nobody's in particular, as in the checker.
 */
export type AddressParts = { before: string; domain: string; after: string; is: 'real' | 'fake' | 'mailbox'; verdict: string; why?: string }

export type Block =
  | ({ kind: 'text' } & Fact)
  | { kind: 'list'; items: readonly Fact[] }
  | { kind: 'steps'; items: readonly (Fact & { title: string })[] }
  | { kind: 'addresses'; caption: string; items: readonly AddressParts[] }
  | { kind: 'compare'; caption: string; columns: readonly [string, string]; rows: readonly (readonly [string, string])[] }
  /** A message from the free demo (scenarios.ts), with its red flags marked and its own explanation. */
  | { kind: 'scenario'; id: PoolId; caption: string }
  /** A message written for this guide, labelled as made up. */
  | { kind: 'made-up'; message: MadeUpMessage; caption: string; explanation: string; verdict: 'phishing' | 'unclear' }
  | { kind: 'checker' }

export type PoolId =
  | 'demo-email-01'
  | 'demo-email-02'
  | 'demo-email-03'
  | 'demo-email-04'
  | 'demo-voice-02'
  | 'demo-voice-03'
  | 'demo-voice-04'
  | 'demo-web-01'
  | 'demo-web-02'
  | 'demo-web-03'
  | 'demo-web-04'
  | 'demo-web-05'

/** A flag with a name of its own, for signs the training's categories have no word for. */
export type NamedFlag = RedFlag & { label?: string }

export type MadeUpMessage =
  | { type: 'text'; from: string; body: string; flags: readonly NamedFlag[] }
  | { type: 'scenario'; scenario: Scenario; flags: readonly NamedFlag[] }

export type Section = { id: string; heading: string; blocks: readonly Block[] }

export type Guide = {
  slug: GuideSlug
  lead: string
  /** The whole answer in a few lines, for a reader in a hurry. */
  short: readonly Text[]
  /** The sections each line of `short` leads to, where the reader has to find their own case fast. */
  shortLeadsTo?: readonly (readonly string[])[]
  sections: readonly Section[]
  questions: readonly { question: string; answer: string }[]
  next: readonly GuideSlug[]
}

export function sourceIds(source: Fact['source']): readonly SourceId[] {
  return source === undefined ? [] : typeof source === 'string' ? [source] : source
}
