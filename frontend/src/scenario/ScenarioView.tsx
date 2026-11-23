import { GlobeSimpleIcon, LinkSimpleIcon, PhoneIncomingIcon } from '@phosphor-icons/react'
import type { EmailContent, Scenario, VoiceContent, WebContent } from '../api/types.ts'
import { Highlighted } from './Highlighted.tsx'
import { AUDIO_FAILED_MESSAGE } from './labels.ts'
import { safeMediaUrl } from './media.ts'

type Props = {
  scenario: Scenario
  /** Evidence strings to highlight, in red flag order. Empty until the answer is known. */
  evidence: readonly string[]
  /** Audio fetched separately for a generated call, which has no audioUrl of its own. */
  audioUrl?: string | undefined
  /** Called when the player cannot load the recording, for example because its link expired. */
  onAudioError?: (() => void) | undefined
  /** The recording failed to load: a plain message replaces the player, the transcript stays. */
  audioFailed?: boolean | undefined
}

const frame = 'overflow-hidden rounded-2xl border border-line bg-surface'

function initials(name: string): string {
  const letters = name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((word) => word.charAt(0).toUpperCase())
  return letters.join('')
}

function EmailView({ content, evidence }: { content: EmailContent; evidence: readonly string[] }) {
  return (
    <article aria-label={`Email: ${content.subject}`} className={frame} data-ui>
      <header className="flex flex-col gap-4 bg-surface-2 px-4 py-4 sm:px-6">
        <h3 className="title-1 break-words">
          <Highlighted text={content.subject} evidence={evidence} />
        </h3>
        <div className="flex min-w-0 items-center gap-3">
          <span
            aria-hidden
            className="grid size-10 shrink-0 place-items-center rounded-full bg-surface-3 title-4 text-ink"
          >
            {initials(content.fromName)}
          </span>
          <p className="flex min-w-0 flex-col">
            <span className="title-4 break-words">
              <Highlighted text={content.fromName} evidence={evidence} />
            </span>
            <span data-address className="caption-2 wrap-anywhere text-ink-muted">
              <Highlighted text={content.fromAddress} evidence={evidence} />
            </span>
          </p>
        </div>
      </header>
      <div className="flex flex-col gap-6 px-4 py-6 sm:px-6">
        <p className="body-3 whitespace-pre-line break-words">
          <Highlighted text={content.body} evidence={evidence} />
        </p>
        {content.linkText !== undefined || content.linkUrl !== undefined ? (
          <div className="flex flex-col items-start gap-3">
            {content.linkText !== undefined && (
              <span className="inline-flex rounded-lg bg-surface-3 px-3 py-2 body-4">
                <Highlighted text={content.linkText} evidence={evidence} />
              </span>
            )}
            {content.linkUrl !== undefined && (
              <p className="flex max-w-full items-start gap-2 caption-2 text-ink-muted">
                <LinkSimpleIcon aria-hidden size={16} className="mt-0.5 shrink-0" />
                <span className="flex min-w-0 flex-col">
                  <span>Link goes to</span>
                  <span data-address className="wrap-anywhere text-ink">
                    <Highlighted text={content.linkUrl} evidence={evidence} />
                  </span>
                </span>
              </p>
            )}
          </div>
        ) : null}
      </div>
    </article>
  )
}

