import { ArrowCounterClockwiseIcon, LockSimpleIcon, MagnifyingGlassIcon } from '@phosphor-icons/react'
import { useEffect, useId, useRef, useState, type KeyboardEvent, type SubmitEvent } from 'react'
import { Link } from 'react-router'
import { claimFocus, handOffFocus, placeFocus, type FocusClaim } from '../../components/focusHandoff.ts'
import { Message } from '../../components/Message.tsx'
import { useBrowserReady } from '../../site/clientState.ts'
import { useSiteUrl } from '../../site/siteUrl.ts'
import { checkerApplication, jsonLdText } from '../../site/seo/structuredData.ts'
import { Breadcrumbs } from '../reading/Breadcrumbs.tsx'
import { PracticeCard } from '../reading/PracticeCard.tsx'
import { QuestionList } from '../reading/QuestionList.tsx'
import type { Checked } from './check.ts'
import { CheckResult } from './CheckResult.tsx'
import { SAMPLES, checkFaq, checkPage, howItWorks } from './content.ts'

/** The rules and the list of endings, a chunk of their own (about 50 KB), fetched once the page is on screen. */
const loadChecker = () => import('./check.ts')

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
  const built = !useBrowserReady()
  const fieldRef = useRef<HTMLTextAreaElement>(null)
  const headingRef = useRef<HTMLHeadingElement>(null)
  const checks = useRef(0)
  const id = useId()

  // Fetched before it is asked for, so that a check needs no connection. A failure is told when somebody asks.
  useEffect(() => {
    loadChecker().catch(() => undefined)
  }, [])

  useEffect(() => {
    if (shown?.claim) handOffFocus(headingRef.current, shown.claim)
  }, [shown])

  const run = (value: string, claim: FocusClaim | null) => {
    checks.current += 1
    const id = checks.current
    setShown(null)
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
    setStatus('ready')
    if (fieldRef.current) placeFocus(fieldRef.current)
  }

  const checked = shown?.checked
  const result = checked?.kind === 'result' ? checked.result : null
  const problem = checked?.kind === 'empty' ? checkPage.emptyError : checked?.kind === 'unreadable' ? `${checked.title}. ${checked.detail}` : null
  const errorId = `${id}-error`
  const hintId = `${id}-hint`

  return (
    <div className="flex flex-col gap-4">
      <div className="auth-card rounded-2xl border border-line bg-surface p-4 sm:p-6">
        {built && (
          <>
            <p className="auth-pending body-3 text-ink-muted">{checkPage.loading}</p>
            <p className="auth-noscript body-3 text-ink-muted">{checkPage.noScript}</p>
          </>
        )}
        <form noValidate onSubmit={submit} className="flex flex-col gap-4">
          <div className="flex flex-col gap-2">
            <label htmlFor={id} className="title-4">
              {checkPage.field}
            </label>
            <textarea
              ref={fieldRef}
              id={id}
              rows={2}
              value={text}
              autoComplete="off"
              autoCapitalize="none"
              autoCorrect="off"
              spellCheck={false}
              translate="no"
              className="field min-h-20 resize-y break-all"
              aria-invalid={problem ? true : undefined}
              aria-describedby={problem ? `${hintId} ${errorId}` : hintId}
              onKeyDown={sendOnEnter}
              onChange={(event) => {
                // An answer about another address must not stay under a new one.
                checks.current += 1
                setText(event.target.value)
                setShown(null)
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
            <p id={hintId} className="caption-2 text-ink-muted">
              {checkPage.hint}
            </p>
            {problem && (
              <p id={errorId} role="alert" className="caption-1 text-danger">
                {problem}
              </p>
            )}
          </div>
          <div className="flex flex-wrap items-center gap-3">
            <button type="submit" className="btn btn-primary btn-lg w-full sm:w-auto" aria-busy={status === 'loading'}>
              <MagnifyingGlassIcon aria-hidden size={18} weight="bold" />
              {checkPage.submit}
            </button>
            {text !== '' && (
              <button type="button" className="btn btn-ghost btn-lg w-full sm:w-auto" onClick={startOver}>
                <ArrowCounterClockwiseIcon aria-hidden size={18} weight="bold" />
                {checkPage.clear}
              </button>
            )}
          </div>
          <p className="flex items-start gap-2 body-6 text-ink-muted">
            <LockSimpleIcon aria-hidden size={18} weight="fill" className="mt-0.5 shrink-0" />
            {checkPage.privacy}
          </p>
        </form>
      </div>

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
        {result && shown?.claim === null ? `${result.heading}. ${result.summary}` : ''}
      </p>
      {result && <CheckResult key={shown?.id} result={result} headingRef={headingRef} />}

      {!result && !built && (
        <div className="flex flex-col gap-3">
          <h2 className="title-4 text-ink-muted">{checkPage.samplesTitle}</h2>
          <ul className="grid gap-2 sm:grid-cols-2">
            {SAMPLES.map((sample) => (
              <li key={sample.label}>
                <button
                  type="button"
                  className="flex h-full w-full cursor-pointer flex-col gap-1 rounded-xl bg-surface p-4 text-start transition-colors duration-300 ease-base hover:bg-surface-2 active:bg-surface-3"
                  onClick={() => {
                    setText(sample.value)
                    run(sample.value, claimFocus())
                  }}
                >
                  <span className="title-4">{sample.label}</span>
                  <span className="caption-2 break-all text-ink-muted" translate="no">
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

/** The public link and sender checker. */
export function CheckPage() {
  const siteUrl = useSiteUrl()
  return (
    <div className="mx-auto mt-8 flex w-full max-w-3xl flex-col gap-16 px-4 pt-24 sm:px-6">
      <script type="application/ld+json">{jsonLdText(checkerApplication(siteUrl, checkPage.name, checkPage.lead))}</script>
      <div className="flex flex-col gap-8">
        <header className="flex flex-col gap-4">
          <Breadcrumbs current={checkPage.name} />
          <h1 className="heading-3 sm:heading-2">{checkPage.title}</h1>
          <p className="title-1 text-ink-muted">{checkPage.lead}</p>
        </header>
        <Checker />
      </div>

      <section aria-labelledby="looks-at" className="flex flex-col gap-6">
        <h2 id="looks-at" className="heading-5">
          {howItWorks.title}
        </h2>
        <ul className="grid gap-2 sm:grid-cols-2">
          {howItWorks.items.map((item) => (
            <li key={item.title} className="flex flex-col gap-2 rounded-2xl bg-surface p-6">
              <h3 className="title-3">{item.title}</h3>
              <p className="body-6 text-ink-muted">{item.body}</p>
            </li>
          ))}
        </ul>
      </section>

      <section aria-labelledby="cannot-tell" className="flex flex-col gap-4">
        <h2 id="cannot-tell" className="heading-5">
          {howItWorks.limitsTitle}
        </h2>
        <ul className="flex list-disc flex-col gap-2 ps-6 body-3">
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
      </section>

      <QuestionList title={checkFaq.title} items={checkFaq.items} />
      <PracticeCard title={checkPage.practiceTitle} body={checkPage.practiceBody} />
    </div>
  )
}
