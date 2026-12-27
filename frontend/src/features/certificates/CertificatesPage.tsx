import { CertificateIcon, CheckCircleIcon, CopyIcon } from '@phosphor-icons/react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState, type SubmitEvent } from 'react'
import { Link } from 'react-router'
import { useApi } from '../../api/useApi.ts'
import { describeError, type ErrorCopy } from '../../api/errorMessage.ts'
import { ErrorMessage } from '../../components/ErrorMessage.tsx'
import { PageHeader } from '../../layout/PageHeader.tsx'
import { useProgression } from '../../progression/queries.ts'

const ERRORS: ErrorCopy = {
  fallback: 'Could not complete this request. Try again in a moment.',
  code: {
    conflict: 'Reach Proficient (score 80 or above) across Email, Phone calls and Sign in pages first.',
  },
}

function formatDate(iso: string): string {
  return new Date(iso).toLocaleDateString('en-US', { year: 'numeric', month: 'short', day: 'numeric', timeZone: 'UTC' })
}

export function CertificatesPage() {
  const api = useApi()
  const queryClient = useQueryClient()
  const progression = useProgression()
  const [label, setLabel] = useState('')
  const [copiedId, setCopiedId] = useState<string | null>(null)

  const certificates = useQuery({
    queryKey: ['certificates'],
    queryFn: async () => api.listCertificates(),
  })

  const issue = useMutation({
    mutationFn: async () => api.issueCertificate(label.trim() || undefined),
    onSuccess: async () => {
      setLabel('')
      await queryClient.invalidateQueries({ queryKey: ['certificates'] })
    },
  })

  const modules = progression.data?.modules ?? []
  const allProficient =
    modules.length === 3 &&
    modules.every((mod) => (mod.score ?? 0) >= mod.passMark && (mod.status === 'proficient' || mod.status === 'mastered'))

  async function copyLink(certificateId: string) {
    const url = `${window.location.origin}/verify/${encodeURIComponent(certificateId)}`
    try {
      await navigator.clipboard.writeText(url)
      setCopiedId(certificateId)
    } catch {
      setCopiedId(null)
    }
  }

  function handleIssue(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault()
    issue.mutate()
  }

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title="Certificates"
        description="Earn a 12 month completion certificate after reaching Proficient across Email, Phone calls and Sign in pages."
      />

      <section aria-label="Module eligibility" className="flex flex-col gap-4 rounded-2xl bg-surface p-4 sm:p-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="title-2">Required modules</h2>
          <span className="caption-3 rounded-full bg-surface-2 px-3 py-1 text-ink-muted">
            {allProficient ? 'Eligible to issue' : 'Pass mark 80'}
          </span>
        </div>
        {modules.length === 0 ? (
          <div className="grid gap-3 sm:grid-cols-3">
            {[0, 1, 2].map((index) => (
              <div key={index} className="skeleton h-20 w-full rounded-xl" />
            ))}
          </div>
        ) : (
          <ul className="grid gap-3 sm:grid-cols-3">
            {modules.map((mod) => {
              const ready = (mod.score ?? 0) >= mod.passMark && (mod.status === 'proficient' || mod.status === 'mastered')
              return (
                <li key={mod.module} className="flex flex-col gap-1 rounded-xl bg-surface-2 p-4">
                  <div className="flex items-center justify-between gap-2">
                    <p className="body-4">{mod.name}</p>
                    {ready && <CheckCircleIcon aria-hidden size={18} weight="fill" className="text-success" />}
                  </div>
                  <p className="heading-6 tabular-nums">{mod.score ?? 'Not shown'}</p>
                  <p className="caption-4 text-ink-muted">{ready ? 'Proficient' : `Needs ${mod.passMark} or higher`}</p>
                </li>
              )
            })}
          </ul>
        )}

        <form onSubmit={handleIssue} className="flex flex-col gap-3 sm:flex-row sm:items-end">
          <div className="flex flex-1 flex-col gap-2">
            <label htmlFor="cert-label" className="body-4">
              Optional display label (visible only to you)
            </label>
            <input
              id="cert-label"
              className="field"
              type="text"
              maxLength={80}
              value={label}
              onChange={(event) => {
                setLabel(event.target.value)
              }}
              placeholder="Shown on your private certificate view only"
            />
          </div>
          <button type="submit" className="btn btn-primary" disabled={issue.isPending || !allProficient}>
            {issue.isPending ? 'Issuing' : 'Issue certificate'}
          </button>
        </form>
        {issue.isError && <ErrorMessage error={describeError(issue.error, ERRORS)} />}
        <p className="caption-2 text-ink-muted">
          Public verification pages never display your label, account ID or email. A completion certificate records
          recognition scores on practice items and is never a certification.
        </p>
      </section>

      <section aria-label="Issued certificates" className="flex flex-col gap-4 rounded-2xl bg-surface p-4 sm:p-6">
        <h2 className="title-2">Your certificates</h2>
        {certificates.isLoading ? (
          <div role="status" aria-label="Loading certificates" className="skeleton h-24 w-full rounded-xl" />
        ) : certificates.isError ? (
          <ErrorMessage error={describeError(certificates.error, ERRORS)} />
        ) : (certificates.data ?? []).length === 0 ? (
          <div className="flex flex-col items-start gap-3 rounded-xl bg-surface-2 p-6">
            <CertificateIcon aria-hidden size={28} weight="bold" className="text-ink-muted" />
            <p className="body-4">No certificate issued yet</p>
            <p className="body-6 text-ink-muted">
              Complete practice rounds until Email, Phone calls and Sign in pages each reach Proficient.
            </p>
            <Link to="/app" className="btn btn-secondary btn-sm">
              Go to practice
            </Link>
          </div>
        ) : (
          <ul className="flex flex-col gap-4">
            {(certificates.data ?? []).map((cert) => (
              <li key={cert.certificateId} className="flex flex-col gap-4 rounded-xl border border-line bg-surface-2 p-4">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div className="flex flex-col gap-1">
                    <p className="title-3">{cert.recipientLabel ?? 'PhishAI completion certificate'}</p>
                    <p className="caption-2 text-ink-muted break-all">{cert.certificateId}</p>
                    <p className="caption-2 text-ink-muted tabular-nums">
                      Issued {formatDate(cert.issuedAt)} · Expires {formatDate(cert.expiresAt)}
                    </p>
                  </div>
                  <span className={`caption-3 rounded-full bg-surface px-3 py-1 ${cert.status === 'active' ? 'text-success' : 'text-warning'}`}>
                    {cert.status === 'active' ? 'Active' : 'Expired'}
                  </span>
                </div>
                <div className="flex flex-wrap gap-2">
                  <Link to={`/verify/${encodeURIComponent(cert.certificateId)}`} className="btn btn-secondary btn-sm">
                    Open verification page
                  </Link>
                  <button
                    type="button"
                    className="btn btn-ghost btn-sm"
                    onClick={() => {
                      void copyLink(cert.certificateId)
                    }}
                  >
                    <CopyIcon aria-hidden size={16} weight="bold" />
                    {copiedId === cert.certificateId ? 'Link copied' : 'Copy verification link'}
                  </button>
                </div>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  )
}