function VoiceView({
  content,
  evidence,
  audioUrl,
  onAudioError,
  audioFailed,
}: {
  content: VoiceContent
  evidence: readonly string[]
  audioUrl: string | undefined
  onAudioError: (() => void) | undefined
  audioFailed: boolean
}) {
  const source = audioUrl ?? content.audioUrl
  const audio = safeMediaUrl(source)
  return (
    <article aria-label={`Incoming call from ${content.callerId}`} className={frame} data-ui>
      <header className="flex items-center gap-4 bg-surface-2 px-4 py-6 sm:px-6">
        <span aria-hidden className="grid size-12 shrink-0 place-items-center rounded-full bg-surface-3 text-accent-ink">
          <PhoneIncomingIcon size={24} weight="bold" />
        </span>
        <div className="flex min-w-0 flex-col">
          <p className="caption-1 text-ink-muted">Incoming call</p>
          <h3 className="title-1 break-words">
            <Highlighted text={content.callerId} evidence={evidence} />
          </h3>
          <p className="caption-2 break-words text-ink-muted">
            Says they are{' '}
            <span className="text-ink">
              <Highlighted text={content.claimedIdentity} evidence={evidence} />
            </span>
          </p>
        </div>
      </header>
      <div className="flex flex-col gap-6 px-4 py-6 sm:px-6">
        {audio && audioFailed ? (
          <p role="status" className="caption-2 text-ink-muted">
            {AUDIO_FAILED_MESSAGE}
          </p>
        ) : audio ? (
          // The full transcript is shown right below the player, so it serves as the captions.
          // eslint-disable-next-line jsx-a11y/media-has-caption
          <audio
            controls
            preload="none"
            src={audio}
            onError={onAudioError}
            className="w-full"
            aria-label="Recording of the call"
          >
            Your browser cannot play this recording. The transcript below has every word.
          </audio>
        ) : source ? (
          <p className="caption-2 text-ink-muted">Audio is not available for this call.</p>
        ) : null}
        <figure className="flex flex-col gap-2">
          <figcaption className="title-4 text-ink-muted">Transcript</figcaption>
          <blockquote className="body-3 whitespace-pre-line break-words">
            <Highlighted text={content.transcript} evidence={evidence} />
          </blockquote>
        </figure>
      </div>
    </article>
  )
}

function WebView({ content, evidence }: { content: WebContent; evidence: readonly string[] }) {
  return (
    <article aria-label={`Website: ${content.pageTitle}`} className={frame} data-ui>
      <div className="flex items-center gap-3 bg-surface-2 px-3 py-3">
        <p className="flex min-w-0 flex-1 items-center gap-2 rounded-full bg-surface-3 px-3 py-2 caption-2">
          <GlobeSimpleIcon aria-hidden size={16} className="shrink-0 text-ink-muted" />
          <span className="sr-only">Address: </span>
          <span data-address className="min-w-0 wrap-anywhere">
            <Highlighted text={content.url} evidence={evidence} />
          </span>
        </p>
      </div>
      <div className="flex flex-col items-center px-4 py-8 sm:px-6">
        <div className="flex w-full max-w-sm flex-col gap-6">
          <div className="flex flex-col items-center gap-3 text-center">
            <span aria-hidden className="grid size-12 place-items-center rounded-xl bg-surface-3 title-3">
              {initials(content.brandName)}
            </span>
            <p className="title-4 text-ink-muted">
              <Highlighted text={content.brandName} evidence={evidence} />
            </p>
            <h3 className="heading-6">
              <Highlighted text={content.pageTitle} evidence={evidence} />
            </h3>
            {content.notice !== undefined && (
              <p className="caption-2 text-ink-muted">
                <Highlighted text={content.notice} evidence={evidence} />
              </p>
            )}
          </div>
          {/* A picture of a form: plain elements only, so nothing can be typed or submitted. */}
          <div className="flex flex-col gap-4">
            {content.formFields.map((field, index) => (
              <div key={`${field}-${index}`} className="flex flex-col gap-2">
                <span className="title-4">
                  <Highlighted text={field} evidence={evidence} />
                </span>
                <span aria-hidden className="h-10 rounded-lg border border-line bg-canvas" />
              </div>
            ))}
            <span className="mt-2 rounded-lg bg-surface-3 px-3 py-2 text-center button-md">
              <Highlighted text={content.submitLabel} evidence={evidence} />
            </span>
          </div>
        </div>
      </div>
    </article>
  )
}

/** Picks the view by the contract's discriminator, `type`. */
export function ScenarioView({ scenario, evidence, audioUrl, onAudioError, audioFailed = false }: Props) {
  switch (scenario.type) {
    case 'email':
      return <EmailView content={scenario.content} evidence={evidence} />
    case 'voice':
      return (
        <VoiceView
          content={scenario.content}
          evidence={evidence}
          audioUrl={audioUrl}
          onAudioError={onAudioError}
          audioFailed={audioFailed}
        />
      )
    case 'web':
      return <WebView content={scenario.content} evidence={evidence} />
    default:
      return unknownScenario(scenario)
  }
}

/** Unreachable for contract shaped data; fails loudly rather than guessing a view. */
function unknownScenario(scenario: never): never {
  throw new Error(`Unknown scenario type: ${String((scenario as { type?: unknown }).type)}`)
}
