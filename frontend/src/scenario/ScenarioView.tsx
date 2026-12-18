import { DotsNineIcon, LinkSimpleIcon, MicrophoneSlashIcon, PhoneIcon, SpeakerHighIcon } from '@phosphor-icons/react'
import { createContext, use, useState, type ReactNode, type Ref } from 'react'
import type { EmailContent, Organization, Scenario, VoiceContent, WebContent } from '../api/types.ts'
import { BrandBadge, BrandBand, SenderAvatar } from './brand/Brand.tsx'
import { styleClass } from '../site/styleClass.ts'
import { brandPalette, simStyle } from './brand/palette.ts'
import { BrowserAddressBar, BrowserTabStrip, Frame, MailToolbar, ScrollBody } from './frames.tsx'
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
  /** The recording's player, for a caller that moves focus to it. */
  audioRef?: Ref<HTMLDivElement> | undefined
  /** The recording failed to load: a plain message replaces the player, the transcript stays. */
  audioFailed?: boolean | undefined
  /**
   * Fit the frame to the room left on screen, so the answer buttons below it stay in view
   * (the demo). Elsewhere (the hero's example, the signed in Train page) the frame is as
   * tall as its message.
   */
  fit?: boolean | undefined
}

/*
 * Each view has two layers. PhishAI's chrome (the card, the mail app header with the
 * subject and sender, the "Link goes to" line, the browser bar, the call screen) follows
 * docs/design-rules.md and the theme. Inside it, the .sim surface is the message as the
 * company would send it: its logo band, its button, its sign in card, the same in both
 * themes, light or (for a few sign in pages) dark (brand/Brand.tsx, brand/presentation.ts,
 * styles/index.css). The mail app's sender picture is a neutral initial for every email,
 * as for any sender a mail app has not verified; only the message carries the logo. Both layers are built only from the
 * structured fields the API returns, all rendered as text; nothing can be clicked, typed
 * or submitted, and red flag marks work the same on either layer. Phishing and
 * legitimate scenarios about one company use the same layout and colours, so only their
 * content tells them apart.
 */
/** Small print under the company's email or page: template text, the same for every scenario. */
const SMALL_PRINT = 'Help center · Privacy · Terms'

type EmailProps = { content: EmailContent; organization: Organization; evidence: readonly string[]; fit: boolean }

/** The level of the scenario's own heading: 3 under a section's heading (the demo), 2 on the app's pages, where the page's title is the one h1. */
const HeadingLevel = createContext<2 | 3>(3)

function SubjectHeading({ className, children }: { className: string; children: ReactNode }) {
  const Tag = use(HeadingLevel) === 2 ? 'h2' : 'h3'
  return <Tag className={className}>{children}</Tag>
}

function EmailView({ content, organization, evidence, fit }: EmailProps) {
  return (
    <Frame label={`Email: ${content.subject}`} fit={fit}>
      <MailToolbar />
      <header className="flex flex-col gap-3 bg-surface-2 px-4 py-3 sm:gap-2 sm:px-6 sm:py-2">
        <SubjectHeading className="title-2 break-words">
          <Highlighted text={content.subject} evidence={evidence} />
        </SubjectHeading>
        <div className="flex min-w-0 items-center gap-3">
          <SenderAvatar name={content.fromName} />
          <div className="flex min-w-0 flex-1 flex-col">
            {/* Only what the scenario carries: no recipient and no time, which it does not have. */}
            <p className="flex min-w-0 flex-wrap items-baseline gap-x-2">
              <span className="title-4 break-words">
                <Highlighted text={content.fromName} evidence={evidence} />
              </span>
              <span data-address className="caption-2 wrap-anywhere text-ink-muted">
                <Highlighted text={content.fromAddress} evidence={evidence} />
              </span>
            </p>
          </div>
        </div>
      </header>
      <ScrollBody label="Message">
        <div className={`sim bg-sim-canvas px-2 py-4 sm:px-6 sm:py-6 ${styleClass(simStyle(brandPalette(organization)))}`} data-sim="email" data-page="light">
          <div className="mx-auto flex max-w-xl flex-col gap-4">
            <div className="overflow-hidden rounded-lg bg-sim-paper">
              <BrandBand organization={organization} />
              <div className="flex flex-col items-start gap-6 px-4 pb-8 pt-4 sm:px-8">
                <p className="body-3 max-w-full whitespace-pre-line break-words">
                  <Highlighted text={content.body} evidence={evidence} />
                </p>
                {content.linkText !== undefined && (
                  <span className="sim-button max-w-full rounded-md px-6 py-3 text-center button-md break-words">
                    <Highlighted text={content.linkText} evidence={evidence} />
                  </span>
                )}
              </div>
            </div>
            <p className="px-4 text-center caption-5 text-sim-muted">{SMALL_PRINT}</p>
          </div>
        </div>
      </ScrollBody>
      {content.linkUrl !== undefined && (
        <p className="flex items-start gap-2 bg-surface-2 px-4 py-2 caption-2 text-ink-muted sm:px-6">
          <LinkSimpleIcon aria-hidden size={16} className="mt-0.5 shrink-0" />
          <span className="flex min-w-0 flex-col sm:flex-row sm:gap-2">
            <span className="shrink-0">Link goes to</span>
            <span data-address className="wrap-anywhere text-ink">
              <Highlighted text={content.linkUrl} evidence={evidence} />
            </span>
          </span>
        </p>
      )}
    </Frame>
  )
}

