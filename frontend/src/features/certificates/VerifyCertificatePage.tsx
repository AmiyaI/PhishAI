import { CheckCircleIcon, WarningCircleIcon } from '@phosphor-icons/react'
import { useState, type SubmitEvent } from 'react'
import { Link, useNavigate, useParams } from 'react-router'
import { useApi } from '../../api/useApi.ts'
import { describeError, type ErrorCopy } from '../../api/errorMessage.ts'
import type { CertificateVerification } from '../../api/types.ts'
import { ErrorMessage } from '../../components/ErrorMessage.tsx'
import { useQuery } from '@tanstack/react-query'

const ERRORS: ErrorCopy = {
  fallback: 'Could not check this certificate. Try again in a moment.',
  code: {
    not_found: 'No certificate was found for that ID.',
    validation_error: 'Enter a valid certificate ID.',
  },
}

function formatDate(iso: string): string {
  return new Date(iso).toLocaleDateString('en-US', { year: 'numeric', month: 'short', day: 'numeric', timeZone: 'UTC' })
}

export function VerifyCertificatePage() {
  const { certificateId } = useParams<{ certificateId: string }>()
  const navigate = useNavigate()
  const api = useApi()
  const [input, setInput] = useState(certificateId ?? '')
  const trimmed = (certificateId ?? '').trim()

  const verification = useQuery({
    queryKey: ['certificate-verify', trimmed],
    queryFn: async () => api.verifyCertificate(trimmed),
    enabled: trimmed.length > 0,
    retry: false,
  })

  function handleSubmit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault()
    const next = input.trim()
    if (!next) return
    void navigate(`/verify/${encodeURIComponent(next)}`)
  }

  const data: CertificateVerification | undefined = verification.data

  return (
    <div className="mx-auto flex w-full max-w-3xl flex-col gap-8 px-4 mt-12 pt-24 pb-16 sm:px-6">
      <header className="flex flex-col gap-3">
        <p className="caption-3 text-accent-ink">Public verification</p>
        <h1 className="heading-3 sm:heading-2">Verify a completion certificate</h1>
        <p className="body-3 text-ink-muted">
          Check whether a PhishAI 12 month completion certificate is active and view module recognition scores. No
          personal information is displayed on this page.
        </p>
      </header>

      <form onSubmit={handleSubmit} className="flex flex-col gap-3 rounded-2xl bg-surface p-6 sm:flex-row sm:items-end">
        <div className="flex flex-1 flex-col gap-2">
          <label htmlFor="verify-cert-id" className="body-4">
            Certificate ID
          </label>
          <input
            id="verify-cert-id"
            className="field"
            type="text"
            value={input}
            onChange={(event) => {
              setInput(event.target.value)
            }}
            placeholder="Enter the certificate ID"
            autoComplete="off"
          />
        </div>
        <button type="submit" className="btn btn-primary" disabled={!input.trim()}>
          Check certificate
        </button>
      </form>

      {verification.isFetching && (
        <div role="status" aria-label="Checking certificate" className="flex flex-col gap-3 rounded-2xl bg-surface p-6">
          <div className="skeleton h-6 w-48" />
          <div className="skeleton h-4 w-full max-w-md" />
          <div className="skeleton h-20 w-full" />
        </div>
      )}

      {verification.isError && <ErrorMessage error={describeError(verification.error, ERRORS)} />}

      {data && (
        <section aria-label="Verification result" className="flex flex-col gap-6 rounded-2xl border border-line bg-surface p-6">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-3">
              {data.valid ? (
                <CheckCircleIcon aria-hidden size={28} weight="fill" className="text-success" />
              ) : (
                <WarningCircleIcon aria-hidden size={28} weight="fill" className="text-warning" />
              )}
              <div>
                <h2 className="heading-6">{data.valid ? 'Active certificate' : 'Expired certificate'}</h2>
                <p className="caption-2 text-ink-muted break-all">{data.certificateId}</p>
              </div>
            </div>
            <span className={`caption-3 rounded-full px-3 py-1 ${data.valid ? 'bg-surface-2 text-success' : 'bg-surface-2 text-warning'}`}>
              {data.status === 'active' ? 'Valid' : 'Expired'}
            </span>
          </div>

          <dl className="grid grid-cols-2 gap-4 sm:grid-cols-3">
            <div className="flex flex-col gap-1">
              <dt className="caption-2 text-ink-muted">Issued</dt>
              <dd className="body-4 tabular-nums">{formatDate(data.issuedAt)}</dd>
            </div>
            <div className="flex flex-col gap-1">
              <dt className="caption-2 text-ink-muted">Expires</dt>
              <dd className="body-4 tabular-nums">{formatDate(data.expiresAt)}</dd>
            </div>
            <div className="flex flex-col gap-1">
              <dt className="caption-2 text-ink-muted">Pass mark</dt>
              <dd className="body-4 tabular-nums">{data.passMark}</dd>
            </div>
          </dl>

          <div className="flex flex-col gap-3">
            <h3 className="title-3">Module recognition scores</h3>
            <ul className="grid gap-3 sm:grid-cols-3">
              {data.modules.map((mod) => (
                <li key={mod.module} className="flex flex-col gap-1 rounded-xl bg-surface-2 p-4">
                  <p className="caption-2 text-ink-muted">{mod.name}</p>
                  <p className="heading-6 tabular-nums">{mod.score}</p>
                  <p className="caption-4 text-ink-muted">{mod.status === 'mastered' ? 'Mastered' : 'Proficient'}</p>
                </li>
              ))}
            </ul>
          </div>

          <p className="caption-2 text-ink-muted">{data.statement}</p>
        </section>
      )}

      <Link to="/" className="text-link body-5 self-start">
        Back to home
      </Link>
    </div>
  )
}
