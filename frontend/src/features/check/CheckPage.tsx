import { ArrowCounterClockwiseIcon, ClipboardTextIcon, LockSimpleIcon, MagnifyingGlassIcon, WarningCircleIcon } from '@phosphor-icons/react'
import { useEffect, useId, useLayoutEffect, useRef, useState, type KeyboardEvent, type SubmitEvent } from 'react'
import { Link } from 'react-router'
import { claimFocus, handOffFocus, placeFocus, type FocusClaim } from '../../components/focusHandoff.ts'
import { Message } from '../../components/Message.tsx'
import { useBrowserReady } from '../../site/clientState.ts'
import { useSectionMotion } from '../../motion/useSectionMotion.ts'
import { useSiteUrl } from '../../site/siteUrl.ts'
import { checkerApplication, jsonLdText } from '../../site/seo/structuredData.ts'
import '../../styles/public.css'
import { Breadcrumbs } from '../reading/Breadcrumbs.tsx'
import { PracticeCard } from '../reading/PracticeCard.tsx'
import { QuestionList } from '../reading/QuestionList.tsx'
import { PointList, SplitSection } from '../reading/SplitSection.tsx'
import type { Checked } from './check.ts'
import { CheckResult } from './CheckResult.tsx'
import { Anatomy } from './Anatomy.tsx'
import { anatomy, SAMPLES, checkFaq, checkPage, howItWorks } from './content.ts'

/** The rules and the list of endings, a chunk of their own (about 50 KB), fetched once the page is on screen. */
const loadChecker = () => import('./check.ts')

/** One letter from every part of the site's font (Latin with accents, Vietnamese, Cyrillic, old Cyrillic). */
const LETTERS = 'a\u017e\u1ea1\u0430\u0461'
/**
 * The browser fetches a part of the font when a letter of it is first shown, so pasting such a
 * letter would ask the site for a file and tell it what kind of letter that was. Every visitor's
 * browser fetches them all, before anything is pasted.
 */
const loadLetters = () => (document.fonts as FontFaceSet | undefined)?.load('1em "Geist Variable"', LETTERS)

/** One answer on screen. `claim` is the press that asked for it, or null when the paste itself did. */
type Shown = { checked: Checked; claim: FocusClaim | null; id: number }

/**
 * Paste, check, read. The text lives in this component's state and nowhere else: no address
 * bar, no storage, no request (e2e/check.spec.ts watches the network and the storage).
 */
