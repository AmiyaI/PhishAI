import type { RedFlag, Scenario } from '../api/types.ts'
import { splitByEvidence } from './highlight.ts'

/** Every text of a message, in the order its frame shows them (ScenarioView.tsx). readingOrder.test.tsx reads that order off the screen. */
function shownTexts(scenario: Scenario): readonly string[] {
  switch (scenario.type) {
    case 'email': {
      const { subject, fromName, fromAddress, body, linkText = '', linkUrl = '' } = scenario.content
      return [subject, fromName, fromAddress, body, linkText, linkUrl]
    }
    case 'voice': {
      const { callerId, claimedIdentity, transcript } = scenario.content
      return [callerId, claimedIdentity, transcript]
    }
    case 'web': {
      const { pageTitle, url, brandName, notice = '', formFields, submitLabel } = scenario.content
      return [pageTitle, url, brandName, notice, ...formFields, submitLabel]
    }
  }
}

/** The flags as a reader meets their marks, so that the numbers run 1, 2, 3 down the message. One that is marked nowhere comes last. */
export function flagsInReadingOrder<Flag extends RedFlag>(texts: readonly string[], flags: readonly Flag[]): Flag[] {
  const evidence = flags.map((flag) => flag.evidence)
  const met = new Set(texts.flatMap((text) => splitByEvidence(text, evidence)).flatMap((segment) => (segment.flag === null ? [] : [segment.flag])))
  flags.forEach((_, index) => met.add(index))
  return [...met].flatMap((index) => flags[index] ?? [])
}

export const flagsOf = <Flag extends RedFlag>(scenario: Scenario, flags: readonly Flag[]): Flag[] => flagsInReadingOrder(shownTexts(scenario), flags)

type Graded = { redFlags: RedFlag[] }

const ordered = new WeakMap<Graded, Graded>()

/** The answer's result with its flags in reading order. The same result gives the same object, so an effect that waits for a new one runs once. */
export function resultInReadingOrder<Result extends Graded>(scenario: Scenario, result: Result): Result {
  const known = ordered.get(result)
  if (known) return known as Result
  const next = { ...result, redFlags: flagsOf(scenario, result.redFlags) }
  ordered.set(result, next)
  return next
}