type VoiceProps = {
  content: VoiceContent
  organization: Organization
  evidence: readonly string[]
  audioUrl: string | undefined
  onAudioError: (() => void) | undefined
  audioRef: Ref<HTMLDivElement> | undefined
  audioFailed: boolean
  fit: boolean
}

/** Elapsed time as m:ss. */
function clock(seconds: number): string {
  const whole = Math.max(0, Math.floor(seconds))
  return `${String(Math.floor(whole / 60))}:${String(whole % 60).padStart(2, '0')}`
}

/** A call screen's round control: a picture with its caption, nothing to press. */
function CallControl({ label, children }: { label: string; children: ReactNode }) {
  return (
    <span className="flex flex-col items-center gap-1">
      <span className="grid size-10 place-items-center rounded-full bg-surface-3 text-ink-muted">{children}</span>
      <span className="caption-5 text-ink-muted">{label}</span>
    </span>
  )
}

function VoiceView({ content, organization, evidence, audioUrl, onAudioError, audioRef, audioFailed, fit }: VoiceProps) {
  const source = audioUrl ?? content.audioUrl
  const audio = safeMediaUrl(source)
  /*
   * The scenario carries no call state or duration, so the screen claims none: it says
   * "Phone call", and shows elapsed time only while the recording plays, as the recording's
   * own position, never a made up timer or countdown.
   */
  const [playing, setPlaying] = useState(false)
  const [elapsed, setElapsed] = useState(0)
  return (
    <Frame label={`Phone call from ${content.callerId}`} fit={fit} className="sm:flex-row">
      {/*
       * The phone's call screen, with the company's picture as a caller ID app shows it: a
       * spoofed number gets the same picture, which is the lesson of a call. Beside it, the
       * recording and its transcript.
       */}
      <header className="flex shrink-0 flex-col items-center gap-3 bg-surface-2 px-4 py-4 text-center sm:w-72 sm:justify-center sm:px-6">
        <p className="flex items-center gap-2 caption-1 text-ink-muted">
          <PhoneIcon aria-hidden size={16} weight="bold" className="text-accent-ink" />
          Phone call
          {playing && (
            <span aria-hidden data-call-timer className="tabular-nums">
              {clock(elapsed)}
            </span>
          )}
        </p>
        <BrandBadge organization={organization} kind="caller" label={organization.name} />
        <div className="flex min-w-0 max-w-full flex-col gap-1">
          <SubjectHeading className="heading-5 break-words">
            <Highlighted text={content.callerId} evidence={evidence} />
          </SubjectHeading>
          <p className="caption-2 break-words text-ink-muted">
            Says they are{' '}
            <span className="text-ink">
              <Highlighted text={content.claimedIdentity} evidence={evidence} />
            </span>
          </p>
        </div>
        <div aria-hidden className="flex items-start gap-6" data-frame="call-controls">
          <CallControl label="Mute">
            <MicrophoneSlashIcon size={18} />
          </CallControl>
          <CallControl label="Keypad">
            <DotsNineIcon size={18} weight="bold" />
          </CallControl>
          <CallControl label="Speaker">
            <SpeakerHighIcon size={18} />
          </CallControl>
        </div>
      </header>
      <ScrollBody label="Recording and transcript" className="flex flex-col gap-4 px-4 py-4 sm:px-6">
        {audio && audioFailed ? (
          <p role="status" className="caption-2 text-ink-muted">
            {AUDIO_FAILED_MESSAGE}
          </p>
        ) : audio ? (
          <div ref={audioRef} tabIndex={-1} role="group" aria-label="Call recording" className="w-full shrink-0 focus:outline-none">
            {/* The full transcript is shown right below the player, so it serves as the captions. */}
            {/* eslint-disable-next-line jsx-a11y/media-has-caption */}
            <audio
              controls
              preload="none"
              src={audio}
              onError={onAudioError}
              onPlaying={() => {
                setPlaying(true)
              }}
              onPause={() => {
                setPlaying(false)
              }}
              onEnded={() => {
                setPlaying(false)
              }}
              onTimeUpdate={(event) => {
                setElapsed(event.currentTarget.currentTime)
              }}
              className="w-full"
              aria-label="Recording of the call"
            >
              Your browser cannot play this recording. The transcript below has every word.
            </audio>
          </div>
        ) : source ? (
          <p className="caption-2 text-ink-muted">Audio is not available for this call.</p>
        ) : null}
        <figure className="flex flex-col gap-2">
          <figcaption className="title-4 text-ink-muted">Transcript</figcaption>
          <blockquote className="body-3 whitespace-pre-line break-words">
            <Highlighted text={content.transcript} evidence={evidence} />
          </blockquote>
        </figure>
      </ScrollBody>
    </Frame>
  )
}

