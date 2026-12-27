import { CopyIcon, DownloadSimpleIcon, EyeIcon, ShieldCheckIcon, TrashIcon, UsersThreeIcon } from '@phosphor-icons/react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState, type SubmitEvent } from 'react'
import { useSearchParams } from 'react-router'
import { useApi } from '../../api/useApi.ts'
import { describeError, type ErrorCopy } from '../../api/errorMessage.ts'
import type { OrgInvite, OrgMemberView, PaidPlanTier } from '../../api/types.ts'
import { ErrorMessage } from '../../components/ErrorMessage.tsx'
import { PageHeader } from '../../layout/PageHeader.tsx'

const ERRORS: ErrorCopy = {
  fallback: 'Could not complete this team request. Try again in a moment.',
  code: {
    forbidden: 'You do not have permission or the required plan for this action.',
    not_found: 'That team or invite code was not found.',
    conflict: 'This request conflicts with the current team state.',
    upstream_error: 'The external service did not answer. Try again shortly.',
  },
}

function moduleScoreText(member: OrgMemberView, channel: 'email' | 'voice' | 'web'): string {
  const found = member.modules.find((mod) => mod.module === channel)
  return found?.score === undefined ? 'Pending' : String(found.score)
}

function downloadTextFile(filename: string, contents: string) {
  const blob = new Blob([contents], { type: 'text/csv;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  document.body.append(link)
  link.click()
  link.remove()
  URL.revokeObjectURL(url)
}

export function TeamsDashboardPage() {
  const api = useApi()
  const queryClient = useQueryClient()
  const [searchParams] = useSearchParams()
  const [selectedOrgId, setSelectedOrgId] = useState<string | null>(null)
  const [orgName, setOrgName] = useState('')
  const [ownerLabel, setOwnerLabel] = useState('')
  const [inviteCode, setInviteCode] = useState(searchParams.get('invite') ?? '')
  const [memberLabel, setMemberLabel] = useState('')
  const [lastInvite, setLastInvite] = useState<OrgInvite | null>(null)
  const [copiedNotice, setCopiedNotice] = useState('')
  const [watchDomain, setWatchDomain] = useState('')
  const [billingNotice, setBillingNotice] = useState('')

  const orgsQuery = useQuery({
    queryKey: ['orgs'],
    queryFn: async () => api.listOrgs(),
  })

  const orgs = orgsQuery.data ?? []
  const activeOrgId = selectedOrgId && orgs.some((org) => org.id === selectedOrgId) ? selectedOrgId : (orgs[0]?.id ?? null)

  const orgDetail = useQuery({
    queryKey: ['org', activeOrgId],
    queryFn: async () => api.getOrg(activeOrgId ?? ''),
    enabled: activeOrgId !== null,
  })

  const membersQuery = useQuery({
    queryKey: ['org-members', activeOrgId],
    queryFn: async () => api.listOrgMembers(activeOrgId ?? ''),
    enabled: activeOrgId !== null,
  })

  const brandWatchQuery = useQuery({
    queryKey: ['org-brand-watch', activeOrgId],
    queryFn: async () => api.listBrandWatchAlerts(activeOrgId ?? ''),
    enabled: activeOrgId !== null,
  })

  const createOrg = useMutation({
    mutationFn: async () => api.createOrg(orgName.trim(), ownerLabel.trim() || undefined),
    onSuccess: async (created) => {
      setOrgName('')
      setOwnerLabel('')
      setSelectedOrgId(created.id)
      setLastInvite(null)
      await queryClient.invalidateQueries({ queryKey: ['orgs'] })
    },
  })

  const joinOrg = useMutation({
    mutationFn: async () => api.joinOrg(inviteCode.trim(), memberLabel.trim() || undefined),
    onSuccess: async (joined) => {
      setInviteCode('')
      setMemberLabel('')
      setSelectedOrgId(joined.id)
      await queryClient.invalidateQueries({ queryKey: ['orgs'] })
    },
  })

  const createInvite = useMutation({
    mutationFn: async () => api.createOrgInvite(activeOrgId ?? '', { maxUses: 10, expiresInDays: 7 }),
    onSuccess: (invite) => {
      setLastInvite(invite)
      setCopiedNotice('')
    },
  })

  const removeMember = useMutation({
    mutationFn: async (userId: string) => api.removeOrgMember(activeOrgId ?? '', userId),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ['org', activeOrgId] })
      await queryClient.invalidateQueries({ queryKey: ['org-members', activeOrgId] })
      await queryClient.invalidateQueries({ queryKey: ['orgs'] })
    },
  })

  const exportCsv = useMutation({
    mutationFn: async () => api.downloadOrgComplianceCsv(activeOrgId ?? ''),
    onSuccess: (csv) => {
      if (activeOrgId) downloadTextFile(`phishai-compliance-${activeOrgId}.csv`, csv)
    },
  })

  const checkout = useMutation({
    mutationFn: async (plan: PaidPlanTier) => {
      const origin = window.location.origin
      return api.createCheckoutSession({
        plan,
        ...(activeOrgId ? { orgId: activeOrgId } : {}),
        successUrl: `${origin}/app/teams?billing=success`,
        cancelUrl: `${origin}/app/teams?billing=cancel`,
      })
    },
    onSuccess: (session) => {
      setBillingNotice(`Checkout ready: ${session.url}`)
      window.location.assign(session.url)
    },
  })

  const portal = useMutation({
    mutationFn: async () => {
      const origin = window.location.origin
      return api.createPortalSession({ orgId: activeOrgId ?? '', returnUrl: `${origin}/app/teams` })
    },
    onSuccess: (session) => {
      setBillingNotice(`Portal ready: ${session.url}`)
      window.location.assign(session.url)
    },
  })

  const addDomain = useMutation({
    mutationFn: async () => api.addBrandWatchDomain(activeOrgId ?? '', watchDomain.trim()),
    onSuccess: async () => {
      setWatchDomain('')
      await queryClient.invalidateQueries({ queryKey: ['org-brand-watch', activeOrgId] })
      await queryClient.invalidateQueries({ queryKey: ['org', activeOrgId] })
    },
  })

  const scanDomains = useMutation({
    mutationFn: async () => api.scanBrandWatch(activeOrgId ?? ''),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ['org-brand-watch', activeOrgId] })
    },
  })

  const detail = orgDetail.data
  const isAdmin = detail?.role === 'owner' || detail?.role === 'admin'
  const seatFraction = detail ? Math.min(1, detail.memberCount / Math.max(1, detail.seatLimit)) : 0

  async function copyText(text: string, label: string) {
    try {
      await navigator.clipboard.writeText(text)
      setCopiedNotice(`${label} copied`)
    } catch {
      setCopiedNotice(`Copy failed. Select the ${label.toLowerCase()} manually.`)
    }
  }

  function handleCreateOrg(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!orgName.trim()) return
    createOrg.mutate()
  }

  function handleJoinOrg(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!inviteCode.trim()) return
    joinOrg.mutate()
  }

  function handleAddDomain(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!watchDomain.trim()) return
    addDomain.mutate()
  }

  const inviteUrl = lastInvite ? `${window.location.origin}${lastInvite.invitePath}` : ''

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title="Team Mode"
        description="Manage seats, share in app invite links, export recognition reports and monitor lookalike domains."
      />

      <div className="grid gap-6 lg:grid-cols-2">
        <form onSubmit={handleCreateOrg} className="flex flex-col gap-4 rounded-2xl bg-surface p-4 sm:p-6">
          <h2 className="title-2">Create an organization</h2>
          <div className="flex flex-col gap-2">
            <label htmlFor="org-name" className="body-4">
              Organization name
            </label>
            <input
              id="org-name"
              className="field"
              type="text"
              maxLength={80}
              value={orgName}
              onChange={(event) => {
                setOrgName(event.target.value)
              }}
              placeholder="Acme Security Team"
            />
          </div>
          <div className="flex flex-col gap-2">
            <label htmlFor="owner-label" className="body-4">
              Your display label (optional)
            </label>
            <input
              id="owner-label"
              className="field"
              type="text"
              maxLength={64}
              value={ownerLabel}
              onChange={(event) => {
                setOwnerLabel(event.target.value)
              }}
              placeholder="Dana Owner"
            />
          </div>
          <button type="submit" className="btn btn-primary self-start" disabled={!orgName.trim() || createOrg.isPending}>
            {createOrg.isPending ? 'Creating' : 'Create organization'}
          </button>
          {createOrg.isError && <ErrorMessage error={describeError(createOrg.error, ERRORS)} />}
        </form>

        <form onSubmit={handleJoinOrg} className="flex flex-col gap-4 rounded-2xl bg-surface p-4 sm:p-6">
          <h2 className="title-2">Join with an invite code</h2>
          <div className="flex flex-col gap-2">
            <label htmlFor="join-code" className="body-4">
              Invite code
            </label>
            <input
              id="join-code"
              className="field"
              type="text"
              value={inviteCode}
              onChange={(event) => {
                setInviteCode(event.target.value)
              }}
              placeholder="Paste the shared invite code"
              autoComplete="off"
            />
          </div>
          <div className="flex flex-col gap-2">
            <label htmlFor="member-label" className="body-4">
              Display label (optional)
            </label>
            <input
              id="member-label"
              className="field"
              type="text"
              maxLength={64}
              value={memberLabel}
              onChange={(event) => {
                setMemberLabel(event.target.value)
              }}
              placeholder="Alex Member"
            />
          </div>
          <button type="submit" className="btn btn-secondary self-start" disabled={!inviteCode.trim() || joinOrg.isPending}>
            {joinOrg.isPending ? 'Joining' : 'Join organization'}
          </button>
          {joinOrg.isError && <ErrorMessage error={describeError(joinOrg.error, ERRORS)} />}
        </form>
      </div>

      {orgsQuery.isLoading ? (
        <div role="status" aria-label="Loading organizations" className="skeleton h-32 w-full rounded-2xl" />
      ) : orgsQuery.isError ? (
        <ErrorMessage error={describeError(orgsQuery.error, ERRORS)} />
      ) : orgs.length === 0 ? (
        <section className="flex flex-col items-start gap-3 rounded-2xl bg-surface p-6">
          <UsersThreeIcon aria-hidden size={28} weight="bold" className="text-ink-muted" />
          <h2 className="title-2">No organizations yet</h2>
          <p className="body-6 text-ink-muted">
            Create an organization above or join one with a shareable invite code. Invites stay inside the app and
            PhishAI never sends email.
          </p>
        </section>
      ) : (
        <>
          {orgs.length > 1 && (
            <div className="flex flex-wrap gap-2" role="group" aria-label="Select organization">
              {orgs.map((org) => (
                <button
                  key={org.id}
                  type="button"
                  className={org.id === activeOrgId ? 'btn btn-primary btn-sm' : 'btn btn-secondary btn-sm'}
                  aria-pressed={org.id === activeOrgId}
                  onClick={() => {
                    setSelectedOrgId(org.id)
                    setLastInvite(null)
                    setCopiedNotice('')
                  }}
                >
                  {org.name}
                </button>
              ))}
            </div>
          )}

          {detail && (
            <>
              <section aria-label="Organization summary" className="flex flex-col gap-6 rounded-2xl bg-surface p-4 sm:p-6">
                <div className="flex flex-wrap items-start justify-between gap-4">
                  <div className="flex flex-col gap-1">
                    <h2 className="heading-5">{detail.name}</h2>
                    <p className="caption-2 text-ink-muted">
                      Plan: {detail.plan} · Role: {detail.role} · Subscription: {detail.subscriptionStatus}
                    </p>
                  </div>
                  <div className="flex flex-wrap gap-2">
                    {isAdmin && (
                      <button
                        type="button"
                        className="btn btn-secondary btn-sm"
                        disabled={exportCsv.isPending}
                        onClick={() => {
                          exportCsv.mutate()
                        }}
                      >
                        <DownloadSimpleIcon aria-hidden size={16} weight="bold" />
                        {exportCsv.isPending ? 'Exporting' : 'Export CSV'}
                      </button>
                    )}
                    {isAdmin && detail.billingEnabled && (
                      <button
                        type="button"
                        className="btn btn-secondary btn-sm"
                        disabled={portal.isPending}
                        onClick={() => {
                          portal.mutate()
                        }}
                      >
                        Manage billing
                      </button>
                    )}
                  </div>
                </div>

                <div className="flex flex-col gap-2">
                  <div className="flex flex-wrap items-baseline justify-between gap-2">
                    <p className="body-4">Seat usage</p>
                    <p className="caption-2 text-ink-muted tabular-nums">
                      {detail.memberCount} of {detail.seatLimit} seats used
                    </p>
                  </div>
                  <div
                    role="progressbar"
                    aria-label="Seat usage"
                    aria-valuemin={0}
                    aria-valuemax={detail.seatLimit}
                    aria-valuenow={detail.memberCount}
                    className="h-2 w-full overflow-hidden rounded-full bg-surface-3"
                  >
                    <div
                      className="h-full w-full origin-left rounded-full bg-accent"
                      style={{ transform: `scaleX(${String(seatFraction)})` }}
                    />
                  </div>
                </div>

                {isAdmin && (
                  <div className="flex flex-col gap-3 rounded-xl bg-surface-2 p-4">
                    <div className="flex flex-wrap items-center justify-between gap-3">
                      <div className="flex flex-col gap-1">
                        <h3 className="title-3">Shareable in app invite</h3>
                        <p className="caption-2 text-ink-muted">
                          PhishAI never sends invite emails. Copy the code or link below and share it yourself.
                        </p>
                      </div>
                      <button
                        type="button"
                        className="btn btn-primary btn-sm"
                        disabled={createInvite.isPending}
                        onClick={() => {
                          createInvite.mutate()
                        }}
                      >
                        {createInvite.isPending ? 'Creating' : 'Create invite link'}
                      </button>
                    </div>
                    {lastInvite && (
                      <div className="flex flex-col gap-3 rounded-xl border border-line bg-surface p-4">
                        <p className="caption-2 text-ink-muted break-all">Code: {lastInvite.code}</p>
                        <p className="caption-2 text-ink-muted break-all">Link: {inviteUrl}</p>
                        <div className="flex flex-wrap gap-2">
                          <button
                            type="button"
                            className="btn btn-secondary btn-sm"
                            onClick={() => {
                              void copyText(lastInvite.code, 'Invite code')
                            }}
                          >
                            <CopyIcon aria-hidden size={16} weight="bold" />
                            Copy code
                          </button>
                          <button
                            type="button"
                            className="btn btn-secondary btn-sm"
                            onClick={() => {
                              void copyText(inviteUrl, 'Invite link')
                            }}
                          >
                            <CopyIcon aria-hidden size={16} weight="bold" />
                            Copy link
                          </button>
                        </div>
                        {copiedNotice && (
                          <p role="status" className="caption-2 text-success">
                            {copiedNotice}
                          </p>
                        )}
                      </div>
                    )}
                    {createInvite.isError && <ErrorMessage error={describeError(createInvite.error, ERRORS)} />}
                  </div>
                )}

                {isAdmin && (
                  <div className="flex flex-col gap-3 rounded-xl bg-surface-2 p-4">
                    <h3 className="title-3">Billing and plan upgrade</h3>
                    {detail.billingEnabled ? (
                      <div className="flex flex-wrap gap-2">
                        {(['pro', 'team', 'business'] as const).map((tier) => (
                          <button
                            key={tier}
                            type="button"
                            className="btn btn-secondary btn-sm"
                            disabled={checkout.isPending}
                            onClick={() => {
                              checkout.mutate(tier)
                            }}
                          >
                            Upgrade to {tier}
                          </button>
                        ))}
                      </div>
                    ) : (
                      <p className="body-6 text-ink-muted">
                        Billing is disabled in this environment until Stripe keys are configured.
                      </p>
                    )}
                    {billingNotice && <p className="caption-2 text-ink-muted break-all">{billingNotice}</p>}
                    {(checkout.isError || portal.isError || exportCsv.isError) && (
                      <ErrorMessage
                        error={describeError(checkout.error ?? portal.error ?? exportCsv.error, ERRORS)}
                      />
                    )}
                  </div>
                )}
              </section>

              <section aria-label="Team members" className="flex flex-col gap-4 rounded-2xl bg-surface p-4 sm:p-6">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h2 className="title-2">Member proficiency</h2>
                  <p className="caption-2 text-ink-muted">Recognition scores on practice items only</p>
                </div>
                {membersQuery.isLoading ? (
                  <div role="status" aria-label="Loading members" className="skeleton h-24 w-full rounded-xl" />
                ) : membersQuery.isError ? (
                  <ErrorMessage error={describeError(membersQuery.error, ERRORS)} />
                ) : (
                  <div className="overflow-x-auto">
                    <table className="w-full min-w-[600px] border-collapse text-left">
                      <thead>
                        <tr>
                          <th className="caption-3 p-3 text-ink-muted">Member</th>
                          <th className="caption-3 p-3 text-ink-muted">Role</th>
                          <th className="caption-3 p-3 text-ink-muted">Email</th>
                          <th className="caption-3 p-3 text-ink-muted">Calls</th>
                          <th className="caption-3 p-3 text-ink-muted">Web</th>
                          <th className="caption-3 p-3 text-ink-muted">Certificate</th>
                          {isAdmin && <th className="caption-3 p-3 text-ink-muted">Action</th>}
                        </tr>
                      </thead>
                      <tbody>
                        {(membersQuery.data?.members ?? []).map((member) => (
                          <tr key={member.userId} className="rounded-xl bg-surface-2">
                            <td className="body-6 p-3">{member.displayLabel}</td>
                            <td className="caption-2 p-3 text-ink-muted">{member.role}</td>
                            <td className="body-6 p-3 tabular-nums">{moduleScoreText(member, 'email')}</td>
                            <td className="body-6 p-3 tabular-nums">{moduleScoreText(member, 'voice')}</td>
                            <td className="body-6 p-3 tabular-nums">{moduleScoreText(member, 'web')}</td>
                            <td className="caption-2 p-3">
                              {member.certificateActive ? 'Active' : `${member.proficientModules} of ${member.requiredModules}`}
                            </td>
                            {isAdmin && (
                              <td className="p-3">
                                {member.role !== 'owner' && (
                                  <button
                                    type="button"
                                    className="btn btn-ghost btn-sm"
                                    disabled={removeMember.isPending}
                                    onClick={() => {
                                      removeMember.mutate(member.userId)
                                    }}
                                  >
                                    <TrashIcon aria-hidden size={16} weight="bold" />
                                    Remove
                                  </button>
                                )}
                              </td>
                            )}
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
                {removeMember.isError && <ErrorMessage error={describeError(removeMember.error, ERRORS)} />}
              </section>

              <section aria-label="Brand Watch" className="flex flex-col gap-4 rounded-2xl bg-surface p-4 sm:p-6">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div className="flex items-center gap-2">
                    <EyeIcon aria-hidden size={22} weight="bold" className="text-accent-ink" />
                    <h2 className="title-2">Brand Watch</h2>
                  </div>
                  <span className="caption-3 rounded-full bg-surface-2 px-3 py-1 text-ink-muted">
                    {brandWatchQuery.data?.enabled ? 'Business enabled' : 'Business tier'}
                  </span>
                </div>
                <p className="caption-2 text-ink-muted">
                  {brandWatchQuery.data?.statement ??
                    'Potential lookalike domains from public certificate transparency logs. A match is suspicion, not proof.'}
                </p>

                {brandWatchQuery.data?.enabled ? (
                  <>
                    {isAdmin && (
                      <form onSubmit={handleAddDomain} className="flex flex-col gap-3 sm:flex-row sm:items-end">
                        <div className="flex flex-1 flex-col gap-2">
                          <label htmlFor="bw-domain" className="body-4">
                            Domain to monitor (up to 5)
                          </label>
                          <input
                            id="bw-domain"
                            className="field"
                            type="text"
                            value={watchDomain}
                            onChange={(event) => {
                              setWatchDomain(event.target.value)
                            }}
                            placeholder="example.com"
                          />
                        </div>
                        <button type="submit" className="btn btn-primary" disabled={!watchDomain.trim() || addDomain.isPending}>
                          {addDomain.isPending ? 'Adding' : 'Add domain'}
                        </button>
                        <button
                          type="button"
                          className="btn btn-secondary"
                          disabled={scanDomains.isPending || brandWatchQuery.data.domains.length === 0}
                          onClick={() => {
                            scanDomains.mutate()
                          }}
                        >
                          {scanDomains.isPending ? 'Scanning' : 'Run scan'}
                        </button>
                      </form>
                    )}
                    {(addDomain.isError || scanDomains.isError) && (
                      <ErrorMessage error={describeError(addDomain.error ?? scanDomains.error, ERRORS)} />
                    )}
                    {brandWatchQuery.data.domains.length > 0 && (
                      <ul className="flex flex-wrap gap-2">
                        {brandWatchQuery.data.domains.map((domain) => (
                          <li key={domain} className="caption-3 rounded-full bg-surface-2 px-3 py-1">
                            {domain}
                          </li>
                        ))}
                      </ul>
                    )}
                    {brandWatchQuery.data.alerts.length === 0 ? (
                      <div className="flex items-center gap-2 rounded-xl bg-surface-2 p-4">
                        <ShieldCheckIcon aria-hidden size={20} weight="bold" className="text-success" />
                        <p className="body-6 text-ink-muted">No candidate lookalike alerts recorded yet.</p>
                      </div>
                    ) : (
                      <ul className="flex flex-col gap-3">
                        {brandWatchQuery.data.alerts.map((alert) => (
                          <li key={alert.id} className="flex flex-col gap-1 rounded-xl border border-line bg-surface-2 p-4">
                            <p className="body-4 break-all">{alert.candidateDomain}</p>
                            <p className="caption-2 text-ink-muted">
                              Monitored: {alert.monitoredDomain} · Match: {alert.matchKind}
                            </p>
                            <p className="body-6">{alert.reason}</p>
                            <p className="caption-4 text-ink-muted">{alert.note}</p>
                          </li>
                        ))}
                      </ul>
                    )}
                  </>
                ) : (
                  <p className="body-6 text-ink-muted">
                    Upgrade this organization to Business to monitor up to 5 company domains for lookalike certificate
                    issuance.
                  </p>
                )}
              </section>
            </>
          )}
        </>
      )}
    </div>
  )
}