function Checker() {
  const [text, setText] = useState('')
  const [shown, setShown] = useState<Shown | null>(null)
  const [status, setStatus] = useState<'ready' | 'loading' | 'failed'>('ready')
  const [pasting, setPasting] = useState<'refused' | 'empty' | null>(null)
  const ready = useBrowserReady()
  const canPaste = ready && typeof (navigator.clipboard as Clipboard | undefined)?.readText === 'function'
  const fieldRef = useRef<HTMLTextAreaElement>(null)
  const headingRef = useRef<HTMLHeadingElement>(null)
  const checks = useRef(0)
  const id = useId()

  // Fetched before it is asked for, so that a check needs no connection. A failure is told when somebody asks.
  useEffect(() => {
    loadChecker().then(loadLetters).catch(() => undefined)
  }, [])

  useEffect(() => {
    if (shown?.claim) handOffFocus(headingRef.current, shown.claim)
    // The verdict and the address under it belong on the screen, also after a paste on a phone, where the box fills it.
    const answer = headingRef.current?.closest('[data-outcome]')
    const readout = answer?.querySelector('mark')
    if (answer && readout && readout.getBoundingClientRect().bottom > window.innerHeight) answer.scrollIntoView({ block: 'nearest' })
  }, [shown])

  const answered = shown?.checked.kind === 'result'
  // With an answer on screen the box draws in to the lines it needs and shows the start of the text, so that the answer is on the first screen too.
  useLayoutEffect(() => {
    const field = fieldRef.current
    if (!field) return
    field.rows = answered ? 1 : 2
    if (!answered) return
    if (field.scrollHeight > field.clientHeight + 1) field.rows = 2
    field.scrollTop = 0
  }, [answered, shown])

  const run = (value: string, claim: FocusClaim | null) => {
    checks.current += 1
    const id = checks.current
    setShown(null)
    setPasting(null)
    setStatus('loading')
    loadChecker().then(
      ({ check }) => {
        if (id !== checks.current) return
        setStatus('ready')
        setShown({ checked: check(value), claim, id })
      },
      () => {
        if (id === checks.current) setStatus('failed')
      },
    )
  }
  const submit = (event: SubmitEvent) => {
    event.preventDefault()
    run(text, claimFocus())
  }
  const sendOnEnter = (event: KeyboardEvent) => {
    if (event.key !== 'Enter' || event.shiftKey || event.nativeEvent.isComposing) return
    event.preventDefault()
    run(text, claimFocus())
  }
  const startOver = () => {
    checks.current += 1
    setText('')
    setShown(null)
    setPasting(null)
    setStatus('ready')
    if (fieldRef.current) placeFocus(fieldRef.current)
  }

  // Read only when the button is pressed, and only for this page (the browser may ask first).
  const pasteFromClipboard = () => {
    const claim = claimFocus()
    const refuse = (why: 'refused' | 'empty') => {
      setPasting(why)
      if (fieldRef.current) placeFocus(fieldRef.current)
    }
    navigator.clipboard.readText().then(
      (copied) => {
        const pasted = copied.trim()
        if (!pasted) {
          refuse('empty')
          return
        }
        setText(pasted)
        run(pasted, claim)
      },
      () => {
        refuse('refused')
      },
    )
  }

  const checked = shown?.checked
  const result = checked?.kind === 'result' ? checked.result : null
  const problem = pasting ? (pasting === 'empty' ? checkPage.pasteEmpty : checkPage.pasteRefused) : checked?.kind === 'empty' ? checkPage.emptyError : checked?.kind === 'unreadable' ? `${checked.title}. ${checked.detail}` : null
  const errorId = `${id}-error`
  const hintId = `${id}-hint`

  return (
    <div className="scan-body mx-auto flex flex-col gap-6">
      <div className="scan-rig">
        {/* Light goes in white on one side of the glass and comes out as its colours on the other: what the checker does to an address. */}
        <span aria-hidden className="scan-beam">
          <span className="scan-packet" />
        </span>
        <span aria-hidden className="scan-fan" />
        <div className="scan-panel auth-card p-4 sm:p-8">
          <span aria-hidden className="scan-rim" />
          {!ready && (
            <div className="absolute inset-0 grid place-items-center p-6 text-center">
              <p className="auth-pending body-3 text-ink-muted">{checkPage.loading}</p>
              <p className="auth-noscript body-3 text-ink-muted">{checkPage.noScript}</p>
            </div>
          )}
          <form noValidate onSubmit={submit} className={`flex flex-col gap-4 ${answered ? 'md:flex-row md:items-end md:justify-between md:gap-8' : ''}`}>
            <div className="flex min-w-0 grow flex-col gap-3">
            <label htmlFor={id} className={answered ? 'title-4 text-ink-muted' : 'title-2 sm:title-1'}>
              {checkPage.field}
            </label>
            <div className="scan-well flex flex-col items-end gap-2 rounded-lg p-3 sm:rounded-2xl sm:px-6 sm:py-4">
            <textarea
              ref={fieldRef}
              id={id}
              rows={2}
              value={text}
              placeholder={checkPage.example}
              autoComplete="off"
              autoCapitalize="none"
              autoCorrect="off"
              spellCheck={false}
              translate="no"
              className={`scan-field wrap-anywhere title-1 ${answered ? '' : 'sm:heading-5'}`}
              aria-invalid={problem ? true : undefined}
              aria-describedby={problem ? `${hintId} ${errorId}` : hintId}
              onKeyDown={sendOnEnter}
              onChange={(event) => {
                // An answer about another address must not stay under a new one.
                checks.current += 1
                setText(event.target.value)
                setShown(null)
                setPasting(null)
                setStatus('ready')
              }}
              onPaste={(event) => {
                const field = event.currentTarget
                // Into an empty box, a paste is the whole question: answer it without another press.
                if (field.value.trim() !== '' && field.selectionEnd - field.selectionStart < field.value.length) return
                event.preventDefault()
                const pasted = event.clipboardData.getData('text/plain').trim()
                setText(pasted)
                run(pasted, null)
              }}
            />
            {canPaste && text === '' && (
              <button type="button" className="btn btn-secondary shrink-0 sm:hidden" onClick={pasteFromClipboard}>
                <ClipboardTextIcon aria-hidden size={18} weight="bold" />
                {checkPage.paste}
              </button>
            )}
            </div>
            {problem && (
              <p id={errorId} role="alert" className="flex items-start gap-2 body-5 text-danger">
                <WarningCircleIcon aria-hidden size={20} weight="fill" className="shrink-0" />
                {problem}
              </p>
            )}
            </div>
            <div className={`flex flex-col gap-4 ${answered ? '' : 'line-above pt-4 sm:pt-6 md:flex-row md:items-center md:justify-between md:gap-8'}`}>
              <p id={hintId} className={answered ? 'sr-only' : 'body-6 max-w-lg text-ink-muted'}>
                {checkPage.hint}
              </p>
              <div className="flex shrink-0 flex-col gap-2 sm:flex-row-reverse">
                {/* The answer is about this very text, so there is nothing left to check until it changes. Enter still asks again. */}
                {!answered && (
                  <button type="submit" className="btn btn-primary btn-lg btn-glow" aria-busy={status === 'loading'}>
                    <MagnifyingGlassIcon aria-hidden size={18} weight="bold" />
                    {checkPage.submit}
                  </button>
                )}
                {text !== '' && (
                  <button type="button" className={`btn btn-lg ${answered ? 'btn-secondary' : 'btn-ghost'}`} onClick={startOver}>
                    <ArrowCounterClockwiseIcon aria-hidden size={18} weight="bold" />
                    {checkPage.clear}
                  </button>
                )}
              </div>
            </div>
          </form>
        </div>
      </div>
      <p className={answered ? 'sr-only' : 'flex items-start justify-center gap-2 body-6 text-ink'}>
        <LockSimpleIcon aria-hidden size={18} weight="fill" className="shrink-0 text-ink-muted" />
        {checkPage.privacy}
      </p>

      {status === 'failed' && (
        <Message tone="error">
          <p>{checkPage.failed}</p>
          <button
            type="button"
            className="text-link mt-1 py-2"
            onClick={() => {
              run(text, claimFocus())
            }}
          >
            {checkPage.retry}
          </button>
        </Message>
      )}

      {/* An answer nobody pressed for is announced here; one that was pressed for takes the focus instead. */}
      <p role="status" className="sr-only">
        {result && shown?.claim === null ? `${result.heading}. ${result.summary} ${result.advice}` : ''}
      </p>
      {result && <CheckResult key={shown?.id} result={result} headingRef={headingRef} />}

      {!result && (
        <div className="flex flex-col gap-3 pt-6">
          <h2 className="scan-samples title-4 text-ink-muted">{checkPage.samplesTitle}</h2>
          <ul className="grid sm:grid-cols-2 sm:gap-x-8 lg:grid-cols-4">
            {SAMPLES.map((sample) => (
              <li key={sample.label} className="flex line-above">
                <button
                  type="button"
                  className="group flex w-full cursor-pointer flex-col gap-1 rounded-lg py-4 text-start"
                  onClick={() => {
                    setText(sample.value)
                    run(sample.value, claimFocus())
                  }}
                >
                  <span className="title-3 transition-colors duration-300 ease-base group-hover:text-accent-ink">{sample.label}</span>
                  <span className="caption-2 wrap-anywhere text-ink-muted" translate="no">
                    {sample.value}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  )
}

/** What each point of "What it looks at" is about, in an address of its own (the order of howItWorks.items). */
const SPECIMENS = [
  <>
    https://www.<span className="rounded-md bg-ink px-1 text-canvas">chase.com</span>/login
  </>,
  <>
    <mark className="evidence">paypal.com</mark>.account.example
  </>,
  <>
    paypa<mark className="evidence">1</mark>.example
  </>,
  <>
    chase.com<mark className="evidence">@</mark>account.example
  </>,
] as const

/** The public link and sender checker. */
export function CheckPage() {
  const siteUrl = useSiteUrl()
  const stage = useRef<HTMLDivElement>(null)
  const motion = useSectionMotion(stage)
  return (
    <>
      <script type="application/ld+json">{jsonLdText(checkerApplication(siteUrl, checkPage.name, checkPage.lead))}</script>
      <div ref={stage} data-motion={motion} className="scan-stage px-4 pb-16 sm:px-6 pt-24 sm:pb-24">
        <span aria-hidden className="scan-glow" />
        <header className="mx-auto mb-8 flex max-w-3xl flex-col items-center gap-4 pt-2 text-center sm:mb-10">
          <Breadcrumbs current={checkPage.name} />
          <h1 className="heading-3 sm:heading-2 lg:heading-1">{checkPage.title}</h1>
          <p className="max-w-[680px] title-1 text-balance text-ink">{checkPage.lead}</p>
        </header>
        <Checker />
      </div>

      <div className="mx-auto flex w-full max-w-6xl flex-col gap-16 px-4 sm:px-6 lg:gap-24">
        <section aria-labelledby="one-part-title" className="flex flex-col gap-8">
          <h2 id="one-part-title" className="heading-4 sm:heading-3">
            {anatomy.title}
          </h2>
          <Anatomy />
        </section>
        <SplitSection id="looks-at" title={howItWorks.title}>
          <PointList items={howItWorks.items.map((item, index) => ({ ...item, specimen: SPECIMENS[index] }))} />
        </SplitSection>
        <SplitSection id="cannot-tell" title={howItWorks.limitsTitle}>
          <ul className="flex max-w-prose list-disc flex-col gap-3 ps-6 body-3">
            {howItWorks.limits.map((limit) => (
              <li key={limit}>{limit}</li>
            ))}
          </ul>
          <p className="body-3">
            <Link to="/guides/how-to-read-a-web-address" className="text-link">
              Read a web address yourself
            </Link>{' '}
            takes a minute to learn, and works where no checker does.
          </p>
        </SplitSection>
        <QuestionList title={checkFaq.title} items={checkFaq.items} />
        <PracticeCard title={checkPage.practiceTitle} body={checkPage.practiceBody} />
      </div>
    </>
  )
}