type WebProps = { content: WebContent; organization: Organization; evidence: readonly string[]; fit: boolean }

function WebView({ content, organization, evidence, fit }: WebProps) {
  const palette = brandPalette(organization)
  return (
    <Frame label={`Website: ${content.pageTitle}`} fit={fit}>
      {/* The browser window: tab strip with the site's icon and its page title, as a real tab shows it, then the address bar. */}
      <BrowserTabStrip
        tab={
          <>
            <BrandBadge organization={organization} kind="tab" />
            <span className="sr-only">Tab: </span>
            <span className="min-w-0 truncate">
              <Highlighted text={content.pageTitle} evidence={evidence} />
            </span>
          </>
        }
      />
      <BrowserAddressBar
        url={content.url}
        address={
          <span data-address className="min-w-0 wrap-anywhere">
            <Highlighted text={content.url} evidence={evidence} />
          </span>
        }
      />
      <ScrollBody label="Web page">
      <div className={`sim bg-sim-canvas ${styleClass(simStyle(palette))}`} data-sim="web" data-page={palette.page}>
        <BrandBand organization={organization} surface={palette.page} />
        <div className="flex flex-col items-center gap-6 px-4 py-8 sm:py-12">
          <div className="flex w-full max-w-sm flex-col gap-6 rounded-xl border border-sim-line bg-sim-paper p-6 sm:p-8">
            <div className="flex flex-col gap-2">
              {/* The company name the page itself shows, which a red flag may quote. */}
              <p className="title-4 break-words text-sim-muted" data-brand-name>
                <Highlighted text={content.brandName} evidence={evidence} />
              </p>
              <SubjectHeading className="heading-6 break-words">
                <Highlighted text={content.pageTitle} evidence={evidence} />
              </SubjectHeading>
              {content.notice !== undefined && (
                <p className="body-6 break-words text-sim-muted">
                  <Highlighted text={content.notice} evidence={evidence} />
                </p>
              )}
            </div>
            {/* A picture of a form: plain elements only, so nothing can be typed or submitted. */}
            <div className="flex flex-col gap-4">
              {content.formFields.map((field, index) => (
                <div key={`${field}-${String(index)}`} className="flex flex-col gap-2">
                  <span className="title-4 break-words">
                    <Highlighted text={field} evidence={evidence} />
                  </span>
                  <span aria-hidden className="h-10 rounded-md border border-sim-line bg-sim-paper" />
                </div>
              ))}
              <span className="sim-button mt-2 rounded-md px-3 py-2 text-center button-md break-words">
                <Highlighted text={content.submitLabel} evidence={evidence} />
              </span>
            </div>
          </div>
          <p className="text-center caption-5 text-sim-muted">{SMALL_PRINT}</p>
        </div>
      </div>
      </ScrollBody>
    </Frame>
  )
}

/** Picks the view by the contract's discriminator, `type`. */
export function ScenarioView({ headingLevel = 3, ...props }: Props & { headingLevel?: 2 | 3 }) {
  return (
    <HeadingLevel value={headingLevel}>
      <ScenarioBody {...props} />
    </HeadingLevel>
  )
}

function ScenarioBody({ scenario, evidence, audioUrl, onAudioError, audioRef, audioFailed = false, fit = false }: Props) {
  switch (scenario.type) {
    case 'email':
      return <EmailView content={scenario.content} organization={scenario.organization} evidence={evidence} fit={fit} />
    case 'voice':
      return (
        <VoiceView
          content={scenario.content}
          organization={scenario.organization}
          evidence={evidence}
          audioUrl={audioUrl}
          onAudioError={onAudioError}
          audioRef={audioRef}
          audioFailed={audioFailed}
          fit={fit}
        />
      )
    case 'web':
      return <WebView content={scenario.content} organization={scenario.organization} evidence={evidence} fit={fit} />
    default:
      return unknownScenario(scenario)
  }
}

/** Unreachable for contract shaped data; fails loudly rather than guessing a view. */
function unknownScenario(scenario: never): never {
  throw new Error(`Unknown scenario type: ${String((scenario as { type?: unknown }).type)}`)
}
