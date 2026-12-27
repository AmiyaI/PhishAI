import type { Result } from './check.ts'
import type { Trick } from './trick.ts'

type Shown = Result['shown']
type Part = keyof Shown

/** Larger for a short address, so that it fills the glass, and never so large that a long one fills the screen. */
function sizeOf({ before, domain, after }: Shown): string {
  const { length } = before + domain + after
  return length <= 30 ? 'heading-5 sm:heading-2' : length <= 52 ? 'heading-6 sm:heading-4' : length <= 90 ? 'title-1 sm:heading-5' : 'title-2 sm:title-1'
}

/** The text with the borrowed name underlined and the characters that only pass for letters cut out. */
function WithTrick({ text, trick }: { text: string; trick: Trick | null }) {
  if (!trick) return text
  const { start, end, letters } = trick
  return (
    <>
      {text.slice(0, start)}
      <span className="scan-borrowed">
        {Array.from({ length: end - start }, (_, index) => start + index).map((at) =>
          letters.includes(at) ? (
            <span key={at} className="scan-letter">
              {text.charAt(at)}
            </span>
          ) : (
            text.charAt(at)
          ),
        )}
      </span>
      {text.slice(end)}
    </>
  )
}

/**
 * The address taken apart: what stands in front, the registered name that counts, what comes
 * after. It is text: nothing here can open it. The light that crosses it is decoration
 * (styles/public.css); everything is on screen and readable from the first frame.
 * `nobodys`: the domain is a mailbox service's, so it does not take the colour of the verdict.
 */
export function Readout({ shown, trick, nobodys }: { shown: Shown; trick: Trick | null; nobodys: boolean }) {
  const part = (name: Part) => <WithTrick text={shown[name]} trick={trick?.part === name ? trick : null} />
  return (
    <>
      <p className={`wrap-anywhere py-2 ${sizeOf(shown)}`} translate="no">
        <span className="scan-part text-ink-muted" data-part="before">
          {part('before')}
        </span>
        <mark className={`scan-part scan-domain ${nobodys ? 'scan-nobodys' : ''}`} data-part="domain">
          {part('domain')}
        </mark>
        <span className="scan-part text-ink-muted" data-part="after">
          {part('after')}
        </span>
      </p>
      <span aria-hidden className="scan-sweep" />
    </>
  )
}
